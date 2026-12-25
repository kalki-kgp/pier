import AppKit
import CryptoKit
import SwiftUI

/// Asks pier.paperknife.app once a day whether a newer Pier is out, and installs it in place when the
/// user says so. That question is also how Pier's users are counted: it carries what `about` lists,
/// no ID, and nothing about models or chats. GitHub answers, uncounted, when the site can't.
@MainActor
final class Updater: ObservableObject {
    struct Release: Codable, Equatable {
        let version: String
        let notes: String
        let page: URL
        let dmg: URL
        let sha256: String?
    }

    enum Phase: Equatable { case idle, checking, downloading, installing, failed(String) }

    /// The newest release, when it's newer than the running app.
    @Published private(set) var available: Release?
    @Published private(set) var phase: Phase = .idle
    /// 0…1 while the DMG downloads.
    @Published private(set) var progress = 0.0
    @Published var checksDaily: Bool { didSet { defaults.set(checksDaily, forKey: "checksForUpdates") } }

    let current: String
    /// Builds without their own engine are a developer's, and replacing those would lose work.
    let canInstall: Bool
    /// Where to ask, best first. Only the first one is told anything.
    private let sources: [URL]
    /// How many paired Macs share models, this one included.
    private var macs: () -> Int = { 1 }
    private let target: URL
    private let defaults: UserDefaults

    init(current: String = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "0",
         sources: [URL] = (ProcessInfo.processInfo.environment["PIER_LATEST"].map { [$0] }
                           ?? ["https://pier.paperknife.app/latest.json", "https://api.github.com/repos/kalki-kgp/pier/releases/latest"])
             .map { URL(string: $0)! },
         target: URL = Bundle.main.bundleURL, defaults: UserDefaults = .standard) {
        self.current = current
        self.sources = sources
        self.target = target
        self.defaults = defaults
        canInstall = FileManager.default.fileExists(atPath: target.appendingPathComponent("Contents/Resources/python").path)
        checksDaily = defaults.object(forKey: "checksForUpdates") as? Bool ?? true
        if let data = defaults.data(forKey: "latestRelease"), let seen = try? JSONDecoder().decode(Release.self, from: data),
           Self.isNewer(seen.version, than: current) {
            available = seen
        }
    }

    /// Looks every hour whether a new day has begun: a timer for a whole day would stand still in sleep.
    /// Called before the first window opens, whose saved place tells an earlier Pier was here.
    func start(macs: @escaping () -> Int) {
        guard canInstall else { return }
        self.macs = macs
        if defaults.string(forKey: "installedOn") == nil {
            let new = defaults.object(forKey: "NSWindow Frame PierMain") == nil
            defaults.set(new ? Self.today() : "before-\(current)", forKey: "installedOn")
            defaults.set(new, forKey: "isNewInstall")
        }
        Task {
            try? await Task.sleep(for: .seconds(15))
            while true {
                if checksDaily, defaults.string(forKey: "lastCheckDay") != Self.today() { await check() }
                try? await Task.sleep(for: .seconds(3600))
            }
        }
    }

    /// True when it got an answer. `manual`: someone chose it in the menu.
    @discardableResult
    func check(manual: Bool = false) async -> Bool {
        guard !isBusy else { return false }
        phase = .checking
        defer { if phase == .checking { phase = .idle } }
        var found: Release?, reached = false
        for (i, source) in sources.enumerated() where found == nil {
            var request = URLRequest(url: i == 0 ? source.appending(queryItems: about(manual: manual)) : source,
                                     cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 15)
            request.setValue("application/vnd.github+json", forHTTPHeaderField: "Accept")
            request.setValue("Pier", forHTTPHeaderField: "User-Agent")
            guard let (data, response) = try? await URLSession(configuration: .ephemeral).data(for: request) else { continue }
            reached = true
            if (response as? HTTPURLResponse)?.statusCode == 200 { found = Self.release(from: data) }
        }
        if reached, !manual {  // counted for today, so not again
            defaults.set(Self.today(), forKey: "lastCheckDay")
            defaults.set(false, forKey: "isNewInstall")
        }
        guard let found else { return false }
        defaults.set(try? JSONEncoder().encode(found), forKey: "latestRelease")
        available = Self.isNewer(found.version, than: current) ? found : nil
        return true
    }

    /// Everything the question says about this Mac.
    func about(manual: Bool) -> [URLQueryItem] {
        let os = ProcessInfo.processInfo.operatingSystemVersion
        var size = 0
        sysctlbyname("machdep.cpu.brand_string", nil, &size, nil, 0)
        var chip = [CChar](repeating: 0, count: size + 1)
        sysctlbyname("machdep.cpu.brand_string", &chip, &size, nil, 0)
        return [URLQueryItem(name: "kind", value: manual ? "manual" : defaults.bool(forKey: "isNewInstall") ? "new" : "check"),
                URLQueryItem(name: "v", value: current),
                URLQueryItem(name: "os", value: "\(os.majorVersion).\(os.minorVersion)"),
                URLQueryItem(name: "chip", value: String(cString: chip).replacingOccurrences(of: "Apple ", with: "")),
                URLQueryItem(name: "since", value: defaults.string(forKey: "installedOn") ?? ""),
                URLQueryItem(name: "macs", value: "\(macs())")]
    }

