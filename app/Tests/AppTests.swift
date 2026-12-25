import Foundation

@main
struct AppTests {
    static var failed = 0

    static func check<T: Equatable>(_ got: T, _ want: T, _ what: String, line: Int = #line) {
        if got != want {
            failed += 1
            print("FAIL line \(line): \(what)\n  got  \(got)\n  want \(want)")
        }
    }

    @MainActor static func main() async throws {
        markdown()
        formulas()
        try sharing()
        try await conversation()
        try await updates()
        print(failed == 0 ? "All app tests passed" : "\(failed) failed")
        exit(failed == 0 ? 0 : 1)
    }

    /// How much memory a model can count on when only some of the Macs can share it.
    static func sharing() throws {
        func node(_ id: String, _ gb: Int) -> String {
            "{\"id\":\"\(id)\",\"port\":1,\"name\":\"\(id)\",\"host\":\"h\",\"modelId\":\"m\",\"kind\":\"laptop\",\"chip\":\"Apple M1\",\"cpuCores\":8,\"memoryBytes\":0,\"diskBytes\":0,\"thunderbolt\":[],\"memoryUsedBytes\":0,\"gpuBudgetBytes\":\(gb),\"modelState\":\"idle\"}"
        }
        func peer(_ id: String, _ gb: Int, paired: Bool = true) throws -> Peer {
            try JSONDecoder().decode(Peer.self, from: Data("{\"id\":\"\(id)\",\"ip\":\"\",\"port\":1,\"link\":\"usb\",\"paired\":\(paired),\"info\":\(node(id, gb))}".utf8))
        }
        let me = try JSONDecoder().decode(NodeInfo.self, from: Data(node("a", 12).utf8))
        let others = [try peer("b", 12), try peer("c", 27), try peer("d", 99, paired: false)].filter(\.paired)
        check(Status.budget(me, others, most: nil, owner: nil), 51, "any number of Macs")
        check(Status.budget(me, others, most: 2, owner: nil), 39, "two at most: the biggest helps")
        check(Status.budget(me, others, most: 2, owner: "b"), 24, "two at most: the one that has it takes part")
        check(Status.budget(me, [], most: 2, owner: nil), 12, "alone")
    }

    static func markdown() {
        check(Markdown.blocks("# Title\n\nOne\ntwo\n\n---\n> said\n> more"),
              [.heading(1, "Title"), .paragraph("One\ntwo"), .rule, .quote("said\nmore")], "basics")
        check(Markdown.blocks("- a\n  - b\n1. c\n10) d\n   goes on"),
              [.item(depth: 0, marker: "•", "a"), .item(depth: 1, marker: "•", "b"), .item(depth: 0, marker: "1.", "c"),
               .item(depth: 0, marker: "10)", "d\ngoes on")], "lists")
        check(Markdown.blocks("```python\nif x:\n    y = \"# not a title\"\n```\nafter"),
              [.code("python", "if x:\n    y = \"# not a title\""), .paragraph("after")], "code")
        check(Markdown.blocks("text\n```\nhalf writ"), [.paragraph("text"), .code("", "half writ")], "code still being written")
        check(Markdown.blocks("| a | b |\n|---|:-:|\n| 1 | x \\| y |\nend"),
              [.table([["a", "b"], ["1", "x | y"]]), .paragraph("end")], "table")
        check(Markdown.blocks("**Bold** start\n#hashtag\n-5 degrees\n2024 was"),
              [.paragraph("**Bold** start\n#hashtag\n-5 degrees\n2024 was")], "not blocks")
        check(String(Markdown.inline("a **b** `c_d` [e](https://f.g)").characters), "a b c_d e", "inline")
        check(String(Markdown.inline("half **written").characters), "half **written", "unfinished bold")
        check(Markdown.blocks(""), [], "nothing")
        for half in ["-", "##", "2.", "`", "| a | b |"] {
            check(Markdown.blocks("text\n\n\(half)", isWriting: true), [.paragraph("text")], "\(half) held back while writing")
        }
        check(Markdown.blocks("| a |\n|---|\n| 1 |\n| 2", isWriting: true), [.table([["a"], ["1"], ["2"]])], "table still being written")
        check(Markdown.blocks("It is 42", isWriting: true), [.paragraph("It is 42")], "text is shown at once")
    }

