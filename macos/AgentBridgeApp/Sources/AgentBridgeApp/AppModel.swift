import AppKit
import Foundation
import SwiftUI
import AgentBridgeKit

enum SidebarSection: String, CaseIterable, Identifiable, Hashable {
    case projects
    case workTasks
    case agentTasks
    case reports
    case repositories
    case office
    case webhooks

    var id: String { rawValue }

    var title: String {
        switch self {
        case .projects: return "Projects"
        case .workTasks: return "Tasks"
        case .agentTasks: return "Agent Tasks"
        case .reports: return "Reports"
        case .repositories: return "Repositories"
        case .office: return OfficeLogic.sectionTitle
        case .webhooks: return "Webhooks"
        }
    }

    var symbol: String {
        switch self {
        case .projects: return "folder"
        case .workTasks: return "checklist"
        case .agentTasks: return "bolt.horizontal.circle"
        case .reports: return "chart.bar"
        case .repositories: return "externaldrive"
        case .office: return OfficeLogic.sectionSymbol
        case .webhooks: return "arrow.triangle.branch"
        }
    }
}

@MainActor
final class AppModel: ObservableObject {
    @Published var serverURLString: String {
        didSet { UserDefaults.standard.set(serverURLString, forKey: "serverURL") }
    }
    @Published var refreshInterval: Double {
        didSet { UserDefaults.standard.set(refreshInterval, forKey: "refreshInterval") }
    }
    @Published var connected = false
    @Published var health: HealthResponse?
    @Published var publicConfig: PublicConfig?
    @Published var botWebhooks: BotWebhooksResponse?
    @Published var webhookError: String?
    @Published var webhookBusy = false
    @Published var showWebhookEditor = false
    @Published var webhookEditorMode: WebhookEditorMode = .createBot
    @Published var webhookEditorOwnerBot = ""
    @Published var webhookPendingDelete: BotWebhookEntry?
    @Published var tasks: [TaskItem] = []
    @Published var projects: [ProjectItem] = []
    @Published var workTasks: [WorkTask] = []
    @Published var repos: [RepoItem] = []
    @Published var repoRoots: [String] = []
    @Published var lastError: String?
    @Published var section: SidebarSection = .projects {
        didSet {
            if oldValue == .repositories && section != .repositories {
                if !repoSearchQuery.isEmpty {
                    repoSearchQuery = ""
                }
                if !repoQuery.isEmpty {
                    repoQuery = ""
                }
            }
        }
    }
    @Published var taskFilter: TaskFilter = .all
    @Published var selectedTaskID: String?
    @Published var selectedProjectID: String?
    @Published var selectedWorkTaskID: String?
    @Published var selectedProjectDetail: ProjectItem?
    @Published var selectedWorkTaskDetail: WorkTask?
    @Published var selectedWorkTaskActivity: [WorkTaskActivity] = []
    @Published var selectedRepoPath: String?
    @Published var workTaskViewMode: WorkTaskViewMode = .list
    @Published var kanbanShowsDetail = false
    @Published var workTaskFilter = WorkTaskFilter()
    @Published var showCancelledKanban = false
    @Published var showNewProjectSheet = false
    @Published var showEditProjectSheet = false
    @Published var showNewWorkTaskSheet = false
    @Published var newWorkTaskParentID: String?
    @Published var showEditWorkTaskSheet = false
    @Published var showDispatchSheet = false
    @Published var reportsOverview: ReportsOverview?
    @Published var reportsTasks: TasksReport?
    @Published var reportsAgentTasks: AgentTasksReport?
    @Published var reportPeriod: ReportPeriod = .week
    @Published var exportedMarkdown: String = ""
    @Published var workTaskNoteDraft: String = ""
    @Published var linkAgentTaskID: String = ""
    @Published var repoQuery: String = "" {
        didSet { scheduleRepoSearch() }
    }
    @Published var repoSearchQuery: String = ""
    @Published var selectedTaskDetail: TaskItem?
    @Published var selectedLogs: [String] = []
    @Published var selectedEvents: [TaskEvent] = []
    @Published var replyDraft: String = ""
    @Published var isManualRefreshing = false
    @Published var showSettings = false
    @Published var showResumeSheet = false
    @Published var resumeDraft = ""
    @Published var isResuming = false
    @Published var preferredTerminal: TerminalApp {
        didSet { UserDefaults.standard.set(preferredTerminal.rawValue, forKey: TerminalLaunch.defaultsKey) }
    }
    @Published var installedTerminals: Set<TerminalApp> = [.terminal]
    @Published var launchAtLogin = false
    @Published var launchdStatus = LaunchdRuntimeStatus(running: false, pid: nil, state: nil)
    @Published var serverActionMessage: String?
    @Published var serverActionError: String?
    @Published var isServerBusy = false
    @Published var logRevision = 0
    @Published var logsAppended = false
    @Published var autoScrollLogs = true

