import AppKit
import SwiftUI
import AgentBridgeKit

enum MainWindowActivator {
    @MainActor
    static func activate(openWindow: OpenWindowAction) {
        NSApp.activate(ignoringOtherApps: true)
        if let window = findMainWindow() {
            present(window)
            return
        }
        openWindow(id: MainWindowLogic.windowID)
        DispatchQueue.main.async {
            NSApp.activate(ignoringOtherApps: true)
            if let window = findMainWindow() {
                present(window)
            }
        }
    }

    @MainActor
    static func activateExistingOrRequestOpen(_ requestOpen: () -> Void) {
        NSApp.activate(ignoringOtherApps: true)
        if let window = findMainWindow() {
            present(window)
            return
        }
        requestOpen()
        DispatchQueue.main.async {
            NSApp.activate(ignoringOtherApps: true)
            if let window = findMainWindow() {
                present(window)
            }
        }
    }

    @MainActor
    static func findMainWindow() -> NSWindow? {
        NSApp.windows.first { window in
            MainWindowLogic.isMainWindowCandidate(
                title: window.title,
                levelRawValue: window.level.rawValue,
                isPanel: window is NSPanel,
                width: window.frame.width
            )
        }
    }

    @MainActor
    private static func present(_ window: NSWindow) {
        if window.isMiniaturized {
            window.deminiaturize(nil)
        }
        window.makeKeyAndOrderFront(nil)
        window.orderFrontRegardless()
    }
}
