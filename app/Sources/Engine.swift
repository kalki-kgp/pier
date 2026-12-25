import AppKit
import Foundation

// MARK: - Wire types (pierd's JSON, snake_case)

struct TBPort: Codable, Equatable { let id: String?; let gbps: Int?; let generation: Int?; let connected: Bool }

struct NodeInfo: Codable, Equatable {
    let id: String
    let port: Int
    let name: String
    let host: String
    let modelId: String
    let kind: String
    let chip: String
    let cpuCores: Int
    let gpuCores: Int?
    let memoryBytes: Int64
    let diskBytes: Int64
    let thunderbolt: [TBPort]
    let memoryUsedBytes: Int64
    let gpuBudgetBytes: Int64
    let model: String?
    let modelState: String
    let role: String?
    let layers: [Int]?
    let progress: Progress?
    let diskFreeBytes: Int64?
    let version: String?
    /// Macs can only run a model together when this is the same on both.
    let linkVersion: Int?
}

/// Bytes of its share of a split model a Mac has downloaded so far.
struct Progress: Codable, Equatable {
    let done: Int64
    let total: Int64
    var fraction: Double { total > 0 ? min(1, Double(done) / Double(total)) : 0 }
    var text: String { "\(Fmt.size(done)) of \(Fmt.size(total))" }
}

/// Both Macs show the same code; the person compares them and confirms on each.
struct PairingInfo: Codable, Equatable { let peerId: String; let peerName: String; let code: String; let expires: Double }

struct Unreachable: Codable, Equatable, Identifiable { let id: String; let name: String; let error: String }

struct SplitInfo: Codable, Equatable {
    let role: String
    let rank: Int
    let state: String
    let error: String?
    let layers: [Int]?
    let repo: String
    let split: [Int]
    let progress: Progress?
}

struct ServerInfo: Codable, Equatable {
    let port: Int
    let endpoint: String
    let startedAt: Double
    let mode: String
    /// The paired Mac that runs the model this one answers for.
    let on: String?
}

struct RuntimeInfo: Codable, Equatable {
    let state: String
    let error: String?
    let repo: String?
    let loadedAt: Double?
    let weightsBytes: Int64
    let active: Int
    let queued: Int
    let served: Int
    let tokensOut: Int
    let lastTps: Double?
    let lastPromptTps: Double?
    let peakBytes: Int64
    let metalActiveBytes: Int64
}

struct HardwareInfo: Codable, Equatable {
    let thunderboltPorts: Int
    let thunderboltGeneration: Int?
    let rdma: String
    let diskFreeBytes: Int64
}

struct Peer: Codable, Equatable, Identifiable {
    let id: String
    let ip: String
    let port: Int
    let link: String
    let info: NodeInfo
    let reachable: Bool?
    let paired: Bool
    let latencyMs: Double?
}

struct ClusterInfo: Codable, Equatable { let nodes: Int; let machines: Int; let memoryBytes: Int64; let memoryUsedBytes: Int64 }

struct Download: Codable, Equatable, Identifiable {
    var id: String { repo + (onId ?? "") }
    let repo: String
    let total: Int64?
    let done: Int64
    let state: String
    let error: String?
    let secondsLeft: Int?
    /// The paired Mac it goes to; nil for this one.
    let on: String?
    let onId: String?
    var fraction: Double { guard let total, total > 0 else { return 0 }; return min(1, Double(done) / Double(total)) }
}

struct Status: Codable, Equatable {
    let node: NodeInfo
    let server: ServerInfo
    let runtime: RuntimeInfo
    let hardware: HardwareInfo
    let peers: [Peer]
    let cluster: ClusterInfo
    let downloads: [Download]
    let split: SplitInfo?
    let pairing: PairingInfo?
    let unreachable: [Unreachable]

    /// The Macs a model can be split with.
    var partners: [Peer] { peers.filter { $0.reachable != false && $0.paired } }

    /// Model memory across this Mac and its paired ones, or the best `most` of them. `owner` has the model, so it takes part.
    func clusterBudget(most: Int?, owner: String?) -> Int64 { Self.budget(node, partners, most: most, owner: owner) }

    static func budget(_ node: NodeInfo, _ partners: [Peer], most: Int?, owner: String?) -> Int64 {
        let others = partners.sorted { ($0.id == owner ? 1 : 0, $0.info.gpuBudgetBytes) > ($1.id == owner ? 1 : 0, $1.info.gpuBudgetBytes) }
        return others.prefix((most ?? .max) - 1).reduce(node.gpuBudgetBytes) { $0 + $1.info.gpuBudgetBytes }
    }
    var hasPeers: Bool { !partners.isEmpty }
}

