import SwiftUI
import AgentBridgeKit

struct ProjectListColumn: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Text("\(model.projects.count) projects")
                    .font(.caption.weight(.medium))
                    .foregroundStyle(.secondary)
                Spacer()
                Button {
                    model.showNewProjectSheet = true
                } label: {
                    Label("New Project", systemImage: "plus")
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.small)
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 12)
            if model.projects.isEmpty {
                ContentUnavailableView(
                    "No Projects",
                    systemImage: "folder",
                    description: Text("Create a project to group work tasks.")
                )
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ScrollView {
                    LazyVStack(spacing: 10) {
                        ForEach(model.projects) { project in
                            ProjectCard(
                                project: project,
                                selected: model.selectedProjectID == project.projectId,
                                onSelect: { model.selectedProjectID = project.projectId },
                                onOpenRepo: { model.openProjectRepo($0) }
                            )
                        }
                    }
                    .padding(12)
                }
            }
        }
        .background(BridgeTheme.canvas)
        .navigationTitle("Projects")
    }
}

struct ProjectCard: View {
    let project: ProjectItem
    let selected: Bool
    var onSelect: () -> Void
    var onOpenRepo: (String) -> Void
    @State private var hovering = false

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(project.name)
                    .font(.body.weight(.semibold))
                    .lineLimit(1)
                Spacer()
                StatusPill(status: project.status)
            }
            HStack(spacing: 8) {
                IDBadge(text: project.projectId)
                if let owner = project.owner, !owner.isEmpty {
                    Text(owner)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
            }
            if let description = project.description, !description.isEmpty {
                Text(description)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(2)
            }
            if let repos = project.repos, !repos.isEmpty {
                FlexibleChipRow(items: repos) { repo in
                    RepoChip(name: repo) { onOpenRepo(repo) }
                }
            }
            if let links = project.links, let first = links.first {
                Button {
                    WorkspaceActions.openBrowser(first.url)
                } label: {
                    HStack(spacing: 6) {
                        Image(systemName: LinkLogic.symbolName(first.kind))
                        Text(LinkLogic.displayTitle(for: first))
                            .lineLimit(1)
                        Spacer(minLength: 4)
                        Image(systemName: "arrow.up.right")
                            .font(.caption2)
                    }
                    .font(.caption)
                    .foregroundStyle(Color.accentColor)
                }
                .buttonStyle(.plain)
                .help(first.url)
            }
            VStack(alignment: .leading, spacing: 6) {
                ProgressTrack(progress: project.progress ?? 0, tint: BridgeTheme.statusColor(project.status == "done" ? "done" : "in_progress"))
                HStack(spacing: 10) {
                    countLabel("Done", project.doneCount)
                    countLabel("Total", project.totalCount)
                    Spacer()
                    Text(ReportLogic.percent(project.progress ?? 0))
                        .font(.caption.monospacedDigit().weight(.semibold))
                        .foregroundStyle(.secondary)
                }
            }
        }
        .padding(14)
        .background(SelectableRowBackground(selected: selected, hovering: hovering))
        .contentShape(RoundedRectangle(cornerRadius: BridgeTheme.rowRadius, style: .continuous))
        .onTapGesture(perform: onSelect)
        .onHover { hovering = $0 }
    }

    private func countLabel(_ title: String, _ value: Int) -> some View {
        HStack(spacing: 4) {
            Text(title)
                .font(.caption2)
                .foregroundStyle(.secondary)
            Text("\(value)")
                .font(.caption.weight(.semibold).monospacedDigit())
        }
    }
}

struct FlexibleChipRow<Item: Hashable, Chip: View>: View {
    let items: [Item]
    @ViewBuilder var chip: (Item) -> Chip

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(items, id: \.self) { item in
                    chip(item)
                }
            }
        }
    }
}