    private var client: APIClient
    private var pollTask: Task<Void, Never>?
    private var searchTask: Task<Void, Never>?
    private var previousStatuses: [String: String] = [:]
    private var started = false
    private var refreshInFlight = false
    private var loadedDetailTaskID: String?
    let notifier = NotificationService()

    init() {
        let stored = UserDefaults.standard.string(forKey: "serverURL") ?? "http://127.0.0.1:8766"
        self.serverURLString = stored
        let interval = UserDefaults.standard.object(forKey: "refreshInterval") as? Double ?? 3
        self.refreshInterval = interval
        self.preferredTerminal = TerminalLaunch.resolvePreferred(
            stored: UserDefaults.standard.string(forKey: TerminalLaunch.defaultsKey),
            isInstalled: TerminalLauncher.isInstalled
        )
        let url = URL(string: stored) ?? URL(string: "http://127.0.0.1:8766")!
        self.client = APIClient(baseURL: url)
        refreshInstalledTerminals()
        refreshLaunchdState()
    }

    var filteredTasks: [TaskItem] {
        TaskLogic.filter(tasks, by: taskFilter)
    }

    var groupedRepos: [RepoGroup] {
        TaskLogic.groupedRepos(repos, query: repoSearchQuery)
    }

    var runningCount: Int { TaskLogic.runningCount(tasks) }
    var waitingCount: Int { TaskLogic.waitingCount(tasks) }
    var activeMenuTasks: [TaskItem] { TaskLogic.activeTasks(tasks) }

    var selectedTask: TaskItem? {
        if let selectedTaskDetail, selectedTaskDetail.taskId == selectedTaskID {
            return selectedTaskDetail
        }
        return tasks.first { $0.taskId == selectedTaskID }
    }

    var selectedRepo: RepoItem? {
        repos.first { $0.path == selectedRepoPath }
    }

    var selectedProject: ProjectItem? {
        if let selectedProjectDetail, selectedProjectDetail.projectId == selectedProjectID {
            return selectedProjectDetail
        }
        return projects.first { $0.projectId == selectedProjectID }
    }

    var selectedWorkTask: WorkTask? {
        if let selectedWorkTaskDetail, selectedWorkTaskDetail.taskId == selectedWorkTaskID {
            return selectedWorkTaskDetail
        }
        return workTasks.first { $0.taskId == selectedWorkTaskID }
    }

    var filteredWorkTasks: [WorkTask] {
        WorkTaskLogic.filter(workTasks, with: workTaskFilter)
    }

    var kanbanColumns: [KanbanColumn] {
        WorkTaskLogic.kanbanColumns(filteredWorkTasks, includeCancelled: showCancelledKanban || workTaskFilter.includeCancelled)
    }

    var workTaskSourceKinds: [String] {
        WorkTaskLogic.sourceKinds(in: workTasks)
    }

    var openWorkTaskCount: Int {
        WorkTaskLogic.openCount(workTasks)
    }

