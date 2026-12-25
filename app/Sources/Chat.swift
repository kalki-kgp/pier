import AppKit
import Foundation

/// What the main part of the window shows.
@MainActor
final class Screen: ObservableObject {
    enum Pane { case cluster, models, chat }
    @Published var pane: Pane = .cluster
}

struct ChatMessage: Codable, Equatable, Identifiable {
    enum Role: String, Codable { case user, assistant }
    var id = UUID()
    let role: Role
    var text = ""
    var thinking = ""
    var thoughtFor: Double?
    var speed: Double?
    /// Why the answer ended early, in words for a person.
    var note: String?
}

struct Conversation: Codable, Equatable, Identifiable {
    var id = UUID()
    var messages: [ChatMessage] = []
    var updated = Date()

    var title: String {
        let first = messages.first { $0.role == .user }?.text.split(whereSeparator: \.isNewline).first.map(String.init) ?? "New chat"
        return first.count > 48 ? first.prefix(47).trimmingCharacters(in: .whitespaces) + "…" : first
    }
}

/// Conversations with the model that is running, through Pier's own API. Each is a file in
/// Application Support; nothing leaves these Macs.
@MainActor
final class Chat: ObservableObject {
    @Published private(set) var current = Conversation()
    @Published private(set) var saved: [Conversation] = []
    @Published private(set) var answering = false
    @Published var draft = ""
    @Published var think = UserDefaults.standard.bool(forKey: "chatThinks") {
        didSet { UserDefaults.standard.set(think, forKey: "chatThinks") }
    }

