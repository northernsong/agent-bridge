import AppKit
import Combine
import SwiftUI

/// Replaces `MenuBarExtra(.window)` with an `NSStatusItem` + `NSPopover`.
/// `NSPopover` sizes strictly to measured SwiftUI content, avoiding the large
/// top/bottom blank bands `MenuBarExtra(.window)` leaves on recent macOS.
@MainActor
final class MenuBarStatusController: NSObject, NSPopoverDelegate {
    private var statusItem: NSStatusItem?
    private var popover: NSPopover?
    private var hostingController: NSHostingController<HostedMenuBarRoot>?
    private var model: AppModel?
    private var activateMainWindow: (() -> Void)?
    private var cancellables = Set<AnyCancellable>()
    private var measuredContentHeight: CGFloat?

    func install(model: AppModel, activateMainWindow: @escaping () -> Void) {
        self.model = model
        self.activateMainWindow = activateMainWindow

        let item = statusItem ?? NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.target = self
        item.button?.action = #selector(togglePopover(_:))
        item.button?.imagePosition = .imageLeading
        statusItem = item

        let root = HostedMenuBarRoot(
            model: model,
            onOpenMainWindow: { [weak self] in
                self?.closePopover()
                activateMainWindow()
            },
            onContentSizeChange: { [weak self] size in
                self?.measuredContentHeight = size.height
                self?.applyContentSize(NSSize(width: 340, height: size.height))
            }
        )
        let hosting = NSHostingController(rootView: root)
        hosting.sizingOptions = [.preferredContentSize]
        hostingController = hosting

        let popover = NSPopover()
        popover.behavior = .transient
        popover.animates = false
        popover.delegate = self
        popover.contentViewController = hosting
        self.popover = popover

        cancellables.removeAll()
        model.objectWillChange
            .receive(on: DispatchQueue.main)
            .sink { [weak self] _ in
                self?.refreshStatusItem()
                // Let SwiftUI relayout, then sync from measured / fitting size.
                DispatchQueue.main.async { [weak self] in
                    self?.syncPopoverContentSize()
                }
            }
            .store(in: &cancellables)

        refreshStatusItem()
        syncPopoverContentSize()
    }

    func closePopover() {
        popover?.performClose(nil)
    }

    @objc
    private func togglePopover(_ sender: Any?) {
        guard let button = statusItem?.button, let popover else { return }
        if popover.isShown {
            popover.performClose(sender)
            return
        }
        syncPopoverContentSize()
        popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
        NSApp.activate(ignoringOtherApps: true)
        // One more pass after the popover is on-screen and SwiftUI has laid out.
        DispatchQueue.main.async { [weak self] in
            self?.syncPopoverContentSize()
        }
    }

    private func refreshStatusItem() {
        guard let button = statusItem?.button, let model else { return }

        let config = NSImage.SymbolConfiguration(pointSize: 12, weight: .medium)
        let image = NSImage(
            systemSymbolName: statusSymbolName(for: model),
            accessibilityDescription: "Agent Bridge"
        )
        button.image = image?.withSymbolConfiguration(config)
        button.imagePosition = .imageLeading
        button.title = model.runningCount > 0 ? "\(model.runningCount)" : ""
        button.appearsDisabled = false
        button.toolTip = "Agent Bridge"
    }

    private func statusSymbolName(for model: AppModel) -> String {
        if !model.connected {
            return "bolt.horizontal.circle"
        }
        if model.waitingCount > 0 {
            return "exclamationmark.bubble.fill"
        }
        return "point.3.connected.trianglepath.dotted"
    }

    private func syncPopoverContentSize() {
        guard let hostingController else { return }
        hostingController.view.layoutSubtreeIfNeeded()

        let fitted = hostingController.view.fittingSize
        let proposed = hostingController.sizeThatFits(
            in: NSSize(width: 340, height: CGFloat.greatestFiniteMagnitude)
        )
        let measured = measuredContentHeight ?? 0
        let height = max(fitted.height, proposed.height, measured, 1)
        applyContentSize(NSSize(width: 340, height: height))
    }

    private func applyContentSize(_ size: NSSize) {
        guard let hostingController, let popover else { return }
        let clamped = NSSize(width: 340, height: max(size.height, 1))
        hostingController.preferredContentSize = clamped
        popover.contentSize = clamped
    }

    func popoverWillShow(_ notification: Notification) {
        syncPopoverContentSize()
    }

    func popoverDidShow(_ notification: Notification) {
        syncPopoverContentSize()
    }
}

/// Concrete root view so `NSHostingController` can size without `AnyView` erasure.
private struct HostedMenuBarRoot: View {
    @ObservedObject var model: AppModel
    let onOpenMainWindow: () -> Void
    let onContentSizeChange: (CGSize) -> Void

    var body: some View {
        MenuBarPanel(onOpenMainWindow: onOpenMainWindow)
            .environmentObject(model)
            .background(
                GeometryReader { proxy in
                    Color.clear
                        .preference(key: MenuBarContentSizeKey.self, value: proxy.size)
                }
            )
            .onPreferenceChange(MenuBarContentSizeKey.self) { size in
                onContentSizeChange(size)
            }
    }
}

private struct MenuBarContentSizeKey: PreferenceKey {
    static var defaultValue: CGSize = .zero
    static func reduce(value: inout CGSize, nextValue: () -> CGSize) {
        value = nextValue()
    }
}
