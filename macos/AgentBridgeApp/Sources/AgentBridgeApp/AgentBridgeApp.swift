import SwiftUI
import AgentBridgeKit

@main
struct AgentBridgeApp: App {
    @StateObject private var model = AppModel()

    var body: some Scene {
        WindowGroup("Agent Bridge") {
            MainSplitView()
                .environmentObject(model)
                .frame(minWidth: BridgeTheme.windowMinWidth, minHeight: BridgeTheme.windowMinHeight)
                .background(WindowVisibleFrameFitter())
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
        }

        MenuBarExtra {
            MenuBarPanel()
                .environmentObject(model)
        } label: {
            MenuBarLabel()
                .environmentObject(model)
        }
        .menuBarExtraStyle(.window)
    }
}
