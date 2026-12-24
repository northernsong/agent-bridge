import AppKit
import SwiftUI
import AgentBridgeKit

enum BridgeTheme {
    static let sidebarMin: CGFloat = 208
    static let sidebarIdeal: CGFloat = 228
    static let sidebarMax: CGFloat = 268
    static let listMin: CGFloat = 312
    static let listIdeal: CGFloat = 368
    static let detailMin: CGFloat = 480
    static let windowMinWidth: CGFloat = 1080
    static let windowMinHeight: CGFloat = 600
    static let windowDefaultWidth: CGFloat = 1240
    static let windowDefaultHeight: CGFloat = 680

    static let cardRadius: CGFloat = 14
    static let rowRadius: CGFloat = 12
    static let chipRadius: CGFloat = 8
    static let hairline = Color.primary.opacity(0.08)
    static let canvas = Color(nsColor: .windowBackgroundColor)
    static let cardFill = Color(nsColor: .controlBackgroundColor)
    static let elevatedFill = Color(nsColor: .textBackgroundColor)
    static let subtleFill = Color.primary.opacity(0.045)
    static let hoverFill = Color.primary.opacity(0.06)
    static let selectedFill = Color.accentColor.opacity(0.13)
    static let selectedStroke = Color.accentColor.opacity(0.30)
    static let shadow = Color.black.opacity(0.06)

    static func statusColor(_ status: String) -> Color {
        switch status {
        case "running", "registered", "in_progress": return Color(red: 0.20, green: 0.48, blue: 0.96)
        case "waiting_input", "review": return Color(red: 0.93, green: 0.55, blue: 0.16)
        case "done", "active": return Color(red: 0.22, green: 0.68, blue: 0.42)
        case "failed", "lost", "blocked": return Color(red: 0.89, green: 0.30, blue: 0.32)
        case "stopped": return Color(red: 0.56, green: 0.38, blue: 0.86)
        case "on_hold", "paused": return Color(red: 0.86, green: 0.68, blue: 0.18)
        case "todo", "planned": return Color.secondary
        case "cancelled", "archived": return Color.secondary
        default: return Color.secondary
        }
    }

    static func priorityColor(_ priority: String) -> Color {
        switch priority {
        case "urgent": return Color(red: 0.89, green: 0.30, blue: 0.32)
        case "high": return Color(red: 0.93, green: 0.55, blue: 0.16)
        case "low": return Color.secondary
        default: return Color(red: 0.20, green: 0.48, blue: 0.96)
        }
    }
}

struct CardSurface<Content: View>: View {
    var padding: CGFloat = 14
    @ViewBuilder var content: Content

    var body: some View {
        content
            .padding(padding)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(BridgeTheme.cardFill, in: RoundedRectangle(cornerRadius: BridgeTheme.cardRadius, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: BridgeTheme.cardRadius, style: .continuous)
                    .strokeBorder(BridgeTheme.hairline, lineWidth: 1)
            )
            .shadow(color: BridgeTheme.shadow, radius: 10, y: 2)
    }
}

struct SectionHeader: View {
    let title: String
    var accessory: AnyView? = nil

    var body: some View {
        HStack(alignment: .center, spacing: 8) {
            Text(title)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(.primary)
            Spacer(minLength: 8)
            if let accessory {
                accessory
            }
        }
    }
}

struct IDBadge: View {
    let text: String

    var body: some View {
        Text(text)
            .font(.caption2.monospaced().weight(.semibold))
            .foregroundStyle(.secondary)
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(BridgeTheme.subtleFill, in: RoundedRectangle(cornerRadius: 5, style: .continuous))
    }
}

struct CountCapsule: View {
    let count: Int
    var emphasized: Bool = false
    var onAccent: Bool = false

    var body: some View {
        Text("\(count)")
            .font(.caption2.weight(.semibold).monospacedDigit())
            .foregroundStyle(foreground)
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(background, in: Capsule())
    }

    private var foreground: Color {
        if onAccent { return .white }
        return emphasized ? Color.accentColor : Color.secondary
    }

    private var background: Color {
        if onAccent { return Color.white.opacity(0.22) }
        return emphasized ? Color.accentColor.opacity(0.14) : Color.primary.opacity(0.08)
    }
}

