import SwiftUI

/// The Markdown language models write: headings, lists, tables, code, quotes and plain paragraphs.
struct MarkdownText: View, Equatable {
    let text: String
    var isWriting = false

    nonisolated static func == (a: Self, b: Self) -> Bool { a.text == b.text && a.isWriting == b.isWriting }

    var body: some View {
        VStack(alignment: .leading, spacing: 11) {
            ForEach(Array(Markdown.blocks(text, isWriting: isWriting).enumerated()), id: \.offset) { _, block in
                switch block {
                case let .heading(level, text):
                    Text(Markdown.inline(text))
                        .font(.system(size: level == 1 ? 18 : level == 2 ? 16 : 14, weight: .semibold))
                        .padding(.top, level < 3 ? 4 : 2)
                case let .paragraph(text):
                    prose(text)
                case let .item(depth, marker, text):
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Text(verbatim: marker).font(.system(size: 13.5).monospacedDigit()).foregroundStyle(Chrome.secondaryText)
                            .frame(minWidth: 14, alignment: .trailing)
                        prose(text)
                    }
                    .padding(.leading, CGFloat(depth) * 20)
                    .padding(.vertical, -3)
                case let .code(language, code):
                    CodeBlock(language: language, code: code)
                case let .quote(text):
                    prose(text).foregroundStyle(Chrome.secondaryText)
                        .padding(.leading, 12)
                        .overlay(alignment: .leading) { Capsule().fill(Chrome.overlay(0.18)).frame(width: 3) }
                case let .table(rows):
                    TableBlock(rows: rows)
                case .rule:
                    Divider().padding(.vertical, 3)
                }
            }
        }
        .textSelection(.enabled)
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func prose(_ text: String) -> some View {
        Text(Markdown.inline(text)).font(.system(size: 13.5)).lineSpacing(3.5).fixedSize(horizontal: false, vertical: true)
    }
}

private struct CodeBlock: View {
    let language: String
    let code: String
    @State private var copied = false

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Text(verbatim: language.isEmpty ? "code" : language).font(.system(size: 11, weight: .medium))
                    .foregroundStyle(Chrome.secondaryText)
                Spacer()
                SmallButton(symbol: copied ? "checkmark" : "doc.on.doc", help: "Copy the code") {
                    Clipboard.copy(code)
                    copied = true
                    Task { try? await Task.sleep(for: .seconds(1.4)); copied = false }
                }
            }
            .padding(.leading, 12).padding(.trailing, 6).padding(.top, 5)
            Text(verbatim: code).font(.system(size: 12, design: .monospaced)).lineSpacing(2.5)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 12).padding(.top, 3).padding(.bottom, 11)
        }
        .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Chrome.overlay(0.06)))
    }
}

private struct TableBlock: View {
    let rows: [[String]]

    var body: some View {
        let columns = rows.map(\.count).max() ?? 0
        Grid(alignment: .topLeading, horizontalSpacing: 18, verticalSpacing: 7) {
            ForEach(Array(rows.enumerated()), id: \.offset) { r, row in
                GridRow {
                    ForEach(0..<columns, id: \.self) { c in
                        Text(Markdown.inline(c < row.count ? row[c] : ""))
                            .font(.system(size: 12.5, weight: r == 0 ? .semibold : .regular))
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                if r == 0 { Divider() }
            }
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Chrome.overlay(0.04)))
    }
}

struct SmallButton: View {
    let symbol: String
    let help: String
    let action: () -> Void
    @State private var isHovering = false

    var body: some View {
        Button(action: action) {
            Image(systemName: symbol).font(.system(size: 11, weight: .medium))
                .foregroundStyle(isHovering ? Chrome.primaryText : Chrome.secondaryText)
                .contentTransition(.symbolEffect(.replace))
                .frame(width: 24, height: 22)
                .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .onHover { h in withAnimation(Chrome.hover) { isHovering = h } }
        .help(help)
        .accessibilityLabel(Text(help))
    }
}

enum Markdown {
    enum Block: Equatable {
        case heading(Int, String), paragraph(String), item(depth: Int, marker: String, String)
        case code(String, String), quote(String), table([[String]]), rule
    }

