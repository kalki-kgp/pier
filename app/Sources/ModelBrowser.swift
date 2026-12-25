import SwiftUI

/// Search Hugging Face, download to any paired Mac, load, delete.
struct ModelBrowser: View {
    @ObservedObject var engine: Engine
    let screen: Screen

    @State private var query = ""
    @State private var results: [CatalogModel] = []
    @State private var searching = false
    @State private var searchError: String?
    @State private var searchTask: Task<Void, Never>?

    var body: some View {
        VStack(spacing: 14) {
            HStack(spacing: 10) {
                HStack(spacing: 8) {
                    Image(systemName: "magnifyingglass").font(.system(size: 12, weight: .semibold))
                        .foregroundStyle(Chrome.secondaryText)
                    TextField("Search Hugging Face, or paste a model's link", text: $query)
                        .textFieldStyle(.plain)
                        .font(.system(size: 13))
                        .onSubmit { runSearch(immediately: true) }
                    if searching { ProgressView().controlSize(.mini) }
                }
                .padding(.horizontal, 14)
                .frame(height: Chrome.capsuleHeight)
                .chromeGlassCapsule()
                ChromeCircleButton(symbol: "xmark", help: "Back to the cluster") { screen.pane = .cluster }
            }
            .frame(maxWidth: 720)

            ScrollView {
                VStack(alignment: .leading, spacing: Chrome.sectionSpacing) {
                    let downloading = engine.status?.downloads ?? []
                    if !downloading.isEmpty {
                        ChromeSection(title: "Downloading") {
                            ChromeCard {
                                ForEach(Array(downloading.enumerated()), id: \.element.id) { i, d in
                                    if i > 0 { ChromeRowDivider(inset: 54) }
                                    DownloadRow(download: d, engine: engine)
                                }
                            }
                        }
                    }
                    if query.isEmpty {
                        mine
                        catalog
                    } else {  // what was asked for goes on top
                        catalog
                        mine
                    }
                }
                .frame(maxWidth: 720)
                .frame(maxWidth: .infinity)
                .padding(.bottom, 24)
            }
            .scrollIndicators(.never)
        }
        .padding(.horizontal, 24)
        .padding(.top, 4)
        .onAppear { runSearch(immediately: true) }
        .onChange(of: query) { runSearch(immediately: false) }
    }

    private var shelves: [(title: String, models: [LocalModel])] {
        let words = query.lowercased().replacing(/^(https?:\/\/)?(www\.)?huggingface\.co\//, with: "").split(separator: " ")
        return engine.shelves
            .map { ($0.title, $0.models.filter { m in words.allSatisfy { m.repo.lowercased().contains($0) } }) }
            .filter { !$0.1.isEmpty }
    }

    private var mine: some View {
        ForEach(shelves, id: \.title) { shelf in
            ChromeSection(title: shelf.title) {
                ChromeCard {
                    ForEach(Array(shelf.models.enumerated()), id: \.element.id) { i, m in
                        if i > 0 { ChromeRowDivider(inset: 54) }
                        LocalRow(model: m, engine: engine, close: { screen.pane = .cluster })
                    }
                }
            }
        }
    }

    private var catalog: some View {
        ChromeSection(title: query.isEmpty ? "Popular" : "Results") {
            ChromeCard {
                if let searchError {
                    ChromeRow(title: "Couldn't reach Hugging Face", detail: searchError) { EmptyView() }
                } else if results.isEmpty && !searching {
                    ChromeRow(title: "Nothing matches “\(query)”") { EmptyView() }
                }
                let localRepos = Set(engine.local.map(\.repo))
                let active = Set((engine.status?.downloads ?? []).map(\.repo))
                let rows = results.filter { !localRepos.contains($0.repo) && !active.contains($0.repo) }
                if rows.isEmpty, !results.isEmpty { ChromeRow(title: "You have everything that matches") { EmptyView() } }
                ForEach(Array(rows.enumerated()), id: \.element.id) { i, m in
                    if i > 0 { ChromeRowDivider(inset: 54) }
                    CatalogRow(model: m, engine: engine)
                }
            }
        }
    }

    private func runSearch(immediately: Bool) {
        searchTask?.cancel()
        searchTask = Task {
            if !immediately { try? await Task.sleep(for: .milliseconds(350)) }
            if Task.isCancelled { return }
            searching = true
            defer { searching = false }
            do {
                let found = try await engine.search(query)
                if !Task.isCancelled { results = found; searchError = nil }
            } catch {
                if !Task.isCancelled { searchError = error.localizedDescription }
            }
        }
    }
}

private func fitText(_ fit: String) -> (String, Color?) {
    switch fit {
    case "fits": ("Fits", nil)
    case "tight": ("Tight fit", Chrome.warning)
    case "too_big": ("Too big for this Mac", Chrome.danger)
    default: ("", nil)
    }
}

struct CatalogRow: View {
    let model: CatalogModel
    @ObservedObject var engine: Engine