struct WindowVisibleFrameFitter: NSViewRepresentable {
    func makeNSView(context: Context) -> FitWindowView {
        FitWindowView(frame: .zero)
    }

    func updateNSView(_ nsView: FitWindowView, context: Context) {
        nsView.scheduleFit()
    }
}

final class FitWindowView: NSView {
    private var observers: [NSObjectProtocol] = []
    private var fitting = false

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        attachObservers()
        scheduleFit()
    }

    deinit {
        observers.forEach { NotificationCenter.default.removeObserver($0) }
    }

    func scheduleFit() {
        for delay in [0.0, 0.05, 0.2, 0.6, 1.0, 1.6] {
            DispatchQueue.main.asyncAfter(deadline: .now() + delay) { [weak self] in
                self?.fitNow()
            }
        }
    }

    private func attachObservers() {
        observers.forEach { NotificationCenter.default.removeObserver($0) }
        observers.removeAll()
        guard let window else { return }
        let center = NotificationCenter.default
        for name in [NSWindow.didMoveNotification, NSWindow.didResizeNotification, NSWindow.didBecomeKeyNotification] {
            observers.append(center.addObserver(forName: name, object: window, queue: .main) { [weak self] _ in
                self?.fitNow()
            })
        }
    }

    private func fitNow() {
        guard !fitting else { return }
        fitting = true
        Self.fit(window)
        fitting = false
    }

    static func fit(_ window: NSWindow?) {
        guard let window, window.isVisible, let screen = window.screen ?? NSScreen.main else { return }
        let visible = screen.visibleFrame.insetBy(dx: 10, dy: 10)
        var frame = window.frame
        var changed = false
        if frame.width > visible.width {
            frame.size.width = visible.width
            changed = true
        }
        if frame.height > visible.height {
            frame.size.height = visible.height
            changed = true
        }
        if frame.maxX > visible.maxX {
            frame.origin.x = visible.maxX - frame.width
            changed = true
        }
        if frame.minX < visible.minX {
            frame.origin.x = visible.minX
            changed = true
        }
        if frame.maxY > visible.maxY {
            frame.origin.y = visible.maxY - frame.height
            changed = true
        }
        if frame.minY < visible.minY {
            frame.origin.y = visible.minY
            changed = true
        }
        if changed {
            window.setFrame(frame, display: true, animate: false)
        }
    }
}

struct StatusPill: View {
    let status: String

    var body: some View {
        HStack(spacing: 5) {
            Circle()
                .fill(color)
                .frame(width: 6, height: 6)
            Text(label)
                .font(.caption.weight(.semibold))
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 4)
        .background(color.opacity(0.14), in: Capsule())
        .foregroundStyle(color)
        .overlay(Capsule().strokeBorder(color.opacity(0.16), lineWidth: 0.5))
    }

    private var label: String {
        TaskStatus(rawValue: status)?.label
            ?? WorkTaskStatus(rawValue: status)?.label
            ?? ProjectStatus(rawValue: status)?.label
            ?? status
    }

    private var color: Color { BridgeTheme.statusColor(status) }
}

struct PriorityPill: View {
    let priority: String

    var body: some View {
        HStack(spacing: 5) {
            Circle()
                .fill(color)
                .frame(width: 6, height: 6)
            Text(WorkTaskPriority(rawValue: priority)?.label ?? priority)
                .font(.caption.weight(.semibold))
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 4)
        .background(color.opacity(0.14), in: Capsule())
        .foregroundStyle(color)
    }

    private var color: Color { BridgeTheme.priorityColor(priority) }
}

struct CLIBadge: View {
    let cli: String?
    let modelName: String?

    var body: some View {
        HStack(spacing: 4) {
            Text((cli ?? "cli").uppercased())
                .font(.caption2.weight(.bold))
                .foregroundStyle(.primary)
            if let modelName, !modelName.isEmpty {
                Text(modelName)
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
        }
        .padding(.horizontal, 7)
        .padding(.vertical, 3)
        .background(Color.primary.opacity(0.06), in: Capsule())
    }
}

struct CatHeadMark: View {
    var size: CGFloat = 18

