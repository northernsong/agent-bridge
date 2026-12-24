import SwiftUI
import AgentBridgeKit

struct WorkTaskListColumn: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            WorkTaskChrome(compact: true)
            if model.filteredWorkTasks.isEmpty {
                ContentUnavailableView(
                    "No Tasks",
                    systemImage: "checklist",
                    description: Text("Create a work task or adjust the filters.")
                )
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ScrollView {
                    LazyVStack(spacing: 8) {
                        ForEach(model.filteredWorkTasks) { task in
                            Button {
                                model.selectedWorkTaskID = task.taskId
                            } label: {
                                WorkTaskRow(task: task, selected: model.selectedWorkTaskID == task.taskId)
                            }
                            .buttonStyle(.plain)
                        }
                    }
                    .padding(12)
                }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(BridgeTheme.canvas)
        .navigationTitle("Tasks")
    }
}

struct WorkTaskKanbanWorkspace: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            WorkTaskChrome(compact: false)
            HStack(alignment: .top, spacing: 0) {
                kanbanBoard
                if model.kanbanShowsDetail {
                    Divider()
                    VStack(spacing: 0) {
                        HStack {
                            Text("Task Detail")
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(.secondary)
                            Spacer()
                            Button {
                                model.kanbanShowsDetail = false
                            } label: {
                                Image(systemName: "xmark")
                            }
                            .buttonStyle(.borderless)
                            .help("Close detail")
                        }
                        .padding(.horizontal, 12)
                        .padding(.vertical, 8)
                        Divider()
                        WorkTaskDetailView()
                    }
                    .frame(minWidth: 400, idealWidth: 460, maxWidth: 540)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(BridgeTheme.canvas)
        .navigationTitle("Tasks")
    }

    private var kanbanBoard: some View {
        ScrollView([.horizontal, .vertical]) {
            HStack(alignment: .top, spacing: 10) {
                ForEach(model.kanbanColumns) { column in
                    KanbanColumnView(column: column)
                }
            }
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .topLeading)
        }
        .scrollIndicators(.visible)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }
}

struct KanbanColumnView: View {
    @EnvironmentObject private var model: AppModel
    let column: KanbanColumn

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                Circle()
                    .fill(BridgeTheme.statusColor(column.status.rawValue))
                    .frame(width: 8, height: 8)
                Text(column.status.label)
                    .font(.caption.weight(.semibold))
                Spacer()
                CountCapsule(count: column.tasks.count)
            }
            .padding(.horizontal, 4)
            if column.tasks.isEmpty {
                Text("No tasks")
                    .font(.caption)
                    .foregroundStyle(.tertiary)
                    .frame(maxWidth: .infinity, minHeight: 56)
            } else {
                ForEach(column.tasks) { task in
                    Button {
                        model.selectedWorkTaskID = task.taskId
                        model.kanbanShowsDetail = true
                    } label: {
                        KanbanTaskCard(task: task, selected: model.selectedWorkTaskID == task.taskId)
                    }
                    .buttonStyle(.plain)
                }
            }
        }
        .padding(10)
        .frame(width: 196, alignment: .top)
        .background(BridgeTheme.subtleFill, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .strokeBorder(BridgeTheme.hairline, lineWidth: 1)
        )
    }
}

struct KanbanTaskCard: View {
    @EnvironmentObject private var model: AppModel
    let task: WorkTask
    let selected: Bool
    @State private var hovering = false

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
                IDBadge(text: task.taskId)
                Circle()
                    .fill(BridgeTheme.priorityColor(task.priority))
                    .frame(width: 7, height: 7)
                Spacer()
                PriorityPill(priority: task.priority)
            }
            Text(task.title)
                .font(.callout.weight(.semibold))
                .lineLimit(2)
                .multilineTextAlignment(.leading)
            HStack(spacing: 6) {
                if let project = projectName {
                    metaChip(project, symbol: "folder")
                }
                if let assignee = task.assignee, !assignee.isEmpty {
                    metaChip(assignee, symbol: "person")
                }
            }
            HStack(spacing: 6) {
                if linkCount > 0 {
                    metaChip("\(linkCount)", symbol: "link")
                }
                if agentCount > 0 {
                    metaChip("\(agentCount)", symbol: "bolt.horizontal")
                }
                Spacer()
                if let due = task.dueAt, !due.isEmpty {
                    Text(due)
                        .font(.caption2.monospacedDigit())
                        .foregroundStyle(.tertiary)
                }
            }
        }
        .padding(12)
        .background(SelectableRowBackground(selected: selected, hovering: hovering))
        .offset(y: hovering ? -1 : 0)
        .onHover { hovering = $0 }
        .animation(.easeOut(duration: 0.12), value: hovering)
    }

    private var projectName: String? {
        guard let projectID = task.projectId, !projectID.isEmpty else { return nil }
        return model.projects.first { $0.projectId == projectID }?.name ?? projectID
    }

    private var linkCount: Int { task.links?.count ?? 0 }
    private var agentCount: Int {
        task.agentTasks?.count ?? model.tasks.filter { $0.workTaskId == task.taskId }.count
    }

    private func metaChip(_ text: String, symbol: String) -> some View {
        HStack(spacing: 4) {
            Image(systemName: symbol)
            Text(text)
                .lineLimit(1)
        }
        .font(.caption2)
        .foregroundStyle(.secondary)
        .padding(.horizontal, 6)
        .padding(.vertical, 3)
        .background(Color.primary.opacity(0.05), in: Capsule())
    }
}

