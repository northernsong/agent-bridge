import AppKit
import SwiftUI
import AgentBridgeKit

struct MenuBarLabel: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        HStack(spacing: 4) {
            Image(systemName: iconName)
            if model.runningCount > 0 {
                Text("\(model.runningCount)")
                    .font(.caption2.monospacedDigit())
            }
            if model.waitingCount > 0 {
                Circle()
                    .fill(Color.orange)
                    .frame(width: 7, height: 7)
            }
        }
    }

    private var iconName: String {
        if !model.connected {
            return "bolt.horizontal.circle"
        }
        if model.waitingCount > 0 {
            return "exclamationmark.bubble.fill"
        }
        return "point.3.connected.trianglepath.dotted"
    }
}

struct MenuBarPanel: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.openWindow) private var openWindow

    /// When hosted inside an `NSPopover`, the parent supplies this so Open Window
    /// can dismiss the popover and reopen via the AppDelegate-captured action.
    var onOpenMainWindow: (() -> Void)? = nil

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("Agent Bridge").font(.headline)
                Spacer()
                ConnectionBadge(pulsing: false)
            }
            Divider()
            if model.activeMenuTasks.isEmpty {
                Text("No active tasks")
                    .foregroundStyle(.secondary)
                    .frame(maxWidth: .infinity, alignment: .leading)
            } else {
                ForEach(model.activeMenuTasks.prefix(8)) { task in
                    Button {
                        model.selectTask(task.taskId)
                        activateMainWindow()
                    } label: {
                        HStack {
                            VStack(alignment: .leading) {
                                Text(task.purpose?.isEmpty == false ? task.purpose! : task.taskId)
                                    .lineLimit(1)
                                Text(task.taskId).font(.caption.monospaced()).foregroundStyle(.secondary)
                            }
                            Spacer()
                            StatusPill(status: task.status)
                        }
                    }
                    .buttonStyle(.plain)
                }
            }
            Divider()
            HStack {
                Button("Refresh") {
                    Task { await model.refresh(forceRepos: true, manual: true) }
                }
                Spacer()
                Button("Open Window") {
                    activateMainWindow()
                }
                Button("Quit") {
                    NSApp.terminate(nil)
                }
            }
        }
        .padding(12)
        .frame(width: 340, alignment: .topLeading)
        .fixedSize(horizontal: true, vertical: true)
        .transaction { transaction in
            transaction.animation = nil
            transaction.disablesAnimations = true
        }
    }

    private func activateMainWindow() {
        if let onOpenMainWindow {
            onOpenMainWindow()
            return
        }
        MainWindowActivator.activate(openWindow: openWindow)
    }
}

struct SettingsView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        Form {
            Section("Connection") {
                TextField("Server URL", text: $model.serverURLString)
                Stepper(value: $model.refreshInterval, in: 1...30, step: 1) {
                    Text("Auto-refresh: \(Int(model.refreshInterval))s")
                }
                LabeledContent("Repo roots") {
                    Text(model.repoRoots.isEmpty ? "—" : model.repoRoots.joined(separator: "\n"))
                        .multilineTextAlignment(.trailing)
                        .textSelection(.enabled)
                }
                if let depth = model.publicConfig?.repoScanDepth {
                    LabeledContent("Scan depth", value: "\(depth)")
                }
                if let autoStart = model.publicConfig?.taskAutoStartOnDispatch {
                    LabeledContent("Auto-start on dispatch", value: autoStart ? "On" : "Off")
                }
                if let autoReview = model.publicConfig?.taskAutoReviewOnAgentDone {
                    LabeledContent("Auto-review on agent done", value: autoReview ? "On" : "Off")
                }
                Button("Save Connection") {
                    model.applyServerURL()
                }
            }
            Section("Terminal") {
                Picker("Preferred Terminal", selection: $model.preferredTerminal) {
                    ForEach(TerminalApp.allCases) { app in
                        Text(model.isTerminalInstalled(app) ? app.displayName : "\(app.displayName) (Not installed)")
                            .tag(app)
                            .disabled(!model.isTerminalInstalled(app))
                    }
                }
                Text("Used for Agent Tasks → Open in Terminal and Repositories → Terminal. If nothing is chosen, or the chosen app is no longer installed, Ghostty, then iTerm2, then Terminal is used.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            Section("Server") {
                ServerManagementView()
            }
        }
        .formStyle(.grouped)
        .frame(minWidth: 520, minHeight: 460)
        .onAppear {
            model.refreshLaunchdState()
            model.refreshInstalledTerminals()
        }
    }
}

struct SettingsSheet: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Text("Settings").font(.title2.weight(.semibold))
                Spacer()
                Button("Done") { dismiss() }
                    .keyboardShortcut(.cancelAction)
            }
            .padding([.horizontal, .top], 16)
            SettingsView()
                .environmentObject(model)
        }
        .frame(width: 560, height: 560)
        .background(BridgeTheme.canvas)
        .onExitCommand { dismiss() }
    }
}

struct ServerManagementView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                Circle()
                    .fill(statusColor)
                    .frame(width: 8, height: 8)
                Text(statusTitle)
                    .font(.headline)
                Spacer()
                if let pid = model.launchdStatus.pid {
                    Text("PID \(pid)")
                        .font(.caption.monospaced())
                        .foregroundStyle(.secondary)
                }
            }
            if let health = model.health, model.connected {
                Text(healthSummary(health))
                    .font(.caption.monospaced())
                    .foregroundStyle(.secondary)
                    .textSelection(.enabled)
            } else {
                Text(model.serverURLString)
                    .font(.caption.monospaced())
                    .foregroundStyle(.secondary)
            }
            HStack(spacing: 8) {
                Button("Start") { Task { await model.startServer() } }
                    .disabled(model.isServerBusy)
                Button("Stop") { Task { await model.stopServer() } }
                    .disabled(model.isServerBusy)
                Button("Restart") { Task { await model.restartServer() } }
                    .disabled(model.isServerBusy)
            }
            Toggle("Launch at Login", isOn: Binding(
                get: { model.launchAtLogin },
                set: { model.setLaunchAtLogin($0) }
            ))
            .disabled(model.isServerBusy)
            Text("开机自启 writes RunAtLoad in ~/Library/LaunchAgents/com.agent-bridge.plist")
                .font(.caption)
                .foregroundStyle(.secondary)
            if let message = model.serverActionMessage {
                Text(message)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            if let error = model.serverActionError {
                Text(error)
                    .font(.caption)
                    .foregroundStyle(.red)
                    .textSelection(.enabled)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var statusColor: Color {
        if model.launchdStatus.running || model.connected { return .green }
        return .red
    }

    private var statusTitle: String {
        if model.launchdStatus.running || model.connected { return "Running" }
        return "Stopped"
    }

    private func healthSummary(_ health: HealthResponse) -> String {
        let host = health.host ?? "127.0.0.1"
        let port = health.port.map(String.init) ?? "—"
        let runners = health.runnersAlive.map { "runners \($0)" } ?? "runners —"
        let counts = health.counts?
            .sorted { $0.key < $1.key }
            .map { "\($0.key)=\($0.value)" }
            .joined(separator: " ") ?? ""
        return "\(host):\(port)  \(runners)  \(counts)".trimmingCharacters(in: .whitespaces)
    }
}
