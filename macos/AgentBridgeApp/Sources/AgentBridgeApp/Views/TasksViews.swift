import SwiftUI
import AgentBridgeKit

struct TaskListColumn: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            filterBar
            if model.filteredTasks.isEmpty {
                ContentUnavailableView(
                    "No Tasks",
                    systemImage: "bolt.horizontal.circle",
                    description: Text(emptyDescription)
                )
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ScrollView {
                    LazyVStack(spacing: 8) {
                        ForEach(model.filteredTasks) { task in
                            Button {
                                model.selectedTaskID = task.taskId
                            } label: {
                                TaskRow(task: task, selected: model.selectedTaskID == task.taskId)
                            }
                            .buttonStyle(.plain)
                        }
                    }
                    .padding(12)
                }
            }
        }
        .background(BridgeTheme.canvas)
        .navigationTitle("Agent Tasks")
    }

    private var emptyDescription: String {
        switch model.taskFilter {
        case .all: return "Dispatched tasks will appear here."
        case .running: return "No running tasks right now."
        case .waiting: return "No tasks are waiting for input."
        case .done: return "No completed tasks yet."
        case .failed: return "No failed tasks."
        }
    }

    private var filterBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(TaskFilter.allCases) { filter in
                    let selected = model.taskFilter == filter
                    let count = TaskLogic.filterCount(model.tasks, by: filter)
                    Button {
                        model.taskFilter = filter
                    } label: {
                        HStack(spacing: 6) {
                            Text(filter.title)
                                .font(.caption.weight(.semibold))
                            Text("\(count)")
                                .font(.caption2.monospacedDigit().weight(.semibold))
                                .foregroundStyle(selected ? Color.accentColor : Color.secondary)
                        }
                        .padding(.horizontal, 9)
                        .padding(.vertical, 6)
                        .background(
                            selected ? Color.accentColor.opacity(0.14) : Color.primary.opacity(0.05),
                            in: Capsule()
                        )
                        .overlay(
                            Capsule()
                                .strokeBorder(selected ? Color.accentColor.opacity(0.28) : BridgeTheme.hairline, lineWidth: 1)
                        )
                        .foregroundStyle(selected ? Color.primary : Color.secondary)
                    }
                    .buttonStyle(.plain)
                }
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 10)
        }
    }
}

struct TaskRow: View {
    let task: TaskItem
    let selected: Bool

    var body: some View {
        HoverRow(selected: selected) {
            VStack(alignment: .leading, spacing: 8) {
                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    IDBadge(text: task.taskId)
                    Spacer(minLength: 8)
                    StatusPill(status: task.status)
                }
                Text(task.purpose?.isEmpty == false ? task.purpose! : "Untitled task")
                    .font(.body.weight(.medium))
                    .foregroundStyle(.primary)
                    .lineLimit(2)
                    .multilineTextAlignment(.leading)
                HStack(spacing: 8) {
                    CLIBadge(cli: task.cli, modelName: task.model)
                    Text(task.repoName)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                    if let workTaskId = task.workTaskId, !workTaskId.isEmpty {
                        IDBadge(text: workTaskId)
                    }
                    Spacer(minLength: 8)
                    Text(DateParsing.taskListTimestamp(for: task))
                        .font(.caption2.monospacedDigit())
                        .foregroundStyle(.tertiary)
                        .lineLimit(1)
                }
            }
        }
    }
}