    func start() {
        guard !started else { return }
        started = true
        notifier.prepare()
        pollTask = Task { [weak self] in
            while let self, !Task.isCancelled {
                await self.refresh(forceRepos: false, manual: false)
                let nanos = UInt64(max(1, self.refreshInterval) * 1_000_000_000)
                try? await Task.sleep(nanoseconds: nanos)
            }
        }
    }

    func applyServerURL() {
        let trimmed = serverURLString.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url = URL(string: trimmed) else {
            lastError = "Invalid server URL"
            return
        }
        serverURLString = trimmed
        Task { await client.updateBaseURL(url) }
        Task { await refresh(forceRepos: true, manual: true) }
    }

    func refresh(forceRepos: Bool, manual: Bool = false) async {
        if refreshInFlight && !manual { return }
        refreshInFlight = true
        if manual { isManualRefreshing = true }
        defer {
            refreshInFlight = false
            if manual { isManualRefreshing = false }
        }

        // Only /health decides Online/Offline. A /tasks, /work-tasks, /projects,
        // or /reports failure (network or decode) must not flip a healthy daemon to Offline.
        do {
            let health = try await client.health()
            applyHealth(health)
            setIfChanged(\.connected, health.ok)
        } catch {
            setIfChanged(\.connected, false)
            setIfChanged(\.lastError, error.localizedDescription)
        }

        do {
            let tasks = try await client.tasks()
            applyTasks(tasks)
            if connected {
                setIfChanged(\.lastError, nil)
            }
            notifyTransitions(for: tasks)
            previousStatuses = TaskLogic.statusMap(tasks)
            ensureSelections()
            if let selectedTaskID {
                await loadTaskDetail(selectedTaskID, quiet: true)
            }
        } catch {
            setIfChanged(\.lastError, error.localizedDescription)
        }

        do {
            let projects = try await client.projects()
            applyProjects(projects)
            if let selectedProjectID {
                await loadProjectDetail(selectedProjectID, quiet: true)
            }
        } catch {
            setIfChanged(\.lastError, error.localizedDescription)
        }

        do {
            let workTasks = try await client.workTasks()
            applyWorkTasks(workTasks)
            if let selectedWorkTaskID {
                await loadWorkTaskDetail(selectedWorkTaskID, quiet: true)
            }
        } catch {
            setIfChanged(\.lastError, error.localizedDescription)
        }

        if section == .reports || manual {
            await refreshReports(quiet: true)
        }

        if repos.isEmpty || forceRepos {
            await refreshRepos(force: forceRepos)
        } else {
            Task { await self.refreshRepos(force: false) }
        }

        if publicConfig == nil || forceRepos {
            if let config = try? await client.publicConfig() {
                setIfChanged(\.publicConfig, config)
                if repoRoots.isEmpty {
                    setIfChanged(\.repoRoots, config.repoRoots ?? [])
                }
            }
        }

        if section == .webhooks || manual || botWebhooks == nil {
            await refreshBotWebhooks(quiet: true)
        }
    }

    func refreshBotWebhooks(quiet: Bool = false) async {
        do {
            let payload = try await client.botWebhooks()
            setIfChanged(\.botWebhooks, payload)
            if webhookError != nil {
                webhookError = nil
            }
        } catch {
            if !quiet || section == .webhooks {
                webhookError = error.localizedDescription
            }
        }
    }

    func startAddBotWebhook() {
        webhookEditorMode = .createBot
        webhookEditorOwnerBot = ""
        webhookError = nil
        showWebhookEditor = true
    }

    func startEditBotWebhook(_ bot: BotWebhookEntry) {
        webhookEditorMode = .editBot
        webhookEditorOwnerBot = bot.ownerBot
        webhookError = nil
        showWebhookEditor = true
    }

    func startEditFallbackWebhook() {
        webhookEditorMode = .editFallback
        webhookEditorOwnerBot = ""
        webhookError = nil
        showWebhookEditor = true
    }