    static func formulas() {
        func shown(_ s: String) -> String { String(Markdown.inline(s).characters) }
        check(shown(#"so \(\frac{36}{24} = 1.5\) hours"#), "so 36/24 = 1.5 hours", "fraction")
        check(shown(#"\[ t = \frac{d + 1}{v_2} \times 10^{-3} \]"#), "t = (d + 1)/v₂ × 10⁻³", "display")
        check(shown(#"$x^2 \leq \sqrt{y}$"#), "x² ≤ √(y)", "dollars")
        check(shown(#"$$v_1=\frac{d_{12}}{t_1}=0.8\times 90, x_{max} \neq y_b$$"#), "v₁ = d₁₂/t₁ = 0.8 × 90, xₘₐₓ ≠ y_b", "small letters below")
        check(shown(#"\(x^{\frac{1}{2}} + y_{abc} = 90^\circ\)"#), "x^(1/2) + y_abc = 90°", "powers that stay big")
        check(shown("Set `$HOME/a_b` and `$PATH_x` = \\(x^2\\)"), "Set $HOME/a_b and $PATH_x = x²", "code is left alone")
        check(Markdown.blocks("So\n\n$$t_2=\\frac{d", isWriting: true), [.paragraph("So")], "half a formula held back")
        check(Markdown.blocks("So \\(a\\) and \\(b", isWriting: true), [.paragraph("So \\(a\\) and")], "only the open one")
        check(Markdown.blocks("```\necho $$\n", isWriting: true), [.code("", "echo $$\n")], "shell in code")
        check(shown("It costs $5 and $10 = cheap"), "It costs $5 and $10 = cheap", "prices stay")
        check(shown(#"C:\Users\me and \n"#).contains("Users"), true, "paths stay")
        check(shown(#"\(5 \text{ km/h} \cdot 2 * 3\)"#), "5 km/h · 2 * 3", "text and stars")
    }

    /// A whole chat against a pretend engine: words, thinking, an error, a stop, and the files.
    @MainActor static func conversation() async throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent("pier-chat-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: folder) }
        let server = try FakeEngine()
        let chat = Chat(port: server.port, folder: folder)
        chat.think = true

        server.reply = [#"{"choices":[{"delta":{"role":"assistant","content":""}}]}"#,
                        #"{"choices":[{"delta":{"reasoning":"Hmm"}}]}"#, #"{"choices":[{"delta":{"content":"Hello "}}]}"#,
                        #"{"choices":[{"delta":{"content":"there"}}]}"#,
                        #"{"choices":[{"delta":{},"finish_reason":"stop"}],"usage":{"completion_tokens":20}}"#, "[DONE]"]
        chat.draft = "  Hi\nyou "
        chat.send(thinks: true)
        check(chat.answering, true, "answering at once")
        await settled(chat)
        let answer = chat.current.messages.last!
        check([answer.text, answer.thinking, answer.note ?? "-"], ["Hello there", "Hmm", "-"], "answer")
        check(answer.speed != nil && answer.thoughtFor != nil, true, "speed and thinking time")
        check(server.asked.contains(#""enable_thinking":true"#) && server.asked.contains(#""content":"Hi\nyou""#), true, "what was asked")
        check(chat.current.title, "Hi", "title")

        server.reply = [#"{"choices":[{"delta":{"content":"Once"}}]}"#, #"{"error":{"message":"It ran out of memory"}}"#]
        chat.draft = "More"
        chat.send(thinks: false)
        await settled(chat)
        check([chat.current.messages.last!.text, chat.current.messages.last!.note ?? "-"], ["Once", "It ran out of memory"], "error")
        check(server.asked.contains("enable_thinking"), false, "no switch for a model without one")
        check(server.asked.contains("Hello there") && !server.asked.contains("Hmm"), true, "history without the thinking")

        server.reply = [#"{"choices":[{"delta":{"content":"cut"}}]}"#]
        chat.retry(thinks: false)
        await settled(chat)
        check([chat.current.messages.count, chat.current.messages.last!.text.count], [4, 3], "retry replaces the answer")
        check(chat.current.messages.last!.note, "The connection to the model was lost", "ended without saying so")

        server.reply = [#"{"choices":[{"delta":{"content":"long"}}]}"#]
        server.hangs = true
        chat.draft = "Go on"
        chat.send(thinks: false)
        try await Task.sleep(for: .seconds(0.4))
        chat.stop()
        check([chat.answering ? "answering" : "stopped", chat.current.messages.last!.role.rawValue], ["stopped", "user"], "stopped before a word was shown")
        server.hangs = false

        let first = chat.current
        chat.new()
        check(chat.current.messages.isEmpty, true, "new chat")
        let again = Chat(port: server.port, folder: folder)
        check(again.saved.map(\.id), [first.id], "saved")
        check(again.saved.first?.messages.map(\.text), first.messages.map(\.text), "saved in full")
        again.delete(again.saved[0])
        check(Chat(port: server.port, folder: folder).saved.count, 0, "deleted")

        let nobody = Chat(port: 1, folder: folder)
        nobody.draft = "Hi"
        nobody.send(thinks: false)
        await settled(nobody)
        check(nobody.current.messages.last!.note, "Pier's engine isn't running", "no engine")
    }

    /// Reading GitHub's answer, and refusing every download that isn't the published Pier.
    @MainActor static func updates() async throws {
        check(["0.3.1", "0.10", "1.0", "0.3.0", "0.2.9", "0.3"].map { Updater.isNewer($0, than: "0.3.0") }, [true, true, true, false, false, false], "newer")
        let fm = FileManager.default
        let dir = fm.temporaryDirectory.appendingPathComponent("pier-updates-\(UUID().uuidString)")
        defer { try? fm.removeItem(at: dir) }
        let app = dir.appendingPathComponent("dmg/Pier.app"), installed = dir.appendingPathComponent("Applications/Pier.app")
        for d in [app.appendingPathComponent("Contents/MacOS"), installed] { try fm.createDirectory(at: d, withIntermediateDirectories: true) }
        try fm.copyItem(atPath: "/usr/bin/true", toPath: app.appendingPathComponent("Contents/MacOS/Pier").path)
        let plist = ["CFBundleIdentifier": "dev.kalki.pier", "CFBundleShortVersionString": "0.4.0", "CFBundleExecutable": "Pier"]
        try PropertyListSerialization.data(fromPropertyList: plist, format: .xml, options: 0).write(to: app.appendingPathComponent("Contents/Info.plist"))
        func sh(_ line: String) -> String {
            let p = Process(), out = Pipe()
            p.executableURL = URL(fileURLWithPath: "/bin/sh"); p.arguments = ["-c", line]; p.standardOutput = out; p.standardError = FileHandle.nullDevice
            try? p.run()
            return String(decoding: out.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
        }
        let dmg = dir.appendingPathComponent("Pier.dmg")
        _ = sh("codesign --force --sign - '\(app.path)'; hdiutil create -quiet -srcfolder '\(dir.path)/dmg' '\(dmg.path)'")
        let sha = String(sh("shasum -a 256 '\(dmg.path)'").prefix(64))

        let answer = #"{"tag_name":"v0.4.0","html_url":"https://a.b/r","body":"New","assets":[{"name":"x.txt","browser_download_url":"https://a.b/x"},{"name":"Pier-0.4.0.dmg","browser_download_url":"\#(dmg.absoluteString)","digest":"sha256:\#(sha)"}]}"#
        let release = Updater.release(from: Data(answer.utf8))!
        check([release.version, release.notes, release.sha256 ?? "-"], ["0.4.0", "New", sha], "GitHub's answer")
        check(Updater.release(from: Data(#"{"tag_name":"v1","html_url":"https://a.b","assets":[]}"#.utf8)), nil, "a release without a download")

        // The daily question: what it says, when it counts, and that GitHub is told nothing.
        let suite = "pier-tests-\(UUID().uuidString)", defaults = UserDefaults(suiteName: suite)!
        defer { defaults.removePersistentDomain(forName: suite) }
        let site = try FakeEngine(), github = try FakeEngine()
        site.plain = answer
        github.plain = answer
        let urls = [site.port, github.port].map { URL(string: "http://127.0.0.1:\($0)/latest")! }
        try fm.createDirectory(at: installed.appendingPathComponent("Contents/Resources/python"), withIntermediateDirectories: true)
        func updater(_ sources: [URL]) -> Updater { Updater(current: "0.3.1", sources: sources, target: installed, defaults: defaults) }
        func said(_ e: FakeEngine) -> [String: String] {
            let line = e.asked.split(separator: "\r\n").first.map(String.init) ?? "", path = line.split(separator: " ").dropFirst().first.map(String.init) ?? ""
            return Dictionary(uniqueKeysWithValues: (URLComponents(string: path)?.queryItems ?? []).map { ($0.name, $0.value ?? "") })
        }
        let first = updater(urls)
        first.start(macs: { 2 })
        check(await first.check(), true, "the site answers")
        check(first.available?.version, "0.4.0", "newer one found")
        check(said(site).keys.sorted(), ["chip", "kind", "macs", "os", "since", "v"], "everything it says")
        check([said(site)["kind"], said(site)["v"], said(site)["macs"], said(site)["since"]], ["new", "0.3.1", "2", Updater.today()], "a new install")
        check(said(site)["chip"]?.hasPrefix("M"), true, "chip")
        check(github.asked, "", "GitHub isn't needed")
        check(defaults.string(forKey: "lastCheckDay"), Updater.today(), "counted today")
        await first.check()
        check(said(site)["kind"], "check", "not new twice")
        defaults.removeObject(forKey: "lastCheckDay")
        await first.check(manual: true)
        check(said(site)["kind"], "manual", "from the menu")
        check(defaults.string(forKey: "lastCheckDay"), nil, "the menu doesn't use up the day")
        check(await updater([URL(string: "http://127.0.0.1:1/latest")!, urls[1]]).check(), true, "GitHub steps in")
        check([github.asked.hasPrefix("GET /latest HTTP"), said(github).isEmpty], [true, true], "and is told nothing")
        defaults.removeObject(forKey: "installedOn")
        defaults.set("0 0 1 1", forKey: "NSWindow Frame PierMain")
        updater(urls).start(macs: { 1 })
        check(defaults.string(forKey: "installedOn"), "before-0.3.1", "an earlier Pier was here")

        func refused(_ version: String, _ sha: String?) -> String {
            let r = Updater.Release(version: version, notes: "", page: release.page, dmg: dmg, sha256: sha)
            do { return "took \(try Updater.stage(dmg, r, beside: installed).lastPathComponent)" } catch { return (error as? UpdateError)?.message ?? "\(error)" }
        }
        check(refused("0.4.0", String(repeating: "0", count: 64)), "The download is damaged. Try again", "wrong checksum")
        check(refused("0.5.0", sha), "The download isn't the Pier it should be", "wrong version")
        check(refused("0.4.0", sha), "took .Pier-0.4.0-update.app", "the right one")
        check(sh("ls -A '\(installed.deletingLastPathComponent().path)'; mount | grep -c pier-update"), ".Pier-0.4.0-update.app\nPier.app\n0\n", "nothing left mounted")
    }

    @MainActor static func settled(_ chat: Chat) async {
        for _ in 0..<500 where chat.answering { try? await Task.sleep(for: .milliseconds(10)) }
    }
}

/// Answers every request with `reply`, as pierd streams it.
final class FakeEngine: @unchecked Sendable {
    let port: Int
    var reply: [String] = [], asked = "", hangs = false
    /// A whole JSON answer instead of a stream.
    var plain: String?
    private let listener: Int32

    init() throws {
        let s = socket(AF_INET, SOCK_STREAM, 0)
        listener = s
        var at = sockaddr_in()
        at.sin_family = sa_family_t(AF_INET)
        at.sin_addr.s_addr = inet_addr("127.0.0.1")
        var size = socklen_t(MemoryLayout<sockaddr_in>.size)
        withUnsafeMutablePointer(to: &at) { p in
            p.withMemoryRebound(to: sockaddr.self, capacity: 1) { _ = bind(s, $0, size); _ = getsockname(s, $0, &size) }
        }
        listen(s, 8)
        port = Int(UInt16(bigEndian: at.sin_port))
        Thread.detachNewThread { [self] in while true { answer(accept(listener, nil, nil)) } }
    }

    private func answer(_ c: Int32) {
        var got = Data(), buffer = [UInt8](repeating: 0, count: 65536)
        while true {  // headers and the whole body
            let n = read(c, &buffer, buffer.count)
            if n <= 0 { break }
            got.append(contentsOf: buffer[0..<n])
            let s = String(decoding: got, as: UTF8.self)
            guard let head = s.range(of: "\r\n\r\n") else { continue }
            let body = s.firstMatch(of: /(?i)content-length: (\d+)/).flatMap { Int($0.1) } ?? 0
            if s[head.upperBound...].utf8.count >= body { break }
        }
        asked = String(decoding: got, as: UTF8.self)
        func send(_ s: String) { _ = s.withCString { write(c, $0, strlen($0)) } }
        if let plain {
            send("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: \(plain.utf8.count)\r\nConnection: close\r\n\r\n\(plain)")
            close(c)
            return
        }
        send("HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n")
        for r in reply { send("data: \(r)\n\n"); usleep(20000) }
        if hangs { usleep(1_500_000) }
        close(c)
    }
}