    /// `isWriting`: more is coming, so a last line that can't be judged yet is held back.
    static func blocks(_ text: String, isWriting: Bool = false) -> [Block] {
        var out: [Block] = [], paragraph: [String] = []
        func flush() {
            if !paragraph.isEmpty { out.append(.paragraph(paragraph.joined(separator: "\n"))) }
            paragraph = []
        }
        let lines = (isWriting ? withoutHalfFormula(text) : text).components(separatedBy: "\n")
        var i = 0
        while i < lines.count {
            let line = lines[i], bare = line.trimmingCharacters(in: .whitespaces)
            i += 1
            if isWriting, i == lines.count, bare.hasPrefix("|") || bare.wholeMatch(of: /[-*+]{1,3}|#{1,6}|\d{1,3}[.)]?|`{1,2}/) != nil {
                if case .table(var rows)? = out.last, paragraph.isEmpty, bare.hasPrefix("|") {
                    rows.append(cells(bare))
                    out[out.count - 1] = .table(rows)
                }
                break
            }
            if bare.hasPrefix("```") || bare.hasPrefix("~~~") {
                flush()
                let fence = String(bare.prefix(while: { $0 == bare.first })), indent = line.prefix(while: { $0 == " " }).count
                var code: [String] = []
                while i < lines.count {
                    let next = lines[i].trimmingCharacters(in: .whitespaces)
                    if next.hasPrefix(fence), next.allSatisfy({ $0 == fence.first }) { break }
                    code.append(String(lines[i].dropFirst(min(indent, lines[i].prefix(while: { $0 == " " }).count))))
                    i += 1
                }
                i += 1  // the closing fence, or the end while it is still being written
                let language = bare.dropFirst(fence.count).trimmingCharacters(in: .whitespaces)
                out.append(.code(language.split(separator: " ").first.map(String.init) ?? "", code.joined(separator: "\n")))
            } else if bare.isEmpty {
                flush()
            } else if let h = bare.firstMatch(of: /^(#{1,6})\s+(.+?)\s*#*$/) {
                flush()
                out.append(.heading(h.1.count, String(h.2)))
            } else if bare.count >= 3, let mark = bare.first, "-*_".contains(mark), bare.allSatisfy({ $0 == mark || $0 == " " }) {
                flush()
                out.append(.rule)
            } else if bare.hasPrefix("|"), i < lines.count, lines[i].contains("-"),
                      lines[i].allSatisfy({ "|-: \t".contains($0) }) {
                flush()
                var rows = [cells(bare)]
                i += 1
                while i < lines.count, lines[i].trimmingCharacters(in: .whitespaces).hasPrefix("|") {
                    rows.append(cells(lines[i].trimmingCharacters(in: .whitespaces)))
                    i += 1
                }
                out.append(.table(rows))
            } else if let m = line.firstMatch(of: /^(\s*)([-*+•]|\d{1,3}[.)])\s+(.*)$/) {
                flush()
                let depth = min(m.1.reduce(0) { $0 + ($1 == "\t" ? 4 : 1) } / 2, 5)
                let marker = m.2.first!.isNumber ? String(m.2) : "•"
                out.append(.item(depth: depth, marker: marker, String(m.3)))
            } else if bare.hasPrefix(">") {
                flush()
                let said = bare.drop(while: { $0 == ">" || $0 == " " })
                if case let .quote(before)? = out.last { out[out.count - 1] = .quote(before + "\n" + said) } else { out.append(.quote(String(said))) }
            } else if case let .item(depth, marker, said)? = out.last, paragraph.isEmpty, line.hasPrefix("  "),
                      i >= 2, !lines[i - 2].trimmingCharacters(in: .whitespaces).isEmpty {
                out[out.count - 1] = .item(depth: depth, marker: marker, said + "\n" + bare)  // an item's second line
            } else {
                paragraph.append(bare)
            }
        }
        flush()
        return out
    }

    private static func cells(_ line: String) -> [String] {
        var row = line.replacing("\\|", with: "\u{1}")
        if row.hasPrefix("|") { row.removeFirst() }
        if row.hasSuffix("|") { row.removeLast() }
        return row.split(separator: "|", omittingEmptySubsequences: false)
            .map { $0.trimmingCharacters(in: .whitespaces).replacing("\u{1}", with: "|") }
    }

    static func inline(_ text: String) -> AttributedString {
        let clean = outsideCode(text, math).replacing(/<br\s*\/?>/, with: "\n")
        guard var out = try? AttributedString(markdown: clean, options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace)) else {
            return AttributedString(clean)
        }
        for run in out.runs where run.inlinePresentationIntent?.contains(.code) == true {
            out[run.range].backgroundColor = NSColor.labelColor.withAlphaComponent(0.09)
        }
        return out
    }

    /// `change` applied to everything but `code`, where a dollar sign is a dollar sign.
    private static func outsideCode(_ text: String, _ change: (String) -> String) -> String {
        guard text.contains("`") else { return change(text) }
        var out = "", from = text.startIndex
        for code in text.matches(of: /`[^`\n]+`/) {
            out += change(String(text[from..<code.range.lowerBound])) + code.output
            from = code.range.upperBound
        }
        return out + change(String(text[from...]))
    }

    // MARK: Maths

    /// The text without a formula at its end that is still being written.
    private static func withoutHalfFormula(_ text: String) -> String {
        guard text.matches(of: /```/).count.isMultiple(of: 2) else { return text }
        var cut: String.Index?
        for (open, close) in [("\\[", "\\]"), ("\\(", "\\)")] {
            if let at = text.range(of: open, options: .backwards), !text[at.upperBound...].contains(close) { cut = min(cut ?? at.lowerBound, at.lowerBound) }
        }
        let dollars = text.ranges(of: "$$")
        if !dollars.count.isMultiple(of: 2), let at = dollars.last { cut = min(cut ?? at.lowerBound, at.lowerBound) }
        guard let cut, text[cut...].count < 400, !text[cut...].contains("\n\n") else { return text }  // it isn't one after all
        return String(text[..<cut])
    }