struct WorkTaskChrome: View {
    @EnvironmentObject private var model: AppModel
    var compact: Bool = false

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 10) {
                Picker("View", selection: $model.workTaskViewMode) {
                    ForEach(WorkTaskViewMode.allCases) { mode in
                        Text(mode.title).tag(mode)
                    }
                }
                .pickerStyle(.segmented)
                .frame(width: 156)
                if !compact {
                    SearchField(placeholder: "Search tasks", text: $model.workTaskFilter.query)
                }
                Spacer(minLength: 8)
                Button {
                    model.newWorkTaskParentID = nil
                    model.showNewWorkTaskSheet = true
                } label: {
                    Label("New Task", systemImage: "plus")
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.regular)
            }
            if compact {
                SearchField(placeholder: "Search tasks", text: $model.workTaskFilter.query)
            }
            if compact {
                HStack(spacing: 8) {
                    projectFilter
                    statusFilter
                    Spacer(minLength: 0)
                }
                HStack(spacing: 8) {
                    priorityFilter
                    sourceFilter
                    Spacer(minLength: 0)
                }
            } else {
                HStack(spacing: 8) {
                    projectFilter
                    statusFilter
                    priorityFilter
                    sourceFilter
                    Spacer(minLength: 8)
                    Toggle("Subtasks", isOn: $model.workTaskFilter.includeSubtasks)
                    Toggle("Cancelled", isOn: showCancelledBinding)
                }
            }
            if compact {
                HStack(spacing: 12) {
                    Toggle("Subtasks", isOn: $model.workTaskFilter.includeSubtasks)
                    Toggle("Cancelled", isOn: showCancelledBinding)
                    Spacer(minLength: 0)
                }
            }
        }
        .toggleStyle(.checkbox)
        .font(.caption)
        .padding(.horizontal, 12)
        .padding(.vertical, 12)
        .frame(maxWidth: .infinity, alignment: .topLeading)
        .background(BridgeTheme.canvas)
    }

    private var showCancelledBinding: Binding<Bool> {
        Binding(
            get: { model.showCancelledKanban },
            set: { value in
                model.showCancelledKanban = value
                model.workTaskFilter.includeCancelled = value
            }
        )
    }

    private var projectFilter: some View {
        FilterMenu(title: projectFilterTitle) {
            Button("All projects") { model.workTaskFilter.projectId = "" }
            Button("Unassigned") { model.workTaskFilter.projectId = "__unassigned__" }
            Divider()
            ForEach(model.projects) { project in
                Button(project.name) { model.workTaskFilter.projectId = project.projectId }
            }
        }
    }

    private var statusFilter: some View {
        FilterMenu(title: statusFilterTitle) {
            Button("All statuses") { model.workTaskFilter.status = "" }
            Divider()
            ForEach(WorkTaskStatus.allCases) { status in
                Button(status.label) { model.workTaskFilter.status = status.rawValue }
            }
        }
    }

    private var priorityFilter: some View {
        FilterMenu(title: priorityFilterTitle) {
            Button("All priorities") { model.workTaskFilter.priority = "" }
            Divider()
            ForEach(WorkTaskPriority.allCases) { priority in
                Button(priority.label) { model.workTaskFilter.priority = priority.rawValue }
            }
        }
    }

    private var sourceFilter: some View {
        FilterMenu(title: sourceFilterTitle) {
            Button("All sources") { model.workTaskFilter.sourceKind = "" }
            Divider()
            ForEach(model.workTaskSourceKinds, id: \.self) { source in
                Button(source) { model.workTaskFilter.sourceKind = source }
            }
        }
    }

    private var projectFilterTitle: String {
        if model.workTaskFilter.projectId.isEmpty { return "Project" }
        if model.workTaskFilter.projectId == "__unassigned__" { return "Unassigned" }
        return model.projects.first { $0.projectId == model.workTaskFilter.projectId }?.name ?? "Project"
    }

    private var statusFilterTitle: String {
        WorkTaskStatus(rawValue: model.workTaskFilter.status)?.label ?? "Status"
    }

    private var priorityFilterTitle: String {
        WorkTaskPriority(rawValue: model.workTaskFilter.priority)?.label ?? "Priority"
    }

    private var sourceFilterTitle: String {
        model.workTaskFilter.sourceKind.isEmpty ? "Source" : model.workTaskFilter.sourceKind
    }
}