struct ProjectDetailView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        if let project = model.selectedProject {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    header(project)
                    progressCard(project)
                    metadataCard(project)
                    reposCard(project)
                    tasksCard(project)
                    linksCard(project)
                }
                .padding(18)
            }
            .background(BridgeTheme.canvas)
        } else {
            ContentUnavailableView("No Project Selected", systemImage: "folder", description: Text("Choose a project from the list."))
        }
    }

    private func header(_ project: ProjectItem) -> some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: 8) {
                Text(project.name)
                    .font(.title2.weight(.semibold))
                HStack(spacing: 8) {
                    StatusPill(status: project.status)
                    IDBadge(text: project.projectId)
                }
            }
            Spacer()
            HStack(spacing: 8) {
                Button {
                    model.startNewWorkTask(in: project.projectId)
                } label: {
                    Label("New Task in Project", systemImage: "plus")
                }
                .buttonStyle(.borderedProminent)
                Button("View Tasks") {
                    model.openProjectTasks(project.projectId)
                }
                Button("Edit") {
                    model.showEditProjectSheet = true
                }
                if project.status != ProjectStatus.archived.rawValue {
                    Button("Archive") {
                        Task { await model.archiveSelectedProject() }
                    }
                }
            }
        }
    }

    private func progressCard(_ project: ProjectItem) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(title: "Progress")
                ProgressTrack(progress: project.progress ?? 0)
                HStack {
                    Text("\(project.doneCount) / \(project.nonCancelledTasks ?? project.totalCount) done")
                        .font(.callout.weight(.medium).monospacedDigit())
                    Spacer()
                    Text(ReportLogic.percent(project.progress ?? 0))
                        .font(.callout.weight(.semibold).monospacedDigit())
                        .foregroundStyle(.secondary)
                }
            }
        }
    }

    private func metadataCard(_ project: ProjectItem) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 8) {
                SectionHeader(title: "Details")
                MetaRow(title: "Owner", value: project.owner)
                MetaRow(title: "Start", value: project.startAt)
                MetaRow(title: "Due", value: project.dueAt)
                MetaRow(title: "Agents", value: "\(project.activeAgentTasks ?? 0) active")
                if let description = project.description, !description.isEmpty {
                    Text(description)
                        .font(.callout)
                        .textSelection(.enabled)
                        .padding(.top, 4)
                }
            }
        }
    }

    private func reposCard(_ project: ProjectItem) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(title: "Repositories")
                if let repos = project.repos, !repos.isEmpty {
                    FlexibleChipRow(items: repos) { repo in
                        RepoChip(name: repo) { model.openProjectRepo(repo) }
                    }
                } else {
                    EmptyHint(text: "No repositories linked.")
                }
            }
        }
    }

    private func tasksCard(_ project: ProjectItem) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(
                    title: "Tasks",
                    accessory: AnyView(
                        Button("Open Board") {
                            model.openProjectTasks(project.projectId)
                        }
                        .controlSize(.small)
                    )
                )
                let tasks = project.tasks ?? model.workTasks.filter { $0.projectId == project.projectId }.map {
                    ProjectTaskSummary(
                        taskId: $0.taskId,
                        title: $0.title,
                        status: $0.status,
                        priority: $0.priority,
                        parentTaskId: $0.parentTaskId,
                        assignee: $0.assignee,
                        dueAt: $0.dueAt,
                        sortOrder: $0.sortOrder
                    )
                }
                if tasks.isEmpty {
                    EmptyHint(text: "No tasks in this project yet.")
                } else {
                    ForEach(tasks) { task in
                        Button {
                            model.selectWorkTask(task.taskId)
                        } label: {
                            HStack(spacing: 8) {
                                IDBadge(text: task.taskId)
                                Text(task.title)
                                    .lineLimit(1)
                                Spacer()
                                if let priority = task.priority {
                                    PriorityPill(priority: priority)
                                }
                                StatusPill(status: task.status)
                            }
                            .padding(.vertical, 4)
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
        }
    }

    private func linksCard(_ project: ProjectItem) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(title: "Links")
                BrowserLinkList(links: project.links ?? [])
            }
        }
    }
}

enum ProjectEditorMode {
    case create
    case edit
}

struct ProjectEditorSheet: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss
    let mode: ProjectEditorMode

    @State private var name = ""
    @State private var status = ProjectStatus.active.rawValue
    @State private var owner = ""
    @State private var description = ""
    @State private var repos = ""
    @State private var startAt = ""
    @State private var dueAt = ""
    @State private var linkURL = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text(mode == .create ? "New Project" : "Edit Project")
                .font(.title2.weight(.semibold))
            Form {
                TextField("Name", text: $name)
                Picker("Status", selection: $status) {
                    ForEach(ProjectStatus.allCases) { item in
                        Text(item.label).tag(item.rawValue)
                    }
                }
                TextField("Owner", text: $owner)
                TextField("Start (YYYY-MM-DD)", text: $startAt)
                TextField("Due (YYYY-MM-DD)", text: $dueAt)
                TextField("Repos (comma separated)", text: $repos)
                TextField("Link URL", text: $linkURL)
                TextField("Description", text: $description, axis: .vertical)
                    .lineLimit(3...6)
            }
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }
                    .keyboardShortcut(.cancelAction)
                Button(mode == .create ? "Create" : "Save") {
                    Task { await save() }
                }
                .buttonStyle(.borderedProminent)
                .disabled(name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
        }
        .padding(20)
        .frame(width: 480)
        .onAppear(perform: populate)
    }

    private func populate() {
        guard mode == .edit, let project = model.selectedProject else { return }
        name = project.name
        status = project.status
        owner = project.owner ?? ""
        description = project.description ?? ""
        repos = (project.repos ?? []).joined(separator: ", ")
        startAt = project.startAt ?? ""
        dueAt = project.dueAt ?? ""
        linkURL = project.links?.first?.url ?? ""
    }

    private func save() async {
        var body: [String: Any] = [
            "name": name.trimmingCharacters(in: .whitespacesAndNewlines),
            "status": status,
            "owner": owner,
            "description": description,
            "start_at": startAt,
            "due_at": dueAt,
            "repos": repos.split(separator: ",").map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty },
        ]
        let trimmedLink = linkURL.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmedLink.isEmpty {
            body["links"] = [["kind": "other", "title": trimmedLink, "url": trimmedLink]]
        }
        if mode == .create {
            await model.createProject(body)
        } else {
            await model.updateSelectedProject(body)
        }
        dismiss()
    }
}