    func saveWebhookEditor(
        ownerBot: String,
        url: String,
        auth: String,
        clearAuth: Bool
    ) async -> Bool {
        webhookBusy = true
        defer { webhookBusy = false }
        let trimmedAuth = BotWebhookLogic.trimmed(auth)
        do {
            switch webhookEditorMode {
            case .createBot, .editBot:
                _ = try await client.upsertBotWebhook(
                    ownerBot: BotWebhookLogic.trimmed(ownerBot),
                    url: BotWebhookLogic.trimmed(url),
                    auth: trimmedAuth.isEmpty ? nil : trimmedAuth,
                    keepExistingAuth: webhookEditorMode == .editBot && trimmedAuth.isEmpty && !clearAuth,
                    clearAuth: clearAuth
                )
            case .editFallback:
                _ = try await client.updateFallbackWebhook(
                    url: BotWebhookLogic.trimmed(url),
                    auth: trimmedAuth.isEmpty ? nil : trimmedAuth,
                    keepExistingAuth: trimmedAuth.isEmpty && !clearAuth,
                    clearAuth: clearAuth
                )
            }
            showWebhookEditor = false
            await refreshBotWebhooks()
            return true
        } catch {
            webhookError = error.localizedDescription
            return false
        }
    }

    func deleteBotWebhook(_ bot: BotWebhookEntry) async {
        webhookBusy = true
        defer { webhookBusy = false }
        do {
            _ = try await client.deleteBotWebhook(ownerBot: bot.ownerBot)
            webhookPendingDelete = nil
            await refreshBotWebhooks()
        } catch {
            webhookError = error.localizedDescription
        }
    }

    func refreshRepos(force: Bool) async {
        do {
            let inventory = try await client.repos(refresh: force, query: "")
            applyRepos(inventory.repos)
            if let roots = inventory.repoRoots {
                setIfChanged(\.repoRoots, roots)
            }
            ensureSelections()
        } catch {
            if repos.isEmpty {
                setIfChanged(\.lastError, error.localizedDescription)
            }
        }
    }

    func loadTaskDetail(_ taskID: String, quiet: Bool = false) async {
        do {
            async let detailCall = client.task(id: taskID)
            async let logsCall = client.logs(id: taskID)
            async let eventsCall = client.events(id: taskID)
            let detail = try await detailCall
            let logs = try await logsCall
            let events = try await eventsCall
            guard selectedTaskID == taskID else { return }
            if selectedTaskDetail != detail {
                selectedTaskDetail = detail
            }
            applyLogs(logs, replacingTask: loadedDetailTaskID != taskID)
            let eventMerge = EventLogic.merge(existing: selectedEvents, incoming: events)
            if eventMerge.changed {
                selectedEvents = eventMerge.events
            }
            loadedDetailTaskID = taskID
        } catch {
            if !quiet {
                lastError = error.localizedDescription
            }
        }
    }

    func selectTask(_ taskID: String) {
        selectedTaskID = taskID
        section = .agentTasks
        Task { await loadTaskDetail(taskID) }
    }

    func selectProject(_ projectID: String) {
        selectedProjectID = projectID
        section = .projects
        Task { await loadProjectDetail(projectID) }
    }

    func openProjectTasks(_ projectID: String) {
        selectedProjectID = projectID
        workTaskFilter.projectId = projectID
        section = .workTasks
        if selectedWorkTaskID == nil {
            selectedWorkTaskID = filteredWorkTasks.first?.taskId
        }
        if let selectedWorkTaskID {
            Task { await loadWorkTaskDetail(selectedWorkTaskID) }
        }
    }

    func selectWorkTask(_ taskID: String) {
        selectedWorkTaskID = taskID
        section = .workTasks
        if workTaskViewMode == .kanban {
            kanbanShowsDetail = true
        }
        Task { await loadWorkTaskDetail(taskID) }
    }