struct WorkTaskRow: View {
    let task: WorkTask
    let selected: Bool

    var body: some View {
        HoverRow(selected: selected) {
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    IDBadge(text: task.taskId)
                    Spacer()
                    StatusPill(status: task.status)
                }
                Text(task.title)
                    .font(.body.weight(.medium))
                    .lineLimit(2)
                HStack(spacing: 8) {
                    PriorityPill(priority: task.priority)
                    if let assignee = task.assignee, !assignee.isEmpty {
                        Text(assignee)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    if task.isSubtask {
                        Text("Subtask")
                            .font(.caption2)
                            .foregroundStyle(.tertiary)
                    }
                    Spacer()
                    if let due = task.dueAt, !due.isEmpty {
                        Text(due)
                            .font(.caption2.monospacedDigit())
                            .foregroundStyle(.tertiary)
                    }
                }
            }
        }
    }
}

struct WorkTaskDetailView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        if let task = model.selectedWorkTask {
            VStack(alignment: .leading, spacing: 0) {
                header(task)
                Divider()
                ScrollView {
                    VStack(alignment: .leading, spacing: 12) {
                        metadataCard(task)
                        descriptionCard(task)
                        subtasksCard(task)
                        relatedCard(task)
                        linksCard(task)
                        agentTasksCard(task)
                        activityCard
                    }
                    .padding(16)
                }
            }
            .background(BridgeTheme.canvas)
        } else {
            ContentUnavailableView("No Task Selected", systemImage: "checklist", description: Text("Choose a task from the list or board."))
        }
    }

    private func header(_ task: WorkTask) -> some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .top, spacing: 12) {
                titleBlock(task)
                Spacer(minLength: 8)
                headerControls(task)
            }
            VStack(alignment: .leading, spacing: 10) {
                titleBlock(task)
                headerControls(task)
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 14)
    }

    private func titleBlock(_ task: WorkTask) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(task.title)
                .font(.title2.weight(.semibold))
                .lineLimit(2)
            HStack(spacing: 8) {
                StatusPill(status: task.status)
                PriorityPill(priority: task.priority)
                IDBadge(text: task.taskId)
            }
        }
    }

    private func headerControls(_ task: WorkTask) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Picker("Status", selection: statusBinding(task)) {
                    ForEach(WorkTaskStatus.allCases) { status in
                        Text(status.label).tag(status.rawValue)
                    }
                }
                .frame(minWidth: 130)
                Picker("Priority", selection: priorityBinding(task)) {
                    ForEach(WorkTaskPriority.allCases) { priority in
                        Text(priority.label).tag(priority.rawValue)
                    }
                }
                .frame(minWidth: 110)
            }
            HStack {
                Button("Dispatch to Agent") {
                    model.showDispatchSheet = true
                }
                .buttonStyle(.borderedProminent)
                Button("Edit") { model.showEditWorkTaskSheet = true }
                Button("Cancel Task", role: .destructive) {
                    Task { await model.cancelSelectedWorkTask() }
                }
            }
        }
    }

    private func statusBinding(_ task: WorkTask) -> Binding<String> {
        Binding(
            get: { task.status },
            set: { newValue in
                Task { await model.updateWorkTask(id: task.taskId, ["status": newValue]) }
            }
        )
    }

    private func priorityBinding(_ task: WorkTask) -> Binding<String> {
        Binding(
            get: { task.priority },
            set: { newValue in
                Task { await model.updateWorkTask(id: task.taskId, ["priority": newValue]) }
            }
        )
    }

    private func metadataCard(_ task: WorkTask) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 8) {
                SectionHeader(title: "Details")
                MetaRow(title: "Project", value: projectName(task.projectId))
                MetaRow(title: "Assignee", value: task.assignee)
                MetaRow(title: "Due", value: task.dueAt)
                MetaRow(title: "Source", value: [task.sourceKind, task.source].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · "))
                MetaRow(title: "Parent", value: task.parentTaskId)
                MetaRow(title: "Created", value: DateParsing.clockTime(task.createdAt))
                MetaRow(title: "Updated", value: DateParsing.clockTime(task.updatedAt))
                if let labels = task.labels, !labels.isEmpty {
                    MetaRow(title: "Labels", value: labels.joined(separator: ", "))
                }
                if let reason = task.blockedReason, !reason.isEmpty {
                    MetaRow(title: "Blocked", value: reason)
                }
            }
        }
    }

    private func descriptionCard(_ task: WorkTask) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 8) {
                SectionHeader(title: "Description")
                Text((task.description?.isEmpty == false ? task.description! : "No description."))
                    .foregroundStyle(task.description?.isEmpty == false ? Color.primary : Color.secondary)
                    .textSelection(.enabled)
            }
        }
    }

    private func subtasksCard(_ task: WorkTask) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 8) {
                SectionHeader(
                    title: "Subtasks",
                    accessory: AnyView(
                        Button("Add Subtask") {
                            model.newWorkTaskParentID = task.taskId
                            model.showNewWorkTaskSheet = true
                        }
                        .controlSize(.small)
                        .disabled(task.isSubtask)
                    )
                )
                let subtasks = task.subtasks ?? model.workTasks.filter { $0.parentTaskId == task.taskId }
                if subtasks.isEmpty {
                    EmptyHint(text: "No subtasks.")
                } else {
                    ForEach(subtasks) { subtask in
                        HStack(spacing: 8) {
                            Button {
                                Task { await model.toggleSubtask(subtask) }
                            } label: {
                                Image(systemName: subtask.status == WorkTaskStatus.done.rawValue ? "checkmark.circle.fill" : "circle")
                                    .foregroundStyle(subtask.status == WorkTaskStatus.done.rawValue ? Color.green : Color.secondary)
                            }
                            .buttonStyle(.plain)
                            Button {
                                model.selectWorkTask(subtask.taskId)
                            } label: {
                                HStack {
                                    IDBadge(text: subtask.taskId)
                                    Text(subtask.title)
                                        .strikethrough(subtask.status == WorkTaskStatus.done.rawValue)
                                        .lineLimit(1)
                                }
                            }
                            .buttonStyle(.plain)
                            Spacer()
                            StatusPill(status: subtask.status)
                        }
                        if let links = subtask.links, !links.isEmpty {
                            BrowserLinkList(links: links)
                                .padding(.leading, 22)
                        }
                    }
                }
            }
        }
    }

    private func relatedCard(_ task: WorkTask) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 8) {
                SectionHeader(title: "Related Tasks")
                let ids = WorkTaskLogic.relatedTaskIDs(for: task)
                if ids.isEmpty {
                    EmptyHint(text: "No related tasks.")
                } else {
                    ForEach(ids, id: \.self) { relatedID in
                        Button {
                            model.selectWorkTask(relatedID)
                        } label: {
                            IDBadge(text: relatedID)
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
        }
    }

    private func linksCard(_ task: WorkTask) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(title: "Links")
                BrowserLinkList(links: task.links ?? [])
            }
        }
    }

    private func agentTasksCard(_ task: WorkTask) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(
                    title: "Linked Agent Tasks",
                    accessory: AnyView(
                        Button("Dispatch to Agent") {
                            model.showDispatchSheet = true
                        }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.small)
                    )
                )
                let linked = task.agentTasks ?? model.tasks.filter { $0.workTaskId == task.taskId }
                if linked.isEmpty {
                    EmptyHint(text: "No agent tasks linked.")
                } else {
                    ForEach(linked) { agent in
                        HStack(spacing: 8) {
                            Button {
                                model.selectTask(agent.taskId)
                            } label: {
                                VStack(alignment: .leading, spacing: 3) {
                                    Text(agent.purpose?.isEmpty == false ? agent.purpose! : agent.taskId)
                                        .lineLimit(1)
                                    IDBadge(text: agent.taskId)
                                }
                            }
                            .buttonStyle(.plain)
                            Spacer()
                            StatusPill(status: agent.status)
                            Button("Unlink") {
                                Task { await model.unlinkAgentTask(agent.taskId) }
                            }
                            .controlSize(.small)
                        }
                        .padding(.vertical, 4)
                    }
                }
                HStack {
                    TextField("Agent task id", text: $model.linkAgentTaskID)
                        .textFieldStyle(.roundedBorder)
                    Button("Link") {
                        Task { await model.linkAgentTaskToSelectedWorkTask() }
                    }
                    .disabled(model.linkAgentTaskID.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }
        }
    }

    private var activityCard: some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(title: "Activity")
                let items = model.selectedWorkTaskActivity.isEmpty ? (model.selectedWorkTask?.activity ?? []) : model.selectedWorkTaskActivity
                if items.isEmpty {
                    EmptyHint(text: "No activity yet.")
                } else {
                    ForEach(items) { item in
                        HStack(alignment: .top, spacing: 12) {
                            Circle()
                                .fill(Color.accentColor.opacity(0.7))
                                .frame(width: 7, height: 7)
                                .padding(.top, 5)
                            VStack(alignment: .leading, spacing: 2) {
                                HStack {
                                    Text(item.event)
                                        .font(.subheadline.weight(.semibold))
                                    Spacer()
                                    Text(DateParsing.clockTime(item.createdAt))
                                        .font(.caption.monospacedDigit())
                                        .foregroundStyle(.secondary)
                                        .lineLimit(1)
                                }
                                if let detail = item.detail, !detail.isEmpty {
                                    Text(detail)
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                }
                            }
                        }
                    }
                }
                HStack {
                    TextField("Add a note", text: $model.workTaskNoteDraft)
                        .textFieldStyle(.roundedBorder)
                    Button("Add Note") {
                        Task { await model.addNoteToSelectedWorkTask() }
                    }
                    .disabled(model.workTaskNoteDraft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }
        }
    }

    private func projectName(_ projectID: String?) -> String? {
        guard let projectID, !projectID.isEmpty else { return "Unassigned" }
        return model.projects.first { $0.projectId == projectID }?.name ?? projectID
    }
}