    var body: some View {
        Canvas { context, canvasSize in
            let scale = min(canvasSize.width, canvasSize.height) / 64
            context.scaleBy(x: scale, y: scale)
            let background = Path(roundedRect: CGRect(x: 2, y: 2, width: 60, height: 60), cornerRadius: 14)
            context.fill(background, with: .linearGradient(
                Gradient(colors: [Color(red: 0.18, green: 0.15, blue: 0.38), Color(red: 0.09, green: 0.08, blue: 0.20)]),
                startPoint: CGPoint(x: 0, y: 0),
                endPoint: CGPoint(x: 64, y: 64)
            ))
            var head = Path()
            head.move(to: CGPoint(x: 16, y: 18))
            head.addLine(to: CGPoint(x: 12, y: 8))
            head.addLine(to: CGPoint(x: 26, y: 16))
            head.addQuadCurve(to: CGPoint(x: 38, y: 16), control: CGPoint(x: 32, y: 12))
            head.addLine(to: CGPoint(x: 52, y: 8))
            head.addLine(to: CGPoint(x: 48, y: 18))
            head.addQuadCurve(to: CGPoint(x: 48, y: 46), control: CGPoint(x: 58, y: 30))
            head.addQuadCurve(to: CGPoint(x: 16, y: 46), control: CGPoint(x: 32, y: 56))
            head.addQuadCurve(to: CGPoint(x: 16, y: 18), control: CGPoint(x: 6, y: 30))
            context.fill(head, with: .color(.white.opacity(0.95)))
            context.fill(Path(ellipseIn: CGRect(x: 24, y: 26, width: 5, height: 6)), with: .color(Color(red: 0.12, green: 0.10, blue: 0.24)))
            context.fill(Path(ellipseIn: CGRect(x: 35, y: 26, width: 5, height: 6)), with: .color(Color(red: 0.12, green: 0.10, blue: 0.24)))
        }
        .frame(width: size, height: size)
        .accessibilityLabel("Agent Bridge")
    }
}

struct ConnectionBadge: View {
    @EnvironmentObject private var model: AppModel
    var pulsing: Bool = true

    var body: some View {
        HStack(spacing: 6) {
            PulseDot(color: model.connected ? Color.green : Color.red, pulsing: pulsing && model.connected)
            Text(model.connected ? "Connected" : "Offline")
                .font(.caption.weight(.medium))
                .foregroundStyle(.secondary)
            if model.waitingCount > 0 {
                Text("\(model.waitingCount) waiting")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(.orange)
            }
        }
        .padding(.horizontal, 9)
        .padding(.vertical, 5)
        .background(Color.primary.opacity(0.05), in: Capsule())
        .overlay(Capsule().strokeBorder(BridgeTheme.hairline, lineWidth: 1))
    }
}

struct PulseDot: View {
    let color: Color
    var pulsing: Bool = false
    @State private var pulse = false

    var body: some View {
        ZStack {
            if pulsing {
                Circle()
                    .fill(color.opacity(0.28))
                    .frame(width: 12, height: 12)
                    .scaleEffect(pulse ? 1.25 : 0.85)
                    .opacity(pulse ? 0.15 : 0.55)
                    // Keep the repeating pulse on this halo only. `withAnimation`
                    // installs a process-wide transaction that desyncs text and
                    // capsule layers inside MenuBarExtra(.window) popovers.
                    .animation(
                        .easeInOut(duration: 1.15).repeatForever(autoreverses: true),
                        value: pulse
                    )
            }
            Circle()
                .fill(color)
                .frame(width: 7, height: 7)
        }
        .frame(width: 12, height: 12)
        .onAppear {
            pulse = pulsing
        }
        .onChange(of: pulsing) { _, isPulsing in
            pulse = isPulsing
        }
    }
}

struct PathMetaRow: View {
    let title: String
    let path: String?
    var revealEnabled: Bool = true