    var body: some View {
        let (fit, tint) = verdict
        HStack(spacing: 12) {
            IconTile(symbol: "cube.fill", hue: 3, size: 28)
            VStack(alignment: .leading, spacing: 2) {
                Text(verbatim: Fmt.modelName(model.repo)).font(.system(size: 13)).lineLimit(1)
                HStack(spacing: 6) {
                    Text(verbatim: Fmt.maker(model.repo)).lineLimit(1)
                    Text(verbatim: "·")
                    Text(verbatim: Fmt.size(model.sizeBytes))
                    Text(verbatim: "·")
                    Text(verbatim: "\(Fmt.count(model.downloads)) downloads")
                    if !fit.isEmpty {
                        Text(verbatim: "·")
                        Text(verbatim: fit).foregroundStyle(tint ?? Chrome.secondaryText)
                    }
                }
                .font(.system(size: 11).monospacedDigit())
                .foregroundStyle(Chrome.secondaryText)
            }
            Spacer(minLength: 12)
            ChromeTextButton(symbol: "arrow.down", title: "Download", help: "Download \(Fmt.modelName(model.repo))",
                             isEnabled: model.fit != "too_big" && !model.gated) {
                if engine.macs.count > 1 { choosing = true } else { engine.download(model.repo) }
            }
            .popover(isPresented: $choosing, arrowEdge: .bottom) {
                PopoverMenu {
                    PopoverSectionHeader("Download to")
                    ForEach(engine.macs.sorted { $0.id == model.best && $1.id != model.best }) { mac in
                        let room = mac.free.map { $0 - 2 << 30 > model.sizeBytes ?? 0 } ?? true
                        PopoverItem(mac.isThisMac ? "This Mac" : mac.name,
                                    detail: mac.free.map { "\(Fmt.size($0)) free" }, isEnabled: room) {
                            engine.download(model.repo, on: mac.isThisMac ? nil : mac.id)
                        }
                    }
                }
            }
        }
        .padding(.leading, 12)
        .padding(.trailing, Chrome.rowControlTrailingPadding)
        .padding(.vertical, 9)
    }

    @State private var choosing = false

    private var verdict: (String, Color?) {
        if model.gated { return ("Needs a Hugging Face account", Chrome.warning) }
        switch model.fit {
        case "fits": return (model.on.map { "Fits \($0)" } ?? "Fits", nil)
        case "tight": return (model.on.map { "Tight fit on \($0)" } ?? "Tight fit", Chrome.warning)
        case "together": return ("Needs your Macs together", Chrome.accent)
        case "too_big": return (engine.macs.count > 1 ? "Too big for your Macs" : "Too big for this Mac", Chrome.danger)
        default: return ("", nil)
        }
    }
}

struct DownloadRow: View {
    let download: Download
    @ObservedObject var engine: Engine