    func openProjectRepo(_ repoRef: String) {
        let target = RepoMatchLogic.navigationTarget(repoRef: repoRef, in: repos)
        section = .repositories
        if let path = target.matchedPath {
            selectedRepoPath = path
            if !repoQuery.isEmpty {
                repoQuery = ""
            }
            repoSearchQuery = ""
        } else {
            selectedRepoPath = nil
            repoQuery = target.searchQuery
            repoSearchQuery = target.searchQuery
        }
    }

    func startNewWorkTask(in projectID: String) {
        selectedProjectID = projectID
        workTaskFilter.projectId = projectID
        newWorkTaskParentID = nil
        showNewWorkTaskSheet = true
    }

    func loadProjectDetail(_ projectID: String, quiet: Bool = false) async {
        do {
            let detail = try await client.project(id: projectID)
            guard selectedProjectID == projectID else { return }
            if selectedProjectDetail != detail {
                selectedProjectDetail = detail
            }
        } catch {
            if !quiet {
                lastError = error.localizedDescription
            }
        }
    }

    func loadWorkTaskDetail(_ taskID: String, quiet: Bool = false) async {
        do {
            async let detailCall = client.workTask(id: taskID)
            async let activityCall = client.workTaskActivity(id: taskID)
            let detail = try await detailCall
            let activity = try await activityCall
            guard selectedWorkTaskID == taskID else { return }
            if selectedWorkTaskDetail != detail {
                selectedWorkTaskDetail = detail
            }
            if selectedWorkTaskActivity != activity {
                selectedWorkTaskActivity = activity
            }
        } catch {
            if !quiet {
                lastError = error.localizedDescription
            }
        }
    }

    func refreshReports(quiet: Bool = false) async {
        do {
            async let overviewCall = client.reportsOverview()
            async let tasksCall = client.reportsTasks()
            async let agentsCall = client.reportsAgentTasks()
            let overview = try await overviewCall
            let tasksReport = try await tasksCall
            let agentReport = try await agentsCall
            setIfChanged(\.reportsOverview, overview)
            setIfChanged(\.reportsTasks, tasksReport)
            setIfChanged(\.reportsAgentTasks, agentReport)
        } catch {
            if !quiet {
                lastError = error.localizedDescription
            } else {
                setIfChanged(\.lastError, error.localizedDescription)
            }
        }
    }

    func exportReport() async {
        do {
            let export = try await client.reportsExport(period: reportPeriod.rawValue)
            exportedMarkdown = export.markdown
        } catch {
            lastError = error.localizedDescription
        }
    }

    func createProject(_ body: [String: Any]) async {
        do {
            let created = try await client.createProject(body)
            showNewProjectSheet = false
            selectedProjectID = created.projectId
            await refresh(forceRepos: false, manual: true)
        } catch {
            lastError = error.localizedDescription
        }
    }

    func updateSelectedProject(_ body: [String: Any]) async {
        guard let id = selectedProjectID else { return }
        do {
            _ = try await client.updateProject(id: id, body)
            showEditProjectSheet = false
            await refresh(forceRepos: false, manual: true)
        } catch {
            lastError = error.localizedDescription
        }
    }

    func archiveSelectedProject() async {
        await updateSelectedProject(["status": "archived"])
    }

    func createWorkTask(_ body: [String: Any]) async {
        do {
            let created = try await client.createWorkTask(body)
            showNewWorkTaskSheet = false
            newWorkTaskParentID = nil
            selectedWorkTaskID = created.taskId
            if workTaskViewMode == .kanban {
                kanbanShowsDetail = true
            }
            await refresh(forceRepos: false, manual: true)
        } catch {
            lastError = error.localizedDescription
        }
    }

    func updateSelectedWorkTask(_ body: [String: Any]) async {
        guard let id = selectedWorkTaskID else { return }
        do {
            _ = try await client.updateWorkTask(id: id, body)
            showEditWorkTaskSheet = false
            await refresh(forceRepos: false, manual: true)
        } catch {
            lastError = error.localizedDescription
        }
    }

