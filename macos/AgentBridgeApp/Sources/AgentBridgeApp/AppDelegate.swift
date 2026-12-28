import AppKit
import SwiftUI

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    let menuBarController = MenuBarStatusController()

    private var model: AppModel?
    private var openMainWindow: (() -> Void)?
    private var didInstallMenuBar = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        // Menu bar is installed once AppModel + openWindow are registered from SwiftUI.
    }

    /// Without `MenuBarExtra`, AppKit would quit when the last SwiftUI window
    /// closes. Keep the process alive for the status-item / popover UX.
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        false
    }

    func applicationShouldHandleReopen(
        _ sender: NSApplication,
        hasVisibleWindows flag: Bool
    ) -> Bool {
        activateMainWindow()
        return true
    }

    func register(model: AppModel, openMainWindow: @escaping () -> Void) {
        self.model = model
        self.openMainWindow = openMainWindow
        guard !didInstallMenuBar else { return }
        didInstallMenuBar = true
        menuBarController.install(model: model) { [weak self] in
            self?.activateMainWindow()
        }
    }

    func activateMainWindow() {
        if let openMainWindow {
            MainWindowActivator.activateExistingOrRequestOpen(openMainWindow)
        } else if let window = MainWindowActivator.findMainWindow() {
            if window.isMiniaturized {
                window.deminiaturize(nil)
            }
            window.makeKeyAndOrderFront(nil)
            window.orderFrontRegardless()
            NSApp.activate(ignoringOtherApps: true)
        }
    }
}