    var body: some View {
        HStack(spacing: 12) {
            ZStack {
                Circle().stroke(Chrome.overlay(0.12), lineWidth: 3)
                Circle().trim(from: 0, to: download.fraction)
                    .stroke(Chrome.accent, style: StrokeStyle(lineWidth: 3, lineCap: .round))
                    .rotationEffect(.degrees(-90))
                    .animation(.smooth(duration: 0.4), value: download.fraction)
            }
            .frame(width: 24, height: 24)
            .padding(.horizontal, 2)
            VStack(alignment: .leading, spacing: 2) {
                Text(verbatim: Fmt.modelName(download.repo)).font(.system(size: 13)).lineLimit(1)
                Text(verbatim: detail)
                    .font(.system(size: 11).monospacedDigit())
                    .foregroundStyle(download.state == "failed" ? Chrome.danger : Chrome.secondaryText)
                    .lineLimit(2)
            }
            Spacer(minLength: 12)
            ChromeTextButton(symbol: "xmark", title: download.state == "failed" ? "Dismiss" : "Cancel",
                             help: "Stop this download") {
                engine.cancel(download.repo, on: download.onId)
            }
        }
        .padding(.leading, 12)
        .padding(.trailing, Chrome.rowControlTrailingPadding)
        .padding(.vertical, 9)
    }

    private var detail: String {
        let mac = download.on.map { "To \($0) · " } ?? ""
        switch download.state {
        case "failed": return mac + (download.error ?? "Download failed")
        case "starting": return mac + (download.error ?? "Starting…")
        case "done": return mac + "Done"
        default:
            let left = (download.error ?? download.secondsLeft.map { "\(Fmt.wait($0)) left" }).map { " · \($0)" } ?? ""
            return mac + "\(Fmt.size(download.done)) of \(Fmt.size(download.total))\(left)"
        }
    }
}

struct LocalRow: View {
    let model: LocalModel
    @ObservedObject var engine: Engine
    let close: () -> Void
    @State private var confirmDelete = false

    var body: some View {
        let needsCluster = model.fit == "too_big" && engine.fitsCluster(model.memoryBytes, splittable: model.splittable)
        let (fit, tint) = needsCluster ? ("Needs your Macs together", Chrome.accent) : fitText(model.fit)
        let isLoaded = engine.status?.runtime.repo == model.repo
        let kept = model.keptBytes ?? 0
        HStack(spacing: 12) {
            IconTile(symbol: "cube.fill", hue: isLoaded ? 4 : 5, size: 28)
            VStack(alignment: .leading, spacing: 2) {
                Text(verbatim: Fmt.modelName(model.repo)).font(.system(size: 13)).lineLimit(1)
                HStack(spacing: 6) {
                    Text(verbatim: Fmt.size(model.sizeBytes))
                    if isLoaded {
                        Text(verbatim: "·")
                        Text(verbatim: "Serving")
                    } else if model.fit != "fits" && !fit.isEmpty {
                        Text(verbatim: "·")
                        Text(verbatim: fit).foregroundStyle(tint ?? Chrome.secondaryText)
                    }
                    if kept > 0 {
                        Text(verbatim: "·")
                        Text(verbatim: "\(Fmt.size(kept)) of it on this Mac")
                    }
                }
                .font(.system(size: 11).monospacedDigit())
                .foregroundStyle(Chrome.secondaryText)
            }
            Spacer(minLength: 12)
            if !isLoaded {
                ChromeTextButton(symbol: "play.fill", title: needsCluster ? "Split" : "Serve",
                                 help: needsCluster ? "Serve it split across your Macs" : "Load and serve this model",
                                 isEnabled: model.fit != "too_big" || needsCluster) {
                    engine.selectedRepo = model.repo
                    engine.start()
                    close()
                }
                ChromeCircleButton(symbol: "trash", help: "Delete") { confirmDelete = true }
                    .popover(isPresented: $confirmDelete, arrowEdge: .bottom) {
                        PopoverMenu {
                            PopoverSectionHeader("Delete \(Fmt.modelName(model.repo))")
                            PopoverItem("From \(model.on ?? "this Mac")", detail: "Frees \(Fmt.size(model.diskBytes))") {
                                engine.delete(model.repo, on: model.onId)
                            }
                            if kept > 0 {
                                PopoverItem("Only this Mac's part", detail: "Frees \(Fmt.size(kept))") { engine.delete(model.repo) }
                            }
                        }
                    }
            }
        }
        .padding(.leading, 12)
        .padding(.trailing, Chrome.rowControlTrailingPadding)
        .padding(.vertical, 9)
    }
}