    /// Formulas between \( \), \[ \], $$ $$ or $ $ in readable plain text. Other dollar signs stay.
    static func math(_ text: String) -> String {
        guard text.contains("\\") || text.contains("$") else { return text }
        var out = text
        for pattern in [/\\\[([\s\S]+?)\\\]/, /\\\(([\s\S]+?)\\\)/, /\$\$([\s\S]+?)\$\$/] {
            out = out.replacing(pattern) { formula(String($0.1)) }
        }
        return out.replacing(/\$([^\s$](?:[^$\n]*[^\s$])?)\$(?!\d)/) { m in
            m.1.contains(where: { "\\^_=".contains($0) }) ? formula(String(m.1)) : String(m.0)
        }
    }

    private static let signs = [
        "times": "×", "cdot": "·", "div": "÷", "pm": "±", "approx": "≈", "neq": "≠", "ne": "≠", "leq": "≤", "le": "≤", "geq": "≥",
        "ge": "≥", "to": "→", "rightarrow": "→", "Rightarrow": "⇒", "implies": "⇒", "infty": "∞", "sum": "∑", "int": "∫", "pi": "π",
        "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "Delta": "Δ", "theta": "θ", "lambda": "λ", "mu": "μ", "sigma": "σ",
        "omega": "ω", "phi": "φ", "epsilon": "ε", "degree": "°", "circ": "°", "ldots": "…", "dots": "…", "cdots": "…", "in": "∈",
        "quad": "\u{2003}", "qquad": "\u{2003}\u{2003}", "therefore": "∴", "partial": "∂", "nabla": "∇", "left": "", "right": "", "displaystyle": "",
    ]
    private static let raised: [Character: Character] = ["0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷",
                                                         "8": "⁸", "9": "⁹", "+": "⁺", "-": "⁻", "n": "ⁿ"]
    private static let lowered: [Character: Character] = ["0": "₀", "1": "₁", "2": "₂", "3": "₃", "4": "₄", "5": "₅", "6": "₆", "7": "₇",
                                                          "8": "₈", "9": "₉", "+": "₊", "-": "₋", "a": "ₐ", "e": "ₑ", "i": "ᵢ", "j": "ⱼ",
                                                          "k": "ₖ", "m": "ₘ", "n": "ₙ", "o": "ₒ", "p": "ₚ", "r": "ᵣ", "s": "ₛ", "t": "ₜ",
                                                          "u": "ᵤ", "x": "ₓ"]

    private static func formula(_ text: String) -> String {
        var f = text.trimmingCharacters(in: .whitespacesAndNewlines)
        f = f.replacing(/\\(?:text|mathrm|mathbf|textbf|operatorname|boxed)\s*\{([^{}]*)\}/) { String($0.1) }
        f = f.replacing(/\^\s*(?:\{\s*\\circ\s*\}|\\circ)/, with: "°")
        for _ in 0..<4 {  // from the inside out
            f = f.replacing(/\^(?:\{([^{}]*)\}|(\w))/) { m in
                let power = String(m.1 ?? m.2 ?? ""), small = power.compactMap { raised[$0] }
                return small.count == power.count ? String(small) : "^(\(power))"
            }
            f = f.replacing(/_(?:\{([^{}]*)\}|(\w))/) { m in
                let index = String(m.1 ?? m.2 ?? ""), small = index.compactMap { lowered[$0] }
                return small.count == index.count ? String(small) : "\u{1}\(index)"  // done with this one
            }
            f = f.replacing(/\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}/) { m in
                func part(_ s: Substring) -> String { s.contains(where: { " +-*/=".contains($0) }) ? "(\(s))" : String(s) }
                return "\(part(m.1))/\(part(m.2))"
            }
            f = f.replacing(/\\sqrt\s*\{([^{}]*)\}/) { "√(\($0.1))" }
        }
        f = f.replacing("\u{1}", with: "_")
        f = f.replacing(/\\([A-Za-z]+)/) { m in signs[String(m.1)] ?? String(m.1) }
        for (a, b) in [("\\,", " "), ("\\;", " "), ("\\!", ""), ("\\%", "%"), ("\\$", "$"), ("\\\\", "\n"), ("\\ ", " ")] { f = f.replacing(a, with: b) }
        f = f.replacing(/[ \t]*([=×·÷±≈≠≤≥→⇒])[ \t]*/) { " \($0.1) " }.replacing(/[ ]{2,}/, with: " ")
        return f.trimmingCharacters(in: .whitespaces).replacing("*", with: "\\*").replacing("_", with: "\\_")  // not Markdown in here
    }
}