    func updateWorkTask(id: String, _ body: [String: Any]) async {
        do {
            _ = try await client.updateWorkTask(id: id, body)
            await refresh(forceRepos: false, manual: true)
        } catch {
            lastError = error.localizedDescription
        }
    }

    func cancelSelectedWorkTask() async {
        await updateSelectedWorkTask(["status": WorkTaskStatus.cancelled.rawValue])
    }

    func addNoteToSelectedWorkTask() async {
        guard let id = selectedWorkTaskID else { return }
        let note = workTaskNoteDraft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !note.isEmpty else { return }
        do {
            _ = try await client.addWorkTaskNote(id: id, note: note)
            workTaskNoteDraft = ""
            await loadWorkTaskDetail(id)
        } catch {
            lastError = error.localizedDescription
        }
    }

    func dispatchSelectedWorkTask(_ body: [String: Any]) async {
        guard let id = selectedWorkTaskID else { return }
        do {
            let result = try await client.dispatchWorkTask(id: id, body: body)
            showDispatchSheet = false
            await refresh(forceRepos: false, manual: true)
            selectTask(result.taskId)
        } catch {
            lastError = error.localizedDescription
        }
    }

    func linkAgentTaskToSelectedWorkTask() async {
        guard let workID = selectedWorkTaskID else { return }
        let agentID = linkAgentTaskID.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !agentID.isEmpty else { return }
        do {
            _ = try await client.linkAgentTask(workTaskId: workID, agentTaskId: agentID)
            linkAgentTaskID = ""
            await refresh(forceRepos: false, manual: true)
        } catch {
            lastError = error.localizedDescription
        }
    }

    func unlinkAgentTask(_ agentTaskID: String) async {
        guard let workID = selectedWorkTaskID else { return }
        do {
            _ = try await client.unlinkAgentTask(workTaskId: workID, agentTaskId: agentTaskID)
            await refresh(forceRepos: false, manual: true)
        } catch {
            lastError = error.localizedDescription
        }
    }

    func toggleSubtask(_ task: WorkTask) async {
        let next = task.status == WorkTaskStatus.done.rawValue ? WorkTaskStatus.todo.rawValue : WorkTaskStatus.done.rawValue
        await updateWorkTask(id: task.taskId, ["status": next])
    }

    func stopSelectedTask() async {
        guard let id = selectedTaskID else { return }
        do {
            _ = try await client.stop(id: id)
            await refresh(forceRepos: false, manual: true)
        } catch {
            lastError = error.localizedDescription
        }
    }

    func replySelected(action: String, answer: String = "") async {
        guard let id = selectedTaskID else { return }
        do {
            _ = try await client.reply(id: id, action: action, answer: answer)
            replyDraft = ""
            await refresh(forceRepos: false, manual: true)
        } catch {
            lastError = error.localizedDescription
        }
    }

    func resumeSelected() async {
        guard let id = selectedTaskID else { return }
        let prompt = resumeDraft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !prompt.isEmpty else { return }
        isResuming = true
        defer { isResuming = false }
        do {
            _ = try await client.resume(id: id, prompt: prompt)
            resumeDraft = ""
            showResumeSheet = false
            await refresh(forceRepos: false, manual: true)
        } catch {
            lastError = error.localizedDescription
        }
    }

    func refreshInstalledTerminals() {
        installedTerminals = Set(TerminalApp.allCases.filter { TerminalLauncher.isInstalled($0) })
        if preferredTerminal != .terminal && !installedTerminals.contains(preferredTerminal) {
            preferredTerminal = TerminalLaunch.resolvePreferred(
                stored: preferredTerminal.rawValue,
                isInstalled: { installedTerminals.contains($0) }
            )
        }
    }

    func isTerminalInstalled(_ app: TerminalApp) -> Bool {
        app == .terminal || installedTerminals.contains(app)
    }

    func refreshLaunchdState() {
        launchdStatus = LaunchdController.status()
        do {
            launchAtLogin = try LaunchdController.readRunAtLoad()
        } catch {
            if case LaunchdSupportError.missingPlist = error {
                launchAtLogin = false
            }
        }
    }