    var body: some View {
        HStack(alignment: .center, spacing: 10) {
            Text(title)
                .font(.caption)
                .foregroundStyle(.secondary)
                .frame(width: 78, alignment: .leading)
            Text(PathDisplay.abbreviatedHome(path))
                .font(.system(.caption, design: .monospaced))
                .lineLimit(1)
                .truncationMode(.middle)
                .textSelection(.enabled)
                .help(PathDisplay.display(path))
            Spacer(minLength: 8)
            if let path = PathDisplay.cleaned(path) {
                HStack(spacing: 4) {
                    Button {
                        WorkspaceActions.copy(path)
                    } label: {
                        Image(systemName: "doc.on.doc")
                    }
                    .help("Copy path")
                    if revealEnabled {
                        Button {
                            WorkspaceActions.openFinder(path)
                        } label: {
                            Image(systemName: "folder")
                        }
                        .help("Reveal in Finder")
                    }
                }
                .buttonStyle(.borderless)
                .controlSize(.small)
            }
        }
    }
}

struct MetaRow: View {
    let title: String
    let value: String?

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Text(title)
                .font(.caption)
                .foregroundStyle(.secondary)
                .frame(width: 78, alignment: .leading)
            Text(value?.isEmpty == false ? value! : "—")
                .font(.callout)
                .textSelection(.enabled)
                .lineLimit(2)
            Spacer(minLength: 0)
        }
    }
}

struct HideSystemListSelection: NSViewRepresentable {
    func makeNSView(context: Context) -> NSView {
        let view = NSView(frame: .zero)
        DispatchQueue.main.async { Self.configure(from: view) }
        return view
    }

    func updateNSView(_ nsView: NSView, context: Context) {
        DispatchQueue.main.async { Self.configure(from: nsView) }
    }

    private static func configure(from view: NSView) {
        var current: NSView? = view
        while let node = current {
            if let table = node as? NSTableView {
                table.selectionHighlightStyle = .none
                table.backgroundColor = .clear
                return
            }
            current = node.superview
        }
    }
}

struct SelectableRowBackground: View {
    let selected: Bool
    var hovering: Bool = false

    var body: some View {
        RoundedRectangle(cornerRadius: BridgeTheme.rowRadius, style: .continuous)
            .fill(fill)
            .overlay(
                RoundedRectangle(cornerRadius: BridgeTheme.rowRadius, style: .continuous)
                    .strokeBorder(selected ? BridgeTheme.selectedStroke : BridgeTheme.hairline.opacity(hovering ? 1 : 0.55), lineWidth: 1)
            )
            .shadow(color: selected || hovering ? BridgeTheme.shadow : .clear, radius: hovering ? 8 : 4, y: hovering ? 2 : 1)
    }

    private var fill: Color {
        if selected { return BridgeTheme.selectedFill }
        if hovering { return BridgeTheme.hoverFill }
        return BridgeTheme.cardFill
    }
}

struct HoverRow<Content: View>: View {
    let selected: Bool
    @ViewBuilder var content: Content
    @State private var hovering = false

    var body: some View {
        content
            .padding(12)
            .background(SelectableRowBackground(selected: selected, hovering: hovering))
            .contentShape(RoundedRectangle(cornerRadius: BridgeTheme.rowRadius, style: .continuous))
            .onHover { hovering = $0 }
    }
}

struct ProgressTrack: View {
    let progress: Double
    var tint: Color = Color.accentColor

    var body: some View {
        GeometryReader { proxy in
            ZStack(alignment: .leading) {
                Capsule()
                    .fill(Color.primary.opacity(0.08))
                Capsule()
                    .fill(tint)
                    .frame(width: max(6, proxy.size.width * CGFloat(min(max(progress, 0), 1))))
            }
        }
        .frame(height: 6)
    }
}

struct SearchField: View {
    let placeholder: String
    @Binding var text: String

    var body: some View {
        HStack(spacing: 8) {
            Image(systemName: "magnifyingglass")
                .foregroundStyle(.secondary)
            TextField(placeholder, text: $text)
                .textFieldStyle(.plain)
            if !text.isEmpty {
                Button {
                    text = ""
                } label: {
                    Image(systemName: "xmark.circle.fill")
                        .foregroundStyle(.tertiary)
                }
                .buttonStyle(.plain)
            }
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 7)
        .background(BridgeTheme.subtleFill, in: RoundedRectangle(cornerRadius: 9, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 9, style: .continuous)
                .strokeBorder(BridgeTheme.hairline, lineWidth: 1)
        )
    }
}

struct FilterMenu<Content: View>: View {
    let title: String
    @ViewBuilder var content: Content