struct LocalModel: Codable, Equatable, Identifiable {
    var id: String { repo }
    let repo: String
    let sizeBytes: Int64
    let diskBytes: Int64
    /// Less than its size when part of the model stays on the SSD.
    let memoryBytes: Int64
    let fit: String
    let splittable: Bool
    /// How many Macs can share it; nil when any number can.
    let mostMacs: Int?
    /// The paired Mac it is on; nil for this one.
    let on: String?
    let onId: String?
    /// Whether thinking before the answer can be switched on and off.
    let thinks: Bool?
    /// Layers of it kept on this Mac, for a model on a paired one.
    let keptBytes: Int64?
}

struct CatalogModel: Codable, Equatable, Identifiable {
    var id: String { repo }
    let repo: String
    let sizeBytes: Int64?
    let downloads: Int
    let likes: Int
    let gated: Bool
    /// fits, tight, together (it takes several Macs), too_big or unknown.
    let fit: String
    /// The Mac it fits on, when that isn't this one.
    let on: String?
    /// The id of the Mac to download it to.
    let best: String
}

/// A Mac a model can be downloaded to.
struct MacChoice: Identifiable, Equatable { let id: String; let name: String; let isThisMac: Bool; let free: Int64? }

// MARK: - Engine

/// Starts pierd if nothing is listening, polls it, and sends it commands.
@MainActor
final class Engine: ObservableObject {
    @Published private(set) var status: Status?
    @Published private(set) var local: [LocalModel] = []
    @Published private(set) var connected = false
    @Published var problem: String?
    @Published var selectedRepo: String? {
        didSet { if !isStandIn { UserDefaults.standard.set(selectedRepo, forKey: "selectedRepo") } }
    }
    /// Set while another model takes the place of the chosen one, whose Mac isn't answering.
    private var isStandIn = false

    let port: Int
    private var process: Process?
    private var isPaused = false
    private let session: URLSession
    private var base: URL { URL(string: "http://127.0.0.1:\(port)")! }
    private var lastDownloadCount = 0
    private var missing = 0

    init() {
        port = Int(ProcessInfo.processInfo.environment["PIER_PORT"] ?? "") ?? 52500
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 5
        session = URLSession(configuration: config)
        selectedRepo = UserDefaults.standard.string(forKey: "selectedRepo")
        Task { await run() }
    }

    /// The Python and engine to run: the copy inside the app (release builds), else a dev
    /// checkout's venv (PIER_ENGINE, ../engine beside the app, or ~/Developer/pier/engine).
    private var engineLaunch: (python: URL, dir: URL, env: [String: String])? {
        let fm = FileManager.default
        if let res = Bundle.main.resourceURL {
            let python = res.appendingPathComponent("python/bin/python3.13")
            let engine = res.appendingPathComponent("engine")
            if fm.isExecutableFile(atPath: python.path) {
                return (python, engine, ["PYTHONPATH": "\(engine.path):\(engine.path)/site-packages",
                                         "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1"])
            }
        }
        var candidates: [URL] = []
        if let env = ProcessInfo.processInfo.environment["PIER_ENGINE"] { candidates.append(URL(fileURLWithPath: env)) }
        candidates.append(Bundle.main.bundleURL.deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("engine"))
        candidates.append(fm.homeDirectoryForCurrentUser.appendingPathComponent("Developer/pier/engine"))
        for dir in candidates {
            let python = dir.appendingPathComponent(".venv/bin/python")
            if fm.isExecutableFile(atPath: python.path) { return (python, dir, [:]) }
        }
        return nil
    }

    private func run() async {
        if await fetchStatus() == false { launch() }
        var tick = 0
        while true {
            if isPaused { try? await Task.sleep(for: .seconds(1)); continue }
            let ok = await fetchStatus()
            if ok && (tick % 3 == 0 || (status?.downloads.count ?? 0) != lastDownloadCount) {
                lastDownloadCount = status?.downloads.count ?? 0
                await refreshLocal()
            }
            if !ok, process == nil || process?.isRunning == false, tick > 3 { launch() }
            tick += 1
            try? await Task.sleep(for: .seconds(1))
        }
    }