    func startServer() async {
        await runServerAction("Started") { try LaunchdController.start() }
    }

    func stopServer() async {
        await runServerAction("Stopped") { try LaunchdController.stop() }
    }

    func restartServer() async {
        await runServerAction("Restarted") { try LaunchdController.restart() }
    }

    func setLaunchAtLogin(_ enabled: Bool) {
        do {
            try LaunchdController.writeRunAtLoad(enabled)
            launchAtLogin = enabled
            serverActionError = nil
            serverActionMessage = enabled ? "Launch at Login enabled" : "Launch at Login disabled"
        } catch {
            serverActionError = error.localizedDescription
            refreshLaunchdState()
        }
    }

    private func runServerAction(_ success: String, _ work: () throws -> Void) async {
        isServerBusy = true
        serverActionError = nil
        defer { isServerBusy = false }
        do {
            try work()
            try? await Task.sleep(nanoseconds: 600_000_000)
            refreshLaunchdState()
            await refresh(forceRepos: false, manual: true)
            serverActionMessage = success
        } catch {
            refreshLaunchdState()
            serverActionError = error.localizedDescription
        }
    }

    func removeWorktree(repo: RepoItem, worktree: WorktreeItem, force: Bool) async {
        do {
            _ = try await client.removeWorktree(repoPath: repo.path, worktreePath: worktree.path, force: force)
            await refresh(forceRepos: true, manual: true)
        } catch {
            lastError = error.localizedDescription
        }
    }

    func prune(repo: RepoItem) async {
        do {
            _ = try await client.pruneWorktrees(repoPath: repo.path)
            await refresh(forceRepos: true, manual: true)
        } catch {
            lastError = error.localizedDescription
        }
    }

    private func applyHealth(_ health: HealthResponse) {
        setIfChanged(\.health, health)
    }

    private func applyTasks(_ tasks: [TaskItem]) {
        if self.tasks != tasks {
            self.tasks = tasks
        }
    }

    private func applyProjects(_ projects: [ProjectItem]) {
        if self.projects != projects {
            self.projects = projects
        }
    }

    private func applyWorkTasks(_ workTasks: [WorkTask]) {
        if self.workTasks != workTasks {
            self.workTasks = workTasks
        }
    }

    private func applyRepos(_ repos: [RepoItem]) {
        if self.repos != repos {
            self.repos = repos
        }
    }

    private func applyLogs(_ incoming: [String], replacingTask: Bool) {
        if replacingTask {
            if selectedLogs != incoming {
                selectedLogs = incoming
            }
            logsAppended = !incoming.isEmpty
            logRevision += 1
            return
        }
        let merged = LogLogic.merge(existing: selectedLogs, incoming: incoming)
        guard merged.changed else { return }
        selectedLogs = merged.lines
        logsAppended = merged.appended
        logRevision += 1
    }