struct TaskDetailView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        if let task = model.selectedTask {
            VStack(alignment: .leading, spacing: 0) {
                header(task)
                Divider()
                ScrollView {
                    VStack(alignment: .leading, spacing: 12) {
                        metadataCard(task)
                        if TaskLogic.isAttachable(task) {
                            attachCard(task)
                        } else if TaskLogic.canResume(task) {
                            resumeCard(task)
                        }
                        logsCard
                        eventsCard
                    }
                    .padding(16)
                }
                if task.status == TaskStatus.waitingInput.rawValue {
                    Divider()
                    replyBar
                }
            }
            .background(BridgeTheme.canvas)
            .sheet(isPresented: $model.showResumeSheet) {
                ResumeSessionSheet()
                    .environmentObject(model)
            }
        } else {
            ContentUnavailableView("No Task Selected", systemImage: "bolt.horizontal.circle", description: Text("Choose a task from the list."))
        }
    }

    private func header(_ task: TaskItem) -> some View {
        HStack(alignment: .top, spacing: 12) {
            VStack(alignment: .leading, spacing: 8) {
                Text(task.purpose?.isEmpty == false ? task.purpose! : task.taskId)
                    .font(.title2.weight(.semibold))
                    .lineLimit(2)
                HStack(spacing: 8) {
                    StatusPill(status: task.status)
                    CLIBadge(cli: task.cli, modelName: task.model)
                    IDBadge(text: task.taskId)
                    if let workTaskId = task.workTaskId, !workTaskId.isEmpty {
                        Button(workTaskId) {
                            model.selectWorkTask(workTaskId)
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                    }
                }
                Text(DateParsing.taskListTimestamp(for: task))
                    .font(.caption.monospacedDigit())
                    .foregroundStyle(.secondary)
            }
            Spacer(minLength: 12)
            HStack(spacing: 8) {
                if TaskLogic.isAttachable(task) {
                    Button("Copy Attach") {
                        WorkspaceActions.copy(task.attachCommand)
                    }
                    Button("Open in Terminal") {
                        WorkspaceActions.attachTask(task)
                    }
                    .buttonStyle(.borderedProminent)
                }
                if TaskLogic.canResume(task) {
                    Button("Resume Session") {
                        model.showResumeSheet = true
                    }
                    .buttonStyle(.borderedProminent)
                }
                if TaskStatus(rawValue: task.status)?.isActive == true {
                    Button("Stop", role: .destructive) {
                        Task { await model.stopSelectedTask() }
                    }
                }
            }
            .controlSize(.regular)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 14)
    }

    private func metadataCard(_ task: TaskItem) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 8) {
                SectionHeader(title: "Details")
                MetaRow(title: "Owner", value: task.ownerBot)
                if let workTaskId = task.workTaskId, !workTaskId.isEmpty {
                    HStack(alignment: .firstTextBaseline, spacing: 10) {
                        Text("Work Task")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            .frame(width: 78, alignment: .leading)
                        Button(workTaskId) {
                            model.selectWorkTask(workTaskId)
                        }
                        .buttonStyle(.link)
                        Spacer(minLength: 0)
                    }
                }
                if PathDisplay.sameLocation(repo: task.repoPath, worktree: task.worktreePath) {
                    PathMetaRow(title: "Location", path: task.repoPath ?? task.worktreePath)
                } else {
                    PathMetaRow(title: "Repo", path: task.repoPath)
                    PathMetaRow(title: "Worktree", path: task.worktreePath)
                }
                MetaRow(title: "Branch", value: task.branch)
                MetaRow(title: "Session", value: task.sessionId)
                MetaRow(title: "Created", value: DateParsing.clockTime(task.createdAt))
                if TaskLogic.isFinished(status: task.status) {
                    MetaRow(title: "Completed", value: DateParsing.clockTime(TaskLogic.completedAt(for: task)))
                } else {
                    MetaRow(title: "Updated", value: DateParsing.clockTime(task.updatedAt))
                }
                if let pending = task.pendingRequest {
                    MetaRow(title: "Pending", value: pending.summary ?? pending.method)
                    if let requestId = pending.requestId {
                        MetaRow(title: "Request", value: requestId)
                    }
                }
            }
        }
    }

    private func attachCard(_ task: TaskItem) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(title: "tmux attach")
                ScrollView(.horizontal, showsIndicators: true) {
                    Text(task.attachCommand)
                        .font(.system(.callout, design: .monospaced))
                        .textSelection(.enabled)
                        .fixedSize(horizontal: true, vertical: false)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 8)
                }
                .background(Color.black.opacity(0.82), in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                .foregroundStyle(Color.white.opacity(0.92))
                HStack {
                    Spacer()
                    Button("Copy") { WorkspaceActions.copy(task.attachCommand) }
                    Button("Open in Terminal") { WorkspaceActions.attachTask(task) }
                        .buttonStyle(.borderedProminent)
                }
            }
        }
    }

    private func resumeCard(_ task: TaskItem) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(title: "Resume Session")
                Text("This task is finished. Send a follow-up prompt to continue the same session.")
                    .font(.callout)
                    .foregroundStyle(.secondary)
                if let session = task.sessionId, !session.isEmpty {
                    MetaRow(title: "Session", value: session)
                }
                HStack {
                    Spacer()
                    Button("Resume Session") {
                        model.showResumeSheet = true
                    }
                    .buttonStyle(.borderedProminent)
                }
            }
        }
    }

    private var logsCard: some View {
        CardSurface(padding: 0) {
            VStack(alignment: .leading, spacing: 0) {
                HStack {
                    Text("Live Logs")
                        .font(.subheadline.weight(.semibold))
                    Spacer()
                    Toggle("Auto-scroll", isOn: $model.autoScrollLogs)
                        .toggleStyle(.checkbox)
                        .font(.caption)
                        .controlSize(.small)
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 10)
                Divider()
                LogsViewer(lines: model.selectedLogs, revision: model.logRevision, appended: model.logsAppended, autoScroll: model.autoScrollLogs)
            }
        }
    }

    private var eventsCard: some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(title: "Events")
                if model.selectedEvents.isEmpty {
                    EmptyHint(text: "No events yet.")
                } else {
                    ForEach(model.selectedEvents) { event in
                        HStack(alignment: .top, spacing: 12) {
                            Text(event.createdAt ?? "")
                                .font(.caption.monospaced())
                                .foregroundStyle(.secondary)
                                .frame(width: 148, alignment: .leading)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(event.event)
                                    .font(.subheadline.weight(.semibold))
                                if let detail = event.detail, !detail.isEmpty {
                                    Text(detail)
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                }
                            }
                            Spacer(minLength: 0)
                        }
                    }
                }
            }
        }
    }

    private var replyBar: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                Image(systemName: "exclamationmark.bubble.fill")
                    .foregroundStyle(.orange)
                Text("Waiting for approval")
                    .font(.subheadline.weight(.semibold))
                Spacer()
                if let requestId = model.selectedTask?.pendingRequest?.requestId {
                    IDBadge(text: "req \(requestId)")
                }
            }
            if let summary = model.selectedTask?.pendingRequest?.summary, !summary.isEmpty {
                Text(summary)
                    .font(.callout)
            }
            HStack {
                Button("Approve") {
                    Task { await model.replySelected(action: "approve") }
                }
                .buttonStyle(.borderedProminent)
                Button("Deny") {
                    Task { await model.replySelected(action: "deny") }
                }
                TextField("Custom reply", text: $model.replyDraft)
                    .textFieldStyle(.roundedBorder)
                Button("Send") {
                    Task { await model.replySelected(action: "answer", answer: model.replyDraft) }
                }
                .disabled(model.replyDraft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 12)
        .background(Color.orange.opacity(0.10))
        .overlay(alignment: .top) { Divider() }
    }
}

