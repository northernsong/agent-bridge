import SwiftUI
import AgentBridgeKit

@main
struct AgentBridgeApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @StateObject private var model = AppModel()

    var body: some Scene {
        Window("Agent Bridge", id: MainWindowLogic.windowID) {
            MainSplitView()
                .environmentObject(model)
                .frame(minWidth: BridgeTheme.windowMinWidth, minHeight: BridgeTheme.windowMinHeight)
                .background(WindowVisibleFrameFitter())
                .background(MainWindowBootstrap(appDelegate: appDelegate, model: model))
                .onAppear {
                    model.start()
                }
        }
        .defaultSize(width: BridgeTheme.windowDefaultWidth, height: BridgeTheme.windowDefaultHeight)
        .commands {
            CommandGroup(after: .sidebar) {
                Button("Refresh") {
                    Task { await model.refresh(forceRepos: true, manual: true) }
                }
                .keyboardShortcut("r", modifiers: [.command])
                Button("Projects") {
                    model.section = .projects
                }
                .keyboardShortcut("1", modifiers: [.command])
                Button("Tasks") {
                    model.section = .workTasks
                }
                .keyboardShortcut("2", modifiers: [.command])
                Button("Agent Tasks") {
                    model.section = .agentTasks
                }
                .keyboardShortcut("3", modifiers: [.command])
                Button("Reports") {
                    model.section = .reports
                }
                .keyboardShortcut("4", modifiers: [.command])
                Button("Repositories") {
                    model.section = .repositories
                }
                .keyboardShortcut("5", modifiers: [.command])
                Button("Webhooks") {
                    model.section = .webhooks
                }
                .keyboardShortcut("6", modifiers: [.command])
            }
        }

        Settings {
            SettingsView()
                .environmentObject(model)
                .background(MainWindowBootstrap(appDelegate: appDelegate, model: model))
        }
    }
}

/// Captures `openWindow` from a live SwiftUI scene and wires the AppKit menu bar /
/// Dock-reopen paths. Registered from both the main window and Settings so reopen
/// still works after the main window has been closed (and its view tree destroyed).
private struct MainWindowBootstrap: View {
    let appDelegate: AppDelegate
    let model: AppModel
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        Color.clear
            .frame(width: 0, height: 0)
            .accessibilityHidden(true)
            .onAppear {
                appDelegate.register(model: model) {
                    openWindow(id: MainWindowLogic.windowID)
                }
            }
    }
}