    private func ensureSelections() {
        if let selectedTaskID, tasks.contains(where: { $0.taskId == selectedTaskID }) == false {
            self.selectedTaskID = filteredTasks.first?.taskId ?? tasks.first?.taskId
            loadedDetailTaskID = nil
        } else if selectedTaskID == nil {
            selectedTaskID = filteredTasks.first?.taskId ?? tasks.first?.taskId
        }
        let visibleRepos = groupedRepos.flatMap(\.repos)
        if visibleRepos.isEmpty {
            if !repoSearchQuery.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                selectedRepoPath = nil
            } else if let selectedRepoPath, repos.contains(where: { $0.path == selectedRepoPath }) == false {
                self.selectedRepoPath = repos.first?.path
            } else if selectedRepoPath == nil {
                selectedRepoPath = repos.first?.path
            }
        } else if let selectedRepoPath, visibleRepos.contains(where: { $0.path == selectedRepoPath }) == false {
            self.selectedRepoPath = visibleRepos.first?.path
        } else if selectedRepoPath == nil {
            selectedRepoPath = visibleRepos.first?.path
        }
        if let selectedProjectID, projects.contains(where: { $0.projectId == selectedProjectID }) == false {
            self.selectedProjectID = projects.first?.projectId
            selectedProjectDetail = nil
        } else if selectedProjectID == nil {
            selectedProjectID = projects.first?.projectId
        }
        if let selectedWorkTaskID, workTasks.contains(where: { $0.taskId == selectedWorkTaskID }) == false {
            self.selectedWorkTaskID = filteredWorkTasks.first?.taskId ?? workTasks.first?.taskId
            selectedWorkTaskDetail = nil
        } else if selectedWorkTaskID == nil {
            selectedWorkTaskID = filteredWorkTasks.first?.taskId ?? workTasks.first?.taskId
        }
    }

    private func scheduleRepoSearch() {
        searchTask?.cancel()
        let query = repoQuery
        searchTask = Task { [weak self] in
            try? await Task.sleep(nanoseconds: 160_000_000)
            guard let self, !Task.isCancelled else { return }
            if self.repoSearchQuery != query {
                self.repoSearchQuery = query
            }
        }
    }

    private func setIfChanged<T: Equatable>(_ keyPath: ReferenceWritableKeyPath<AppModel, T>, _ value: T) {
        if self[keyPath: keyPath] != value {
            self[keyPath: keyPath] = value
        }
    }

    private func setIfChanged<T: Equatable>(_ keyPath: ReferenceWritableKeyPath<AppModel, T?>, _ value: T?) {
        if self[keyPath: keyPath] != value {
            self[keyPath: keyPath] = value
        }
    }

    private func notifyTransitions(for tasks: [TaskItem]) {
        guard !previousStatuses.isEmpty else { return }
        let transitions = TaskLogic.newlyNotifiableTransitions(previous: previousStatuses, current: tasks)
        for item in transitions {
            notifier.post(transition: item)
        }
    }
}

enum WebhookEditorMode: String, Identifiable {
    case createBot
    case editBot
    case editFallback

    var id: String { rawValue }
}

enum WorkspaceActions {
    static func copy(_ text: String) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(text, forType: .string)
    }

    static func openFinder(_ path: String) {
        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)])
    }

    static func openBrowser(_ raw: String) {
        guard let url = LinkLogic.resolveBrowserURL(raw) else { return }
        NSWorkspace.shared.open(url)
    }

    static func openTerminal(at path: String) {
        TerminalLauncher.openDirectory(path)
    }

    static func attachTask(_ task: TaskItem) {
        TerminalLauncher.runCommand(task.attachCommand, cwd: task.worktreePath ?? task.repoPath)
    }

    static func openCursor(_ path: String) {
        openApplication(named: "Cursor", path: path)
    }

    static func openIDEA(_ path: String) {
        if let app = TerminalLauncher.firstExistingApp(IntelliJLocator.candidateAppPaths(home: NSHomeDirectory())) {
            openApplication(at: app, path: path)
            return
        }
        if let toolboxApp = TerminalLauncher.findToolboxIDEA() {
            openApplication(at: toolboxApp, path: path)
            return
        }
        for cli in IntelliJLocator.cliNames {
            if let binary = TerminalLauncher.which(cli) {
                let process = Process()
                process.executableURL = URL(fileURLWithPath: binary)
                process.arguments = [path]
                if (try? process.run()) != nil {
                    return
                }
            }
        }
        openApplication(named: "IntelliJ IDEA", path: path)
    }

    private static func openApplication(named name: String, path: String) {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/open")
        process.arguments = ["-a", name, path]
        do {
            try process.run()
        } catch {
            let fallback = Process()
            fallback.executableURL = URL(fileURLWithPath: "/usr/bin/open")
            fallback.arguments = [path]
            try? fallback.run()
        }
    }

    private static func openApplication(at appPath: String, path: String) {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/open")
        process.arguments = ["-a", appPath, path]
        try? process.run()
    }
}
