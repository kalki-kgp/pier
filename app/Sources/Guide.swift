import SwiftUI

/// The first steps with Pier, on top of the details panel until they're done or hidden. Each one
/// ticks itself off from what the engine reports.
struct Guide: View {
    @ObservedObject var engine: Engine
    @ObservedObject var chat: Chat
    let screen: Screen
    @AppStorage("guideHidden") private var isHidden = false

    var body: some View {
        if !isHidden, let status = engine.status, !(hasModel && hasChatted && status.hasPeers) {
            ChromeSection(title: "Getting started") {
                ChromeCard {
                    step(1, "Get a model", done: hasModel, detail: modelDetail(status)) {
                        if status.downloads.isEmpty { action("Browse") { screen.pane = .models } }
                    }
                    ChromeRowDivider()
                    step(2, "Say hello", done: hasChatted, detail: "Start the model and chat with it. Nothing you write leaves your Macs.") {
                        if hasModel { action("Chat") { screen.pane = .chat } }
                    }
                    ChromeRowDivider()
                    step(3, "Add another Mac", done: status.hasPeers, detail: macDetail(status)) {
                        if status.peers.isEmpty, blocked(status) {
                            action("Open Settings") { NSWorkspace.shared.open(Self.localNetworkSettings) }
                        } else if let peer = status.peers.first(where: { !$0.paired && $0.link != "same" && $0.reachable != false }) {
                            action("Pair") { engine.pair(peer) }
                        }
                    }
                }
                Button("Hide this") { isHidden = true }
                    .buttonStyle(.plain).font(.system(size: 11.5)).foregroundStyle(Chrome.secondaryText).padding(.horizontal, 4)
            }
        }
    }

    private var hasModel: Bool {
        engine.local.contains { $0.fit != "too_big" || engine.fitsCluster($0.memoryBytes, splittable: $0.splittable) }
    }
    private var hasChatted: Bool { !chat.saved.isEmpty || !chat.current.messages.isEmpty }

    private func modelDetail(_ s: Status) -> String {
        if let d = s.downloads.first(where: { $0.state != "failed" }) {
            return "Downloading \(Fmt.modelName(d.repo))" + (d.secondsLeft.map { ", \(Fmt.wait($0)) left" } ?? "…")
        }
        return "The ones that run well here say “Fits”."
    }

    private func macDetail(_ s: Status) -> String {
        if let peer = s.peers.first(where: { !$0.paired && $0.link != "same" }) {
            return peer.reachable == false ? "\(peer.info.name) isn't answering." : "\(peer.info.name) is here. Pair them to run bigger models together."
        }
        if blocked(s) { return "macOS is keeping Pier off your network. Allow it under Local Network." }
        return "Optional, for models too big for one. Open Pier there too and join them with a USB-C cable, or use the same Wi-Fi."
    }

    private func blocked(_ s: Status) -> Bool { s.unreachable.contains { $0.error.contains("Local Network") } }

    static let localNetworkSettings = URL(string: "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Privacy_LocalNetwork")!

    private func step(_ n: Int, _ title: String, done: Bool, detail: String, @ViewBuilder button: () -> some View) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: done ? "checkmark.circle.fill" : "\(n).circle")
                .font(.system(size: 16)).foregroundStyle(done ? Chrome.success : Chrome.secondaryText)
                .contentTransition(.symbolEffect(.replace))
            VStack(alignment: .leading, spacing: 3) {
                Text(verbatim: title).font(.system(size: 12.5, weight: .medium))
                    .foregroundStyle(done ? Chrome.secondaryText : Chrome.primaryText)
                if !done {
                    Text(verbatim: detail).font(.system(size: 11.5)).foregroundStyle(Chrome.secondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                    button().padding(.top, 5)
                }
            }
            Spacer(minLength: 0)
        }
        .padding(.horizontal, 12).padding(.vertical, 10)
        .accessibilityElement(children: .contain)
        .accessibilityLabel(done ? "\(title), done" : title)
    }

    private func action(_ title: String, _ run: @escaping () -> Void) -> some View {
        Button(title, action: run).buttonStyle(.glass).controlSize(.small)
    }
}