struct ResumeSessionSheet: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Resume Session")
                .font(.title2.weight(.semibold))
            Text(model.selectedTask?.purpose?.isEmpty == false ? model.selectedTask!.purpose! : (model.selectedTaskID ?? ""))
                .foregroundStyle(.secondary)
            TextEditor(text: $model.resumeDraft)
                .font(.body)
                .frame(minHeight: 140)
                .padding(8)
                .background(BridgeTheme.subtleFill, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
            HStack {
                Spacer()
                Button("Cancel") {
                    dismiss()
                }
                .keyboardShortcut(.cancelAction)
                Button(model.isResuming ? "Resuming…" : "Resume") {
                    Task { await model.resumeSelected() }
                }
                .buttonStyle(.borderedProminent)
                .disabled(model.isResuming || model.resumeDraft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
        }
        .padding(20)
        .frame(width: 480)
    }
}

struct LogsViewer: View {
    let lines: [String]
    let revision: Int
    let appended: Bool
    let autoScroll: Bool

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 2) {
                    if lines.isEmpty {
                        Text("No log output yet.")
                            .font(.system(.caption, design: .monospaced))
                            .foregroundStyle(.white.opacity(0.55))
                            .padding(.vertical, 8)
                    } else {
                        ForEach(Array(lines.enumerated()), id: \.offset) { index, line in
                            Text(line.isEmpty ? " " : line)
                                .font(.system(.caption, design: .monospaced))
                                .foregroundStyle(.white.opacity(0.90))
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .textSelection(.enabled)
                                .id(index)
                        }
                    }
                    Color.clear.frame(height: 1).id("log-bottom")
                }
                .padding(12)
            }
            .frame(minHeight: 160, idealHeight: 200, maxHeight: 260)
            .layoutPriority(1)
            .background(Color(red: 0.08, green: 0.09, blue: 0.11))
            .onChange(of: revision) { _, _ in
                guard autoScroll, appended || lines.isEmpty == false else { return }
                proxy.scrollTo("log-bottom", anchor: .bottom)
            }
            .onAppear {
                if autoScroll {
                    proxy.scrollTo("log-bottom", anchor: .bottom)
                }
            }
        }
    }
}