    private func launch() {
        guard let (python, dir, extra) = engineLaunch else {
            problem = "Can't find Pier's engine"
            return
        }
        let p = Process()
        p.executableURL = python
        p.arguments = ["-m", "pierd"]
        p.currentDirectoryURL = dir
        var env = ProcessInfo.processInfo.environment
        env.merge(extra) { _, new in new }
        env["PIER_PARENT_PID"] = String(getpid())
        env["PIER_PORT"] = String(port)
        p.environment = env
        let logs = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/Pier")
        try? FileManager.default.createDirectory(at: logs, withIntermediateDirectories: true)
        let logURL = logs.appendingPathComponent("pierd.log")
        FileManager.default.createFile(atPath: logURL.path, contents: nil)
        if let handle = try? FileHandle(forWritingTo: logURL) {
            p.standardOutput = handle
            p.standardError = handle
        }
        do {
            try p.run()
            process = p
        } catch {
            problem = "The engine didn't start: \(error.localizedDescription)"
        }
    }

    func shutdown() {
        process?.terminate()
    }

    /// Ends the engine and waits until it's gone, so that nothing runs from the app being replaced.
    func stopForUpdate() async {
        isPaused = true
        guard let process, process.isRunning else { return }
        process.terminate()
        for _ in 0..<100 where process.isRunning { try? await Task.sleep(for: .milliseconds(100)) }
        if process.isRunning { kill(process.processIdentifier, SIGKILL) }
    }

    func resume() { isPaused = false }

    // MARK: Reads

    private static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        return d
    }()

    private func get<T: Decodable>(_ path: String, as: T.Type) async throws -> T {
        let (data, _) = try await session.data(from: URL(string: path, relativeTo: base)!)
        return try Self.decoder.decode(T.self, from: data)
    }

    @discardableResult
    private func fetchStatus() async -> Bool {
        do {
            let s = try await get("/pier/status", as: Status.self)
            if s != status { status = s }
            // The picker follows whatever is actually being served, however it was started.
            if s.runtime.state == "ready" || s.split?.role == "coordinator", let repo = s.runtime.repo, repo != selectedRepo { selectedRepo = repo }
            if !connected { connected = true; problem = nil }
            return true
        } catch {
            connected = false
            return false
        }
    }

    func refreshLocal() async {
        guard let models = try? await get("/pier/models/local", as: [LocalModel].self) else { return }
        if models != local { local = models }
        // A model on another Mac shows up some seconds after the start, once that Mac has answered.
        missing = models.contains { $0.repo == selectedRepo } ? 0 : missing + 1
        if let chosen = UserDefaults.standard.string(forKey: "selectedRepo"), chosen != selectedRepo, models.contains(where: { $0.repo == chosen }) {
            selectedRepo = chosen
        } else if selectedRepo == nil || missing > 5 {
            isStandIn = true
            selectedRepo = status?.runtime.repo ?? models.first(where: { $0.fit != "too_big" })?.repo ?? models.first?.repo
            isStandIn = false
        }
    }

    func search(_ query: String) async throws -> [CatalogModel] {
        var c = URLComponents(string: "/pier/models/search")!
        c.queryItems = [URLQueryItem(name: "q", value: query)]
        var req = URLRequest(url: c.url(relativeTo: base)!)
        req.timeoutInterval = 20
        let (data, _) = try await session.data(for: req)
        return try Self.decoder.decode([CatalogModel].self, from: data)
    }

    // MARK: Commands

    private func post(_ path: String, _ body: [String: String] = [:]) async {
        var req = URLRequest(url: URL(string: path, relativeTo: base)!)
        req.httpMethod = "POST"
        req.httpBody = try? JSONSerialization.data(withJSONObject: body)
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.timeoutInterval = 60  // starting a split asks the Hub and every Mac first
        do {
            let (data, response) = try await session.data(for: req)
            if let http = response as? HTTPURLResponse, http.statusCode >= 400,
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               let err = obj["error"] as? [String: Any], let message = err["message"] as? String {
                problem = message
            }
        } catch {
            problem = error.localizedDescription
        }
        await fetchStatus()
        await refreshLocal()
    }

    func start() {
        guard let repo = selectedRepo else { return }
        selectedRepo = repo  // now it is the chosen one, if it was a stand-in
        Task { await post("/pier/load", ["repo": repo]) }
    }

    func stop() {
        if status?.split?.role == "coordinator" { Task { await post("/pier/cluster/stop") } }
        else { Task { await post("/pier/unload") } }
    }

    func pair(_ peer: Peer) { Task { await post("/pier/pair/start", ["peer": peer.id]) } }
    func confirmPairing() { Task { await post("/pier/pair/confirm") } }
    func cancelPairing() { Task { await post("/pier/pair/cancel") } }
    func unpair(_ peer: Peer) { Task { await post("/pier/pair/forget", ["peer": peer.id]) } }

    /// Across Macs even when one would do; `start` splits by itself when it has to.
    func startSplit() {
        guard let repo = selectedRepo else { return }
        selectedRepo = repo
        Task { await post("/pier/cluster/start", ["repo": repo]) }
    }

    /// Models on this Mac, then those on each paired one, under its name.
    var shelves: [(title: String, models: [LocalModel])] {
        let macs = local.reduce(into: [String?]()) { if !$0.contains($1.on) { $0.append($1.on) } }
        return macs.map { mac in (mac.map { "On \($0)" } ?? "On this Mac", local.filter { $0.on == mac }) }
    }

    /// Whether a model that is too big for one Mac fits once split across those that answer.
    func fitsCluster(_ model: LocalModel) -> Bool {
        guard model.splittable, let status, status.hasPeers else { return false }
        return Double(model.memoryBytes) * 1.15 <= Double(status.clusterBudget(most: model.mostMacs, owner: model.onId))
    }

    func select(_ repo: String) {
        selectedRepo = repo
        // Switching while serving swaps the model in place.
        if let rt = status?.runtime, rt.state == "ready", rt.repo != repo { start() }
    }

    /// This Mac and the paired ones.
    var macs: [MacChoice] {
        guard let status else { return [] }
        return [MacChoice(id: status.node.id, name: status.node.name, isThisMac: true, free: status.node.diskFreeBytes)]
            + status.partners.filter { $0.link != "same" }
                .map { MacChoice(id: $0.id, name: $0.info.name, isThisMac: false, free: $0.info.diskFreeBytes) }
    }

    /// `mac` is a paired Mac's id; nil means this one.
    func download(_ repo: String, on mac: String? = nil) { send("download", repo, mac) }
    func cancel(_ repo: String, on mac: String? = nil) { send("cancel", repo, mac) }
    func delete(_ repo: String, on mac: String? = nil) { send("delete", repo, mac) }

    private func send(_ what: String, _ repo: String, _ mac: String?) {
        Task { await post("/pier/models/\(what)", mac.map { ["repo": repo, "mac": $0] } ?? ["repo": repo]) }
    }
}