    private let port: Int
    private let folder: URL
    private var task: Task<Void, Never>?
    private let session: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.timeoutIntervalForRequest = 600  // reading a long conversation can take minutes before the first word
        return URLSession(configuration: c)
    }()

    init(port: Int, folder: URL? = nil) {
        self.port = port
        self.folder = folder ?? FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/Pier/chats")
        let files = (try? FileManager.default.contentsOfDirectory(at: self.folder, includingPropertiesForKeys: nil)) ?? []
        saved = files.filter { $0.pathExtension == "json" }
            .compactMap { try? JSONDecoder().decode(Conversation.self, from: Data(contentsOf: $0)) }
            .sorted { $0.updated > $1.updated }
    }

    // MARK: Conversations

    func new() {
        stop()
        current = Conversation()
    }

    func open(_ conversation: Conversation) {
        stop()
        current = conversation
    }

    func delete(_ conversation: Conversation) {
        if conversation.id == current.id { new() }
        saved.removeAll { $0.id == conversation.id }
        try? FileManager.default.removeItem(at: file(conversation))
    }

    private func file(_ c: Conversation) -> URL { folder.appendingPathComponent("\(c.id.uuidString).json") }

    private func save(_ conversation: Conversation) {
        saved.removeAll { $0.id == conversation.id }
        saved.insert(conversation, at: 0)
        do {
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            try JSONEncoder().encode(conversation).write(to: file(conversation), options: .atomic)
        } catch {
            NSLog("Pier couldn't save a chat: \(error)")
        }
    }

    // MARK: Asking

    /// `thinks`: whether the running model has a switch for it.
    func send(thinks: Bool) {
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !answering else { return }
        draft = ""
        current.messages.append(ChatMessage(role: .user, text: text))
        answer(thinks: thinks)
    }

    func retry(thinks: Bool) {
        guard !answering, current.messages.last?.role == .assistant else { return }
        current.messages.removeLast()
        answer(thinks: thinks)
    }

    func stop() {
        guard let task else { return }
        task.cancel()
        self.task = nil
        answering = false
        if var last = current.messages.last, last.role == .assistant {
            if last.text.isEmpty && last.thinking.isEmpty { current.messages.removeLast() } else {
                last.note = "Stopped"
                current.messages[current.messages.count - 1] = last
            }
        }
        save(current)
    }

    private func answer(thinks: Bool) {
        let said = current.messages.filter { !$0.text.isEmpty }.map { ["role": $0.role.rawValue, "content": $0.text] }
        var body: [String: Any] = ["messages": said, "stream": true, "max_tokens": 8192]
        if thinks { body["chat_template_kwargs"] = ["enable_thinking": think] }
        current.messages.append(ChatMessage(role: .assistant))
        current.updated = Date()
        save(current)
        answering = true
        let (chat, message) = (current.id, current.messages.last!.id)
        task = Task { [weak self] in
            await self?.stream(body) { change in
                guard let self, !Task.isCancelled, self.current.id == chat,
                      let i = self.current.messages.lastIndex(where: { $0.id == message }) else { return }
                change(&self.current.messages[i])
            }
            guard let self, !Task.isCancelled, self.current.id == chat else { return }
            self.answering = false
            self.task = nil
            self.save(self.current)
        }
    }

    private struct Chunk: Decodable {
        struct Choice: Decodable {
            struct Delta: Decodable { let content: String?; let reasoning: String? }
            let delta: Delta?
            let finish_reason: String?
        }
        struct Usage: Decodable { let completion_tokens: Int? }
        struct Problem: Decodable { let message: String? }
        let choices: [Choice]?
        let usage: Usage?
        let error: Problem?
    }

    private func stream(_ body: [String: Any], update: ((inout ChatMessage) -> Void) -> Void) async {
        var request = URLRequest(url: URL(string: "http://127.0.0.1:\(port)/v1/chat/completions")!)
        request.httpMethod = "POST"
        request.httpBody = try? JSONSerialization.data(withJSONObject: body)
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let clock = ContinuousClock(), decoder = JSONDecoder()
        func seconds(_ from: ContinuousClock.Instant, _ to: ContinuousClock.Instant) -> Double {
            let d = from.duration(to: to).components
            return Double(d.seconds) + Double(d.attoseconds) / 1e18
        }
        var (text, thinking, tokens) = ("", "", 0)
        var first: ContinuousClock.Instant?, last = clock.now, shown = clock.now, thought: Double?, whole = false
        do {
            let (bytes, response) = try await session.bytes(for: request)
            guard (response as? HTTPURLResponse)?.statusCode == 200 else {
                var data = Data()
                for try await b in bytes { data.append(b) }
                let said = (try? decoder.decode(Chunk.self, from: data))?.error?.message
                return update { $0.note = said ?? "The model didn't answer" }
            }
            for try await line in bytes.lines {
                guard line.hasPrefix("data:") else { continue }
                let payload = line.dropFirst(5).trimmingCharacters(in: .whitespaces)
                if payload == "[DONE]" { whole = true; break }
                guard let chunk = try? decoder.decode(Chunk.self, from: Data(payload.utf8)) else { continue }
                if let problem = chunk.error {
                    let (t, r) = (text, thinking)
                    return update { $0.text = t; $0.thinking = r; $0.note = problem.message ?? "The model stopped" }
                }
                tokens = chunk.usage?.completion_tokens ?? tokens
                guard let choice = chunk.choices?.first else { continue }
                let (more, idea) = (choice.delta?.content ?? "", choice.delta?.reasoning ?? "")
                if !more.isEmpty || !idea.isEmpty {
                    last = clock.now
                    first = first ?? last
                    if !more.isEmpty, thought == nil, !thinking.isEmpty { thought = seconds(first!, last) }
                    text += more
                    thinking += idea
                }
                if choice.finish_reason == "length" { update { $0.note = "It reached the length limit" } }
                if seconds(shown, clock.now) > 0.05 {  // the screen doesn't need every single word
                    shown = clock.now
                    let (t, r, s) = (text, thinking, thought)
                    update { $0.text = t; $0.thinking = r; $0.thoughtFor = s }
                }
            }
            let took = first.map { seconds($0, last) } ?? 0
            update {
                $0.text = text.trimmingCharacters(in: .newlines)
                $0.thinking = thinking.trimmingCharacters(in: .whitespacesAndNewlines)
                $0.thoughtFor = thought
                if tokens > 8, took > 0 { $0.speed = Double(tokens - 1) / took }
                if !whole { $0.note = "The connection to the model was lost" }
            }
        } catch {
            if Task.isCancelled { return }
            update {
                $0.text = text
                $0.thinking = thinking
                $0.note = (error as? URLError)?.code == .cannotConnectToHost ? "Pier's engine isn't running" : "The connection to the model was lost"
            }
        }
    }
}
