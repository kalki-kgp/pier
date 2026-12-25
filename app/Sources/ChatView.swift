import SwiftUI

/// A conversation with the running model.
struct ChatView: View {
    @ObservedObject var engine: Engine
    @ObservedObject var chat: Chat
    @ObservedObject var screen: Screen
    @FocusState private var typing: Bool
    @State private var follows = true

    private var state: String { engine.status?.runtime.state ?? "idle" }
    private var model: LocalModel? { engine.local.first { $0.repo == engine.selectedRepo } }
    private var thinks: Bool { model?.thinks == true }

    var body: some View {
        VStack(spacing: 0) {
            header.frame(maxWidth: 760).padding(.bottom, 6)
            if chat.current.messages.isEmpty {
                Spacer()
                Text(verbatim: engine.selectedRepo.map(Fmt.modelName) ?? "No model yet").font(.system(size: 17, weight: .semibold))
                Text("What you write here stays on your Macs.").font(.system(size: 12.5)).foregroundStyle(Chrome.secondaryText)
                    .padding(.top, 5)
                Spacer()
            } else {
                messages
            }
            composer.frame(maxWidth: 760).padding(.top, 8).padding(.bottom, 16)
        }
        .padding(.horizontal, 24)
        .padding(.top, 4)
        .onAppear { typing = true }
        .onChange(of: chat.current.id) { typing = true; follows = true }
    }

    private var header: some View {
        HStack(spacing: 10) {
            if !chat.saved.isEmpty { ChatHistory(chat: chat) }
            Spacer()
            ChromeCircleButton(symbol: "square.and.pencil", help: "New chat") { chat.new() }
            ChromeCircleButton(symbol: "xmark", help: "Back to the cluster") { screen.pane = .cluster }
        }
    }