enum WorkTaskEditorMode {
    case create
    case edit
}

struct WorkTaskEditorSheet: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss
    let mode: WorkTaskEditorMode

    @State private var title = ""
    @State private var projectId = ""
    @State private var status = WorkTaskStatus.todo.rawValue
    @State private var priority = WorkTaskPriority.normal.rawValue
    @State private var assignee = ""
    @State private var dueAt = ""
    @State private var description = ""
    @State private var parentTaskId = ""
    @State private var linkURL = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text(mode == .create ? "New Task" : "Edit Task")
                .font(.title2.weight(.semibold))
            Form {
                TextField("Title", text: $title)
                Picker("Project", selection: $projectId) {
                    Text("Unassigned").tag("")
                    ForEach(model.projects) { project in
                        Text(project.name).tag(project.projectId)
                    }
                }
                Picker("Status", selection: $status) {
                    ForEach(WorkTaskStatus.allCases) { item in
                        Text(item.label).tag(item.rawValue)
                    }
                }
                Picker("Priority", selection: $priority) {
                    ForEach(WorkTaskPriority.allCases) { item in
                        Text(item.label).tag(item.rawValue)
                    }
                }
                TextField("Assignee", text: $assignee)
                TextField("Due (YYYY-MM-DD)", text: $dueAt)
                Picker("Parent task", selection: $parentTaskId) {
                    Text("None").tag("")
                    ForEach(model.workTasks.filter { !$0.isSubtask && $0.taskId != model.selectedWorkTaskID }) { task in
                        Text("\(task.taskId) \(task.title)").tag(task.taskId)
                    }
                }
                TextField("Link URL", text: $linkURL)
                TextField("Description", text: $description, axis: .vertical)
                    .lineLimit(3...8)
            }
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }
                    .keyboardShortcut(.cancelAction)
                Button(mode == .create ? "Create" : "Save") {
                    Task { await save() }
                }
                .buttonStyle(.borderedProminent)
                .disabled(title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
        }
        .padding(20)
        .frame(width: 520)
        .onAppear(perform: populate)
    }

    private func populate() {
        if mode == .create {
            projectId = model.workTaskFilter.projectId == "__unassigned__" ? "" : model.workTaskFilter.projectId
            parentTaskId = model.newWorkTaskParentID ?? ""
            if let parentID = model.newWorkTaskParentID,
               let parent = model.workTasks.first(where: { $0.taskId == parentID }) {
                projectId = parent.projectId ?? projectId
            }
            return
        }
        guard let task = model.selectedWorkTask else { return }
        title = task.title
        projectId = task.projectId ?? ""
        status = task.status
        priority = task.priority
        assignee = task.assignee ?? ""
        dueAt = task.dueAt ?? ""
        description = task.description ?? ""
        parentTaskId = task.parentTaskId ?? ""
        linkURL = task.links?.first?.url ?? ""
    }

    private func save() async {
        var body: [String: Any] = [
            "title": title.trimmingCharacters(in: .whitespacesAndNewlines),
            "status": status,
            "priority": priority,
            "assignee": assignee,
            "due_at": dueAt,
            "description": description,
            "project_id": projectId,
            "parent_task_id": parentTaskId,
        ]
        let trimmedLink = linkURL.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmedLink.isEmpty {
            body["links"] = [["kind": "other", "title": trimmedLink, "url": trimmedLink]]
        }
        if mode == .create {
            await model.createWorkTask(body)
        } else {
            await model.updateSelectedWorkTask(body)
        }
        dismiss()
    }
}