    /// The day in UTC, the same one everywhere.
    nonisolated static func today() -> String { String(Date().ISO8601Format().prefix(10)) }

    /// GitHub's description of a release.
    nonisolated static func release(from data: Data) -> Release? {
        struct Asset: Decodable { let name: String; let browser_download_url: URL; let digest: String? }
        struct Answer: Decodable { let tag_name: String; let html_url: URL; let body: String?; let assets: [Asset] }
        guard let a = try? JSONDecoder().decode(Answer.self, from: data),
              let dmg = a.assets.first(where: { $0.name.hasSuffix(".dmg") }) else { return nil }
        let sha = dmg.digest.flatMap { $0.hasPrefix("sha256:") ? String($0.dropFirst(7)) : nil }
        return Release(version: a.tag_name.hasPrefix("v") ? String(a.tag_name.dropFirst()) : a.tag_name,
                       notes: a.body ?? "", page: a.html_url, dmg: dmg.browser_download_url, sha256: sha)
    }

    var isBusy: Bool { phase == .checking || phase == .downloading || phase == .installing }

    /// Downloads the DMG, checks it, puts its app in place of the running one and starts that.
    /// `stopEngine` ends the engine, which runs from inside the app being replaced.
    func install(stopEngine: @escaping () async -> Void, resumeEngine: @escaping () -> Void) {
        guard let release = available, !isBusy else { return }
        guard canInstall, FileManager.default.isWritableFile(atPath: target.deletingLastPathComponent().path) else {
            NSWorkspace.shared.open(release.page)
            return
        }
        progress = 0
        phase = .downloading
        let target = target
        Task {
            do {
                let file = try await DownloadWithProgress.run(release.dmg) { f in Task { @MainActor in self.progress = max(self.progress, f) } }
                defer { try? FileManager.default.removeItem(at: file) }
                phase = .installing
                let staged = try await Task.detached { try Self.stage(file, release, beside: target) }.value
                await stopEngine()
                do {
                    _ = try FileManager.default.replaceItemAt(target, withItemAt: staged)
                } catch {
                    try? FileManager.default.removeItem(at: staged)
                    resumeEngine()
                    throw UpdateError("Couldn't replace Pier in \(target.deletingLastPathComponent().lastPathComponent)")
                }
                relaunch()
            } catch {
                phase = .failed((error as? UpdateError)?.message ?? "The update didn't install: \(error.localizedDescription)")
            }
        }
    }

    /// Checks that the DMG is the published one and holds that Pier, and copies the app next to the
    /// installed one, so that taking its place is only a rename.
    nonisolated static func stage(_ dmg: URL, _ release: Release, beside target: URL) throws -> URL {
        if let want = release.sha256 {
            var hash = SHA256()
            let file = try FileHandle(forReadingFrom: dmg)
            defer { try? file.close() }
            while let piece = try file.read(upToCount: 4 << 20), !piece.isEmpty { hash.update(data: piece) }
            guard hash.finalize().map({ String(format: "%02x", $0) }).joined() == want else {
                throw UpdateError("The download is damaged. Try again")
            }
        }
        let fm = FileManager.default
        let mount = fm.temporaryDirectory.appendingPathComponent("pier-update-\(UUID().uuidString)")
        try fm.createDirectory(at: mount, withIntermediateDirectories: true)
        defer { try? fm.removeItem(at: mount) }
        try run("/usr/bin/hdiutil", ["attach", dmg.path, "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", mount.path])
        defer { try? run("/usr/bin/hdiutil", ["detach", mount.path, "-force"]) }
        let app = mount.appendingPathComponent("Pier.app")
        guard let bundle = Bundle(url: app), bundle.bundleIdentifier == "dev.kalki.pier",
              bundle.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String == release.version else {
            throw UpdateError("The download isn't the Pier it should be")
        }
        let staged = target.deletingLastPathComponent().appendingPathComponent(".Pier-\(release.version)-update.app")
        try? fm.removeItem(at: staged)
        do {
            try run("/usr/bin/ditto", [app.path, staged.path])
            try run("/usr/bin/codesign", ["--verify", "--deep", "--strict", staged.path])
        } catch {
            try? fm.removeItem(at: staged)
            throw error
        }
        return staged
    }

    /// Opens the new copy once this one has quit.
    private func relaunch() {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/sh")
        p.arguments = ["-c", "while kill -0 \(getpid()) 2>/dev/null; do sleep 0.2; done; /usr/bin/open \"$0\"", target.path]
        try? p.run()
        NSApp.terminate(nil)
    }