    var body: some View {
        Menu {
            content
        } label: {
            HStack(spacing: 5) {
                Text(title)
                    .font(.caption.weight(.semibold))
                    .lineLimit(1)
                Image(systemName: "chevron.down")
                    .font(.caption2.weight(.semibold))
            }
            .padding(.horizontal, 9)
            .padding(.vertical, 5)
            .background(BridgeTheme.subtleFill, in: Capsule())
            .overlay(Capsule().strokeBorder(BridgeTheme.hairline, lineWidth: 1))
        }
        .menuStyle(.borderlessButton)
        .fixedSize()
    }
}

struct RepoChip: View {
    let name: String
    var action: () -> Void
    @State private var hovering = false

    var body: some View {
        Button(action: action) {
            HStack(spacing: 6) {
                Image(systemName: "externaldrive")
                    .font(.caption2.weight(.semibold))
                Text(RepoMatchLogic.directoryName(name))
                    .font(.caption.weight(.medium))
                    .lineLimit(1)
                Image(systemName: "chevron.right")
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(.tertiary)
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 5)
            .background(hovering ? Color.accentColor.opacity(0.12) : BridgeTheme.subtleFill, in: Capsule())
            .overlay(Capsule().strokeBorder(hovering ? Color.accentColor.opacity(0.28) : BridgeTheme.hairline, lineWidth: 1))
        }
        .buttonStyle(.plain)
        .onHover { hovering in
            self.hovering = hovering
            if hovering {
                NSCursor.pointingHand.set()
            } else {
                NSCursor.arrow.set()
            }
        }
        .help("Open in Repositories")
    }
}

struct BrowserLinkList: View {
    let links: [TaskLink]

    var body: some View {
        if links.isEmpty {
            Text("No links.")
                .foregroundStyle(.secondary)
        } else {
            VStack(alignment: .leading, spacing: 12) {
                ForEach(LinkLogic.grouped(links)) { group in
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(spacing: 6) {
                            Image(systemName: group.symbolName)
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(.secondary)
                            Text(group.label)
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(.secondary)
                        }
                        ForEach(group.links) { link in
                            BrowserLinkRow(link: link)
                        }
                    }
                }
            }
        }
    }
}

struct BrowserLinkRow: View {
    let link: TaskLink
    @State private var hovering = false
    @State private var copied = false

    var body: some View {
        HStack(alignment: .center, spacing: 10) {
            Button {
                WorkspaceActions.openBrowser(link.url)
            } label: {
                HStack(alignment: .center, spacing: 10) {
                    Image(systemName: LinkLogic.symbolName(link.kind))
                        .font(.body.weight(.semibold))
                        .foregroundStyle(Color.accentColor)
                        .frame(width: 18)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(LinkLogic.displayTitle(for: link))
                            .font(.callout.weight(.semibold))
                            .foregroundStyle(Color.accentColor)
                            .lineLimit(1)
                        Text(LinkLogic.domain(for: link.url))
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            .lineLimit(1)
                    }
                    Spacer(minLength: 8)
                    Image(systemName: "arrow.up.right")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(hovering ? Color.accentColor : Color.secondary)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .disabled(LinkLogic.resolveBrowserURL(link.url) == nil)
            .help(link.url)

            Button {
                WorkspaceActions.copy(link.url)
                copied = true
                DispatchQueue.main.asyncAfter(deadline: .now() + 1.2) {
                    copied = false
                }
            } label: {
                HStack(spacing: 4) {
                    Image(systemName: copied ? "checkmark" : "doc.on.doc")
                    if copied {
                        Text("Copied")
                            .font(.caption2.weight(.semibold))
                    }
                }
                .foregroundStyle(copied ? Color.green : Color.secondary)
            }
            .buttonStyle(.borderless)
            .help("Copy URL")
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 8)
        .background(hovering ? BridgeTheme.hoverFill : BridgeTheme.subtleFill, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 10, style: .continuous)
                .strokeBorder(hovering ? Color.accentColor.opacity(0.22) : BridgeTheme.hairline, lineWidth: 1)
        )
        .onHover { hovering in
            self.hovering = hovering
            if hovering, LinkLogic.resolveBrowserURL(link.url) != nil {
                NSCursor.pointingHand.set()
            } else {
                NSCursor.arrow.set()
            }
        }
    }
}

struct EmptyHint: View {
    let text: String

    var body: some View {
        Text(text)
            .font(.callout)
            .foregroundStyle(.secondary)
            .frame(maxWidth: .infinity, alignment: .leading)
    }
}