struct DispatchWorkTaskSheet: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss

    @State private var repoPath = ""
    @State private var cli = "codex"
    @State private var modelName = ""
    @State private var prompt = ""
    @State private var worktree = "new"
    @State private var ownerBot = "macos-app"
    @State private var isDispatching = false

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Dispatch to Agent")
                .font(.title2.weight(.semibold))
            Text(model.selectedWorkTask?.title ?? "")
                .foregroundStyle(.secondary)
            Form {
                Picker("Repository", selection: $repoPath) {
                    Text("Choose a repository").tag("")
                    ForEach(model.repos) { repo in
                        Text(repo.name).tag(repo.path)
                    }
                }
                TextField("Or repo / cwd path", text: $repoPath)
                Picker("Agent", selection: $cli) {
                    Text("Codex").tag("codex")
                    Text("Claude").tag("claude")
                    Text("Grok").tag("grok")
                }
                TextField("Model (optional)", text: $modelName)
                Picker("Worktree", selection: $worktree) {
                    Text("New worktree").tag("new")
                    Text("Use repo directory").tag("none")
                }
                TextField("Owner bot", text: $ownerBot)
                TextEditor(text: $prompt)
                    .font(.body)
                    .frame(minHeight: 140)
            }
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }
                    .keyboardShortcut(.cancelAction)
                Button(isDispatching ? "Dispatching…" : "Dispatch") {
                    Task { await dispatch() }
                }
                .buttonStyle(.borderedProminent)
                .disabled(isDispatching || repoPath.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || prompt.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
        }
        .padding(20)
        .frame(width: 560)
        .onAppear(perform: populate)
    }

    private func populate() {
        if let task = model.selectedWorkTask {
            prompt = WorkTaskLogic.defaultDispatchPrompt(for: task)
            if let project = model.projects.first(where: { $0.projectId == task.projectId }),
               let repoName = project.repos?.first,
               let match = RepoMatchLogic.match(repoRef: repoName, in: model.repos) {
                repoPath = match.path
            }
        }
        if repoPath.isEmpty {
            repoPath = model.repos.first?.path ?? ""
        }
        switch cli {
        case "claude": modelName = model.publicConfig?.claudeModel ?? ""
        case "grok": modelName = model.publicConfig?.grokModel ?? ""
        default: modelName = model.publicConfig?.codexModel ?? ""
        }
    }

    private func dispatch() async {
        isDispatching = true
        defer { isDispatching = false }
        var body: [String: Any] = [
            "owner_bot": ownerBot.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? "macos-app" : ownerBot,
            "repo": repoPath.trimmingCharacters(in: .whitespacesAndNewlines),
            "prompt": prompt,
            "cli": cli,
            "worktree": worktree,
            "purpose": model.selectedWorkTask?.title ?? "",
        ]
        let trimmedModel = modelName.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmedModel.isEmpty {
            body["model"] = trimmedModel
        }
        await model.dispatchSelectedWorkTask(body)
        dismiss()
    }
}