    @discardableResult
    private nonisolated static func run(_ tool: String, _ args: [String]) throws -> String {
        let p = Process(), pipe = Pipe()
        p.executableURL = URL(fileURLWithPath: tool)
        p.arguments = args
        p.standardOutput = pipe
        p.standardError = pipe
        try p.run()
        let out = String(decoding: pipe.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
        p.waitUntilExit()
        guard p.terminationStatus == 0 else {
            throw UpdateError("The update didn't install: \(out.split(separator: "\n").last.map(String.init) ?? tool)")
        }
        return out
    }

    nonisolated static func isNewer(_ a: String, than b: String) -> Bool {
        let x = a.split(separator: ".").map { Int($0) ?? 0 }, y = b.split(separator: ".").map { Int($0) ?? 0 }
        for i in 0..<max(x.count, y.count) {
            let l = i < x.count ? x[i] : 0, r = i < y.count ? y[i] : 0
            if l != r { return l > r }
        }
        return false
    }
}

struct UpdateError: Error {
    let message: String
    init(_ message: String) { self.message = message }
}

private final class DownloadWithProgress: NSObject, URLSessionDownloadDelegate, @unchecked Sendable {
    private let progress: @Sendable (Double) -> Void
    private var waiting: CheckedContinuation<URL, Error>?

    private init(_ progress: @escaping @Sendable (Double) -> Void) { self.progress = progress }

    static func run(_ url: URL, progress: @escaping @Sendable (Double) -> Void) async throws -> URL {
        let me = DownloadWithProgress(progress)
        let session = URLSession(configuration: .ephemeral, delegate: me, delegateQueue: nil)
        defer { session.finishTasksAndInvalidate() }
        return try await withCheckedThrowingContinuation { c in
            me.waiting = c
            session.downloadTask(with: url).resume()
        }
    }

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didWriteData _: Int64,
                    totalBytesWritten written: Int64, totalBytesExpectedToWrite expected: Int64) {
        if expected > 0 { progress(Double(written) / Double(expected)) }
    }

    /// The file is gone as soon as this returns, so it moves first.
    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didFinishDownloadingTo location: URL) {
        guard (downloadTask.response as? HTTPURLResponse)?.statusCode == 200 else { return finish(.failure(UpdateError("GitHub didn't send the update"))) }
        let file = FileManager.default.temporaryDirectory.appendingPathComponent("Pier-\(UUID().uuidString).dmg")
        finish(Result { try FileManager.default.moveItem(at: location, to: file); return file })
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        if error != nil { finish(.failure(UpdateError("Lost the connection to GitHub"))) }
    }

    private func finish(_ result: Result<URL, Error>) {
        waiting?.resume(with: result)
        waiting = nil
    }
}

// MARK: - In the window

/// Shows up in the top bar once a newer version is out.
struct UpdateButton: View {
    @ObservedObject var updater: Updater
    @ObservedObject var engine: Engine
    @State private var isPresented = false

    var body: some View {
        if let release = updater.available {
            Button { isPresented.toggle() } label: {
                Text("Update").font(.system(size: 12, weight: .semibold)).foregroundStyle(Chrome.accent)
                    .padding(.horizontal, Chrome.capsuleHorizontalPadding)
                    .frame(height: Chrome.capsuleHeight)
                    .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .chromeGlassCapsule()
            .help("Pier \(release.version) is out")
            .popover(isPresented: $isPresented, arrowEdge: .bottom) { details(release).padding(18).frame(width: 340) }
        }
    }

    private func details(_ release: Updater.Release) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            VStack(alignment: .leading, spacing: 2) {
                Text(verbatim: "Pier \(release.version)").font(.system(size: 14, weight: .semibold))
                Text(verbatim: "You have \(updater.current)").font(.system(size: 11.5)).foregroundStyle(Chrome.secondaryText)
            }
            if !release.notes.isEmpty {
                ScrollView { MarkdownText(text: release.notes).frame(maxWidth: .infinity, alignment: .leading).padding(.bottom, 6) }
                    .frame(maxHeight: 220)
                    .fixedSize(horizontal: false, vertical: true)
            }
            switch updater.phase {
            case .downloading: ProgressView(value: updater.progress) { Text("Downloading…").font(.system(size: 12)) }
            case .installing: HStack(spacing: 8) { ProgressView().controlSize(.small); Text("Installing. Pier restarts in a moment.").font(.system(size: 12)) }
            default:
                Text(verbatim: note).font(.system(size: 12)).foregroundStyle(failed ? Chrome.danger : Chrome.secondaryText)
                    .fixedSize(horizontal: false, vertical: true)
                Button("Update and Restart") {
                    updater.install(stopEngine: engine.stopForUpdate, resumeEngine: engine.resume)
                }
                .buttonStyle(.glassProminent).controlSize(.large)
            }
        }
    }

    private var failed: Bool { if case .failed = updater.phase { true } else { false } }
    private var isDownloading: Bool { engine.status?.downloads.contains { $0.onId == nil && $0.state != "failed" } ?? false }

    private var note: String {
        if case .failed(let why) = updater.phase { return why }
        let running = engine.status?.runtime.state == "ready"
        let others = engine.status?.partners.isEmpty == false ? " Update your other Macs too, they need the same version." : ""
        return (running ? "This stops the running model." : isDownloading ? "Your download goes on after the restart." : "Pier restarts when it's done.") + others
    }
}
