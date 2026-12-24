import AppKit
import SwiftUI
import AgentBridgeKit

struct MainSplitView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        Group {
            if model.section == .workTasks && model.workTaskViewMode == .kanban {
                kanbanSplitView
            } else if model.section == .webhooks {
                webhooksSplitView
            } else if model.section == .office {
                officeSplitView
            } else {
                standardSplitView
            }
        }
        .navigationSplitViewStyle(.balanced)
        .toolbar {
            ToolbarItem(placement: .automatic) {
                ConnectionBadge()
            }
            ToolbarItem(placement: .automatic) {
                Button {
                    Task { await model.refresh(forceRepos: true, manual: true) }
                } label: {
                    if model.isManualRefreshing {
                        ProgressView()
                            .controlSize(.small)
                    } else {
                        Label("Refresh", systemImage: "arrow.clockwise")
                    }
                }
                .disabled(model.isManualRefreshing)
                .help("Refresh")
            }
            ToolbarItem(placement: .automatic) {
                CatHeadMark(size: 18)
                    .help("Agent Bridge")
            }
            ToolbarItem(placement: .automatic) {
                Button {
                    model.showSettings = true
                } label: {
                    Label("Settings", systemImage: "gearshape")
                }
                .help("Settings")
            }
        }
        .sheet(isPresented: $model.showSettings) {
            SettingsSheet()
                .environmentObject(model)
        }
        .overlay(alignment: .bottom) {
            if let error = model.lastError, !model.connected {
                Text(error)
                    .font(.caption)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                    .background(.regularMaterial, in: Capsule())
                    .padding()
            }
        }
        .onChange(of: model.selectedTaskID) { _, newValue in
            if let newValue {
                Task { await model.loadTaskDetail(newValue) }
            }
        }
        .onChange(of: model.selectedProjectID) { _, newValue in
            if let newValue {
                Task { await model.loadProjectDetail(newValue) }
            }
        }
        .onChange(of: model.selectedWorkTaskID) { _, newValue in
            if let newValue {
                Task { await model.loadWorkTaskDetail(newValue) }
            }
        }
        .onChange(of: model.section) { _, newValue in
            if newValue == .reports {
                Task { await model.refreshReports() }
            }
            if newValue == .webhooks {
                Task { await model.refreshBotWebhooks() }
            }
        }
        .sheet(isPresented: $model.showNewProjectSheet) {
            ProjectEditorSheet(mode: .create)
                .environmentObject(model)
        }
        .sheet(isPresented: $model.showEditProjectSheet) {
            ProjectEditorSheet(mode: .edit)
                .environmentObject(model)
        }
        .sheet(isPresented: $model.showNewWorkTaskSheet) {
            WorkTaskEditorSheet(mode: .create)
                .environmentObject(model)
        }
        .sheet(isPresented: $model.showEditWorkTaskSheet) {
            WorkTaskEditorSheet(mode: .edit)
                .environmentObject(model)
        }
        .sheet(isPresented: $model.showDispatchSheet) {
            DispatchWorkTaskSheet()
                .environmentObject(model)
        }
        .sheet(isPresented: $model.showWebhookEditor) {
            WebhookEditorSheet()
                .environmentObject(model)
        }
        .confirmationDialog(
            "Remove bot webhook?",
            isPresented: Binding(
                get: { model.webhookPendingDelete != nil },
                set: { if !$0 { model.webhookPendingDelete = nil } }
            ),
            titleVisibility: .visible
        ) {
            Button("Delete", role: .destructive) {
                if let bot = model.webhookPendingDelete {
                    Task { await model.deleteBotWebhook(bot) }
                }
            }
            Button("Cancel", role: .cancel) {
                model.webhookPendingDelete = nil
            }
        } message: {
            Text(model.webhookPendingDelete.map { "Remove webhook registration for \($0.ownerBot)?" } ?? "")
        }
        .onAppear {
            fitMainWindowToVisibleScreen()
        }
        .onChange(of: model.workTaskViewMode) { _, mode in
            if mode == .list {
                model.kanbanShowsDetail = false
            }
        }
    }

    private var sidebarColumn: some View {
        SidebarView()
            .navigationSplitViewColumnWidth(
                min: BridgeTheme.sidebarMin,
                ideal: BridgeTheme.sidebarIdeal,
                max: BridgeTheme.sidebarMax
            )
    }

    private var standardSplitView: some View {
        NavigationSplitView {
            sidebarColumn
        } content: {
            Group {
                switch model.section {
                case .projects:
                    ProjectListColumn()
                case .workTasks:
                    WorkTaskListColumn()
                case .agentTasks:
                    TaskListColumn()
                case .reports:
                    ReportsFilterColumn()
                case .repositories:
                    RepoListColumn()
                case .office:
                    EmptyView()
                case .webhooks:
                    WebhooksWorkspace()
                }
            }
            .navigationSplitViewColumnWidth(min: BridgeTheme.listMin, ideal: BridgeTheme.listIdeal)
        } detail: {
            Group {
                switch model.section {
                case .projects:
                    ProjectDetailView()
                case .workTasks:
                    WorkTaskDetailView()
                case .agentTasks:
                    TaskDetailView()
                case .reports:
                    ReportsDetailView()
                case .repositories:
                    RepoDetailView()
                case .office:
                    OfficeWorkspace()
                case .webhooks:
                    WebhooksWorkspace()
                }
            }
            .frame(minWidth: BridgeTheme.detailMin)
        }
    }

    private var kanbanSplitView: some View {
        NavigationSplitView {
            sidebarColumn
        } detail: {
            WorkTaskKanbanWorkspace()
                .frame(minWidth: BridgeTheme.detailMin, maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
    }

    private var webhooksSplitView: some View {
        NavigationSplitView {
            sidebarColumn
        } detail: {
            WebhooksWorkspace()
                .frame(minWidth: BridgeTheme.detailMin, maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
    }

    private var officeSplitView: some View {
        NavigationSplitView {
            sidebarColumn
        } detail: {
            OfficeWorkspace()
                .frame(minWidth: BridgeTheme.detailMin, maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
    }
}

private func fitMainWindowToVisibleScreen() {
    for delay in [0.05, 0.25, 0.7, 1.2, 1.8] {
        DispatchQueue.main.asyncAfter(deadline: .now() + delay) {
            guard let window = NSApp.windows.first(where: { $0.isVisible && $0.title == "Agent Bridge" }) ?? NSApp.mainWindow else { return }
            FitWindowView.fit(window)
        }
    }
}

struct SidebarView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(spacing: 0) {
            List(selection: sidebarSelection) {
                Section {
                    ForEach(SidebarSection.allCases) { item in
                        SidebarItemRow(
                            section: item,
                            count: badge(for: item),
                            selected: model.section == item
                        )
                        .contentShape(Rectangle())
                        .tag(item)
                    }
                } header: {
                    Text("Workspace")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(.secondary)
                        .textCase(nil)
                }
            }
            .listStyle(.sidebar)
            .scrollContentBackground(.hidden)
            .background(HideSystemListSelection())

            SidebarStatusFooter()
                .padding(.horizontal, 10)
                .padding(.bottom, 10)
        }
        .navigationTitle("Agent Bridge")
        .background(.ultraThinMaterial)
    }

    private var sidebarSelection: Binding<SidebarSection?> {
        Binding(
            get: { model.section },
            set: { newValue in
                if let newValue {
                    model.section = newValue
                }
            }
        )
    }

    private func badge(for section: SidebarSection) -> Int {
        switch section {
        case .projects:
            return model.projects.count
        case .workTasks:
            return model.openWorkTaskCount
        case .agentTasks:
            return model.waitingCount > 0 ? model.waitingCount : model.tasks.count
        case .reports:
            return 0
        case .repositories:
            return model.repos.count
        case .office:
            return 0
        case .webhooks:
            return model.botWebhooks?.bots.count ?? 0
        }
    }
}

struct SidebarItemRow: View {
    let section: SidebarSection
    let count: Int
    let selected: Bool

    var body: some View {
        HStack(spacing: 8) {
            Label(section.title, systemImage: section.symbol)
                .labelStyle(.titleAndIcon)
                .lineLimit(1)
                .font(.body.weight(selected ? .semibold : .regular))
            Spacer(minLength: 6)
            if count > 0 {
                CountCapsule(count: count, emphasized: selected, onAccent: selected)
            }
        }
        .padding(.vertical, 4)
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(selected ? .isSelected : [])
    }
}

struct SidebarStatusFooter: View {
    @EnvironmentObject private var model: AppModel
    @State private var showServer = false
    @State private var hovering = false

    var body: some View {
        Button {
            model.refreshLaunchdState()
            showServer.toggle()
        } label: {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 8) {
                    PulseDot(
                        color: model.connected ? Color.green : (model.waitingCount > 0 ? Color.orange : Color.red),
                        pulsing: model.connected
                    )
                    Text(model.connected ? "Service connected" : "Service offline")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(.primary)
                        .lineLimit(1)
                    Spacer(minLength: 0)
                    Image(systemName: "slider.horizontal.3")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                HStack(spacing: 10) {
                    footerStat("Running", model.runningCount, color: BridgeTheme.statusColor("running"))
                    footerStat("Waiting", model.waitingCount, color: BridgeTheme.statusColor("waiting_input"))
                    Spacer(minLength: 0)
                }
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 10)
            .background(hovering ? BridgeTheme.hoverFill : BridgeTheme.cardFill, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .strokeBorder(BridgeTheme.hairline, lineWidth: 1)
            )
            .contentShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
        }
        .buttonStyle(.plain)
        .onHover { hovering = $0 }
        .help(healthTooltip)
        .popover(isPresented: $showServer, arrowEdge: .top) {
            ServerManagementView()
                .environmentObject(model)
                .padding(16)
                .frame(width: 340)
        }
    }

    private var healthTooltip: String {
        if let health = model.health, model.connected {
            let host = health.host ?? "127.0.0.1"
            let port = health.port.map(String.init) ?? "—"
            let runners = health.runnersAlive.map { "\($0) runners" } ?? "runners —"
            return "\(host):\(port) · \(runners) · \(model.runningCount) running · \(model.waitingCount) waiting"
        }
        return "Server management"
    }

    private func footerStat(_ title: String, _ value: Int, color: Color) -> some View {
        HStack(spacing: 4) {
            Text(title)
                .font(.caption2)
                .foregroundStyle(.secondary)
            Text("\(value)")
                .font(.caption.weight(.semibold).monospacedDigit())
                .foregroundStyle(value > 0 ? color : Color.secondary)
        }
    }
}