    private var messages: some View {
        ScrollViewReader { scroll in
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    ForEach(chat.current.messages) { message in
                        let isLast = message.id == chat.current.messages.last?.id
                        if message.role == .user {
                            Question(text: message.text)
                        } else {
                            Answer(message: message, isWriting: isLast && chat.answering,
                                   retry: isLast && !chat.answering && state == "ready" ? { chat.retry(thinks: thinks) } : nil)
                        }
                    }
                    Color.clear.frame(height: 1).id("end")
                }
                .frame(maxWidth: 760)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 10)
            }
            .scrollIndicators(.never)
            .defaultScrollAnchor(.bottom, for: .initialOffset)
            .onScrollPhaseChange { _, phase, context in
                // Follows the answer until the person scrolls up, and again once they are back at the end.
                if phase == .interacting { follows = false }
                if phase == .idle {
                    let g = context.geometry
                    follows = follows || g.contentOffset.y + g.containerSize.height >= g.contentSize.height - 60
                }
            }
            .onChange(of: chat.current.messages.last) { if follows { scroll.scrollTo("end", anchor: .bottom) } }
            .onChange(of: chat.current.messages.count) { follows = true; scroll.scrollTo("end", anchor: .bottom) }
            .onChange(of: chat.current.id) { scroll.scrollTo("end", anchor: .bottom) }
        }
    }

    // MARK: Writing

    private var composer: some View {
        VStack(spacing: 10) {
            if state != "ready" { standby }
            HStack(alignment: .bottom, spacing: 8) {
                TextField("Message", text: $chat.draft, axis: .vertical)
                    .textFieldStyle(.plain)
                    .font(.system(size: 13.5))
                    .lineLimit(1...10)
                    .focused($typing)
                    .onKeyPress(keys: [.return]) { press in
                        if press.modifiers.contains(.shift) || press.modifiers.contains(.option) {
                            NSApp.sendAction(#selector(NSResponder.insertNewlineIgnoringFieldEditor(_:)), to: nil, from: nil)
                        } else {
                            send()
                        }
                        return .handled
                    }
                    .onExitCommand { chat.stop() }
                    .padding(.vertical, 8)
                if thinks {
                    ThinkSwitch(isOn: $chat.think)
                }
                SendButton(isStop: chat.answering, isEnabled: chat.answering || canSend) {
                    chat.answering ? chat.stop() : send()
                }
            }
            .padding(.leading, 16).padding(.trailing, 6).padding(.vertical, 6)
            .glassEffect(.regular.interactive(), in: RoundedRectangle(cornerRadius: 22, style: .continuous))
        }
    }

    private var canSend: Bool {
        state == "ready" && !chat.draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    private func send() {
        if canSend, !chat.answering { chat.send(thinks: thinks) }
    }

    /// Shown while there is nothing to talk to.
    private var standby: some View {
        HStack(spacing: 10) {
            if state == "loading" {
                ProgressView().controlSize(.small)
                Text(verbatim: "Loading \(engine.selectedRepo.map(Fmt.modelName) ?? "the model")…")
            } else if let model {
                Text(verbatim: state == "error" ? engine.status?.runtime.error ?? "The model stopped" : "\(Fmt.modelName(model.repo)) isn't running")
                    .lineLimit(2)
                ChromeTextButton(symbol: "play.fill", title: "Start", help: "Load \(Fmt.modelName(model.repo))") { engine.start() }
            } else {
                Text("You need a model first")
                ChromeTextButton(symbol: "arrow.down", title: "Get models", help: "Search Hugging Face") { screen.pane = .models }
            }
        }
        .font(.system(size: 12.5))
        .foregroundStyle(Chrome.secondaryText)
    }
}

private struct Question: View {
    let text: String

    var body: some View {
        Text(verbatim: text).font(.system(size: 13.5)).lineSpacing(3)
            .textSelection(.enabled)
            .padding(.horizontal, 14).padding(.vertical, 9)
            .background(RoundedRectangle(cornerRadius: 17, style: .continuous).fill(Chrome.overlay(0.09)))
            .padding(.leading, 90)
            .frame(maxWidth: .infinity, alignment: .trailing)
    }
}

private struct Answer: View {
    let message: ChatMessage
    let isWriting: Bool
    let retry: (() -> Void)?
    @State private var showsThinking = false
    @State private var copied = false

    var body: some View {
        VStack(alignment: .leading, spacing: 9) {
            if !message.thinking.isEmpty { thinking }
            if !message.text.isEmpty { MarkdownText(text: message.text, isWriting: isWriting).equatable() }
            if isWriting && message.text.isEmpty && message.thinking.isEmpty {
                ProgressView().controlSize(.small).padding(.vertical, 3)
            }
            if !isWriting {
                HStack(spacing: 4) {
                    if !message.text.isEmpty {
                        SmallButton(symbol: copied ? "checkmark" : "doc.on.doc", help: "Copy the answer") {
                            Clipboard.copy(message.text)
                            copied = true
                            Task { try? await Task.sleep(for: .seconds(1.4)); copied = false }
                        }
                    }
                    if let retry { SmallButton(symbol: "arrow.clockwise", help: "Answer again", action: retry) }
                    if let note = message.note {
                        Text(verbatim: note).foregroundStyle(note == "Stopped" ? Chrome.secondaryText : Chrome.warning).padding(.leading, 4)
                    } else if let speed = message.speed {
                        Text(verbatim: "\(Int(speed.rounded())) tokens a second").foregroundStyle(Chrome.secondaryText).padding(.leading, 4)
                    }
                }
                .font(.system(size: 11.5).monospacedDigit())
                .padding(.leading, -6)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var thinking: some View {
        VStack(alignment: .leading, spacing: 7) {
            Button { withAnimation(Chrome.panelSlide) { showsThinking.toggle() } } label: {
                HStack(spacing: 6) {
                    Text(verbatim: isWriting && message.text.isEmpty ? "Thinking…"
                         : message.thoughtFor.map { "Thought for \(Fmt.wait(Int($0.rounded())))" } ?? "Its thinking")
                    Image(systemName: "chevron.right").font(Chrome.chevronFont).rotationEffect(.degrees(showsThinking ? 90 : 0))
                }
                .font(.system(size: 12.5, weight: .medium)).foregroundStyle(Chrome.secondaryText)
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            if showsThinking {
                Text(verbatim: message.thinking).font(.system(size: 12.5)).lineSpacing(3).foregroundStyle(Chrome.secondaryText)
                    .textSelection(.enabled)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.leading, 12)
                    .overlay(alignment: .leading) { Capsule().fill(Chrome.overlay(0.14)).frame(width: 2) }
            }
        }
    }
}

private struct ThinkSwitch: View {
    @Binding var isOn: Bool

    var body: some View {
        Button { isOn.toggle() } label: {
            HStack(spacing: 5) {
                Image(systemName: "brain").font(Chrome.inlineIconFont)
                Text("Think").font(.system(size: 12, weight: .medium))
            }
            .foregroundStyle(isOn ? Chrome.accent : Chrome.secondaryText)
            .padding(.horizontal, 11)
            .frame(height: Chrome.capsuleHeight)
            .background(Capsule().fill(isOn ? Chrome.accent.opacity(0.16) : Chrome.overlay(0.06)))
            .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .help(isOn ? "It thinks before it answers: slower, better at hard questions" : "It answers right away")
        .accessibilityLabel(Text("Think before answering"))
        .accessibilityValue(Text(isOn ? "On" : "Off"))
    }
}

private struct SendButton: View {
    let isStop: Bool
    let isEnabled: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: isStop ? "stop.fill" : "arrow.up")
                .font(.system(size: isStop ? 11 : 13, weight: .bold))
                .foregroundStyle(isEnabled ? .white : Chrome.secondaryText)
                .frame(width: Chrome.capsuleHeight, height: Chrome.capsuleHeight)
                .background(Circle().fill(isEnabled ? Chrome.accent : Chrome.overlay(0.08)))
                .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .disabled(!isEnabled)
        .help(isStop ? "Stop" : "Send")
        .accessibilityLabel(Text(isStop ? "Stop" : "Send"))
    }
}

private struct ChatHistory: View {
    @ObservedObject var chat: Chat
    @State private var isPresented = false
    @State private var isHovering = false

    var body: some View {
        Button { isPresented.toggle() } label: {
            HStack(spacing: 6) {
                Text(verbatim: chat.current.messages.isEmpty ? "Chats" : chat.current.title)
                    .font(.system(size: 12.5, weight: .medium)).lineLimit(1).frame(maxWidth: 260)
                Image(systemName: "chevron.down").font(Chrome.chevronFont).foregroundStyle(Chrome.secondaryText)
            }
            .foregroundStyle(Chrome.primaryText.opacity(isHovering || isPresented ? 1 : 0.92))
            .padding(.horizontal, Chrome.capsuleHorizontalPadding)
            .frame(height: Chrome.capsuleHeight)
            .contentShape(Capsule(style: .continuous))
        }
        .buttonStyle(.plain)
        .fixedSize()
        .chromeGlassCapsule()
        .onHover { h in withAnimation(Chrome.hover) { isHovering = h } }
        .help("Your chats")
        .popover(isPresented: $isPresented, arrowEdge: .bottom) {
            ScrollView {
                VStack(spacing: 0) {
                    ForEach(chat.saved) { c in
                        HistoryRow(title: c.title, isCurrent: c.id == chat.current.id, open: { chat.open(c); isPresented = false },
                                   delete: { chat.delete(c); if chat.saved.isEmpty { isPresented = false } })
                    }
                }
                .padding(6)
            }
            .frame(width: 320, height: min(CGFloat(chat.saved.count) * 28 + 12, 380))
        }
    }
}

private struct HistoryRow: View {
    let title: String
    let isCurrent: Bool
    let open: () -> Void
    let delete: () -> Void
    @State private var isHovering = false

    var body: some View {
        HStack(spacing: 4) {
            Button(action: open) {
                Text(verbatim: title).font(.system(size: 13, weight: isCurrent ? .semibold : .regular)).lineLimit(1)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .contentShape(.rect)
            }
            .buttonStyle(.plain)
            SmallButton(symbol: "trash", help: "Delete this chat", action: delete).opacity(isHovering ? 1 : 0)
        }
        .padding(.leading, 8)
        .frame(height: 28)
        .background(RoundedRectangle(cornerRadius: 6, style: .continuous).fill(isHovering ? Chrome.overlay(0.1) : .clear))
        .onHover { h in withAnimation(Chrome.hover) { isHovering = h } }
    }
}