// MARK: - Formatting

enum Fmt {
    /// RAM in the binary units Apple sells it in: 16 GB, 24 GB.
    static func memory(_ bytes: Int64) -> String {
        let gb = Double(bytes) / 1_073_741_824
        return gb >= 10 || gb.rounded() == gb ? "\(Int(gb.rounded())) GB" : String(format: "%.1f GB", gb)
    }

    /// A disk's marketed size: the reported capacity rounds up to the next tier (245 → 256 GB).
    static func disk(_ bytes: Int64) -> String {
        let gb = Double(bytes) / 1e9
        for tier in [64.0, 128, 256, 512, 1024, 2048, 4096, 8192] where gb <= tier * 1.0 {
            return tier >= 1024 ? "\(Int(tier / 1024)) TB" : "\(Int(tier)) GB"
        }
        return String(format: "%.0f TB", gb / 1000)
    }

    static func size(_ bytes: Int64?) -> String {
        guard let bytes, bytes > 0 else { return "—" }
        let gb = Double(bytes) / 1e9
        return gb >= 1 ? String(format: "%.1f GB", gb) : String(format: "%.0f MB", gb * 1000)
    }

    static func duration(_ seconds: Double) -> String {
        let s = Int(seconds)
        return String(format: "%02d:%02d:%02d", s / 3600, (s % 3600) / 60, s % 60)
    }

    /// "40 s", "12 min", "1 h 20 min"
    static func wait(_ seconds: Int) -> String {
        if seconds < 60 { return "\(max(seconds, 1)) s" }
        let minutes = (seconds + 30) / 60
        return minutes < 60 ? "\(minutes) min" : "\(minutes / 60) h \(minutes % 60) min"
    }

    /// "mlx-community/Qwen3-0.6B-4bit" → "mlx-community"
    static func maker(_ repo: String) -> String { repo.split(separator: "/").first.map(String.init) ?? repo }

    static func count(_ n: Int) -> String {
        n >= 1_000_000 ? String(format: "%.1fM", Double(n) / 1e6)
            : n >= 1000 ? String(format: "%.1fK", Double(n) / 1e3) : "\(n)"
    }

    /// "mlx-community/Qwen3-0.6B-4bit" → "Qwen3-0.6B-4bit"
    static func modelName(_ repo: String) -> String {
        repo.split(separator: "/").last.map(String.init) ?? repo
    }
}
