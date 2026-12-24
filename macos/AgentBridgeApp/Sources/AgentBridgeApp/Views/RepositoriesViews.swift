import SwiftUI
import AgentBridgeKit

struct RepoListColumn: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(spacing: 0) {
            searchBar
            if model.groupedRepos.isEmpty {
                ContentUnavailableView(
                    model.repos.isEmpty ? "No Repositories" : "No Matches",
                    systemImage: "externaldrive",
                    description: Text(model.repos.isEmpty ? "Scanned repositories will appear here." : "Try a different search.")
                )
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 14) {
                        ForEach(model.groupedRepos) { group in
                            VStack(alignment: .leading, spacing: 8) {
                                Text(group.name)
                                    .font(.caption.weight(.semibold))
                                    .foregroundStyle(.secondary)
                                    .padding(.horizontal, 4)
                                ForEach(group.repos) { repo in
                                    Button {
                                        model.selectedRepoPath = repo.path
                                    } label: {
                                        RepoRow(repo: repo, selected: model.selectedRepoPath == repo.path)
                                    }
                                    .buttonStyle(.plain)
                                }
                            }
                        }
                    }
                    .padding(12)
                }
            }
        }
        .background(BridgeTheme.canvas)
        .navigationTitle("Repositories")
        .task {
            if model.repos.isEmpty {
                await model.refreshRepos(force: false)
            }
        }
    }

    private var searchBar: some View {
        SearchField(placeholder: "Search repos, branches, worktrees", text: $model.repoQuery)
            .padding(.horizontal, 12)
            .padding(.vertical, 12)
    }
}

struct RepoRow: View {
    let repo: RepoItem
    let selected: Bool

    var body: some View {
        HoverRow(selected: selected) {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 8) {
                    Image(systemName: "externaldrive")
                        .foregroundStyle(.secondary)
                    Text(repo.name)
                        .font(.body.weight(.medium))
                        .lineLimit(1)
                    Spacer(minLength: 8)
                    Circle()
                        .fill(repo.isDirty ? Color.orange : Color.green)
                        .frame(width: 8, height: 8)
                }
                HStack(spacing: 6) {
                    capsule(repo.branch ?? "—", monospaced: true)
                    capsule(worktreeLabel)
                    if repo.isDirty {
                        capsule("dirty \(repo.dirtyCount)", tint: .orange)
                    }
                    if (repo.activeTaskCount ?? 0) > 0 {
                        capsule("\(repo.activeTaskCount ?? 0) agents", tint: .blue)
                    }
                }
            }
        }
    }

    private var worktreeLabel: String {
        let count = repo.worktreeCount ?? repo.worktrees.count
        return count == 1 ? "1 worktree" : "\(count) worktrees"
    }

    private func capsule(_ text: String, monospaced: Bool = false, tint: Color? = nil) -> some View {
        Text(text)
            .font(monospaced ? .caption2.monospaced() : .caption2)
            .foregroundStyle(tint ?? Color.secondary)
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background((tint ?? Color.primary).opacity(tint == nil ? 0.06 : 0.12), in: Capsule())
            .lineLimit(1)
    }
}

struct RepoDetailView: View {
    @EnvironmentObject private var model: AppModel
    @State private var confirmRemove: WorktreeItem?
    @State private var forceRemove = false

    var body: some View {
        if let repo = model.selectedRepo {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    header(repo)
                    actionBar(repo)
                    metadataCard(repo)
                    worktreeSection(repo)
                }
                .padding(18)
            }
            .background(BridgeTheme.canvas)
            .alert("Remove worktree?", isPresented: Binding(
                get: { confirmRemove != nil },
                set: { if !$0 { confirmRemove = nil } }
            )) {
                Button("Cancel", role: .cancel) { confirmRemove = nil }
                Button(forceRemove ? "Force Remove" : "Remove", role: .destructive) {
                    if let worktree = confirmRemove, let repo = model.selectedRepo {
                        Task { await model.removeWorktree(repo: repo, worktree: worktree, force: forceRemove) }
                    }
                    confirmRemove = nil
                }
            } message: {
                Text(confirmRemove?.path ?? "")
            }
        } else {
            ContentUnavailableView(
                model.repoSearchQuery.isEmpty ? "No Repository Selected" : "No Matches",
                systemImage: "externaldrive",
                description: Text(model.repoSearchQuery.isEmpty ? "Choose a repository from the list." : "No scanned repository matches “\(model.repoSearchQuery)”.")
            )
        }
    }

    private func header(_ repo: RepoItem) -> some View {
        HStack(alignment: .top, spacing: 12) {
            VStack(alignment: .leading, spacing: 6) {
                Text(repo.name)
                    .font(.title2.weight(.semibold))
                Text(PathDisplay.abbreviatedHome(repo.path))
                    .font(.caption.monospaced())
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                    .textSelection(.enabled)
                    .help(repo.path)
            }
            Spacer()
            HStack(spacing: 6) {
                Circle()
                    .fill(repo.isDirty ? Color.orange : Color.green)
                    .frame(width: 8, height: 8)
                Text(repo.isDirty ? "Dirty" : "Clean")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(repo.isDirty ? Color.orange : Color.green)
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 4)
            .background((repo.isDirty ? Color.orange : Color.green).opacity(0.12), in: Capsule())
        }
    }

    private func actionBar(_ repo: RepoItem) -> some View {
        HStack(spacing: 8) {
            actionButton("Finder", "folder") { WorkspaceActions.openFinder(repo.path) }
            actionButton("Terminal", "terminal") { WorkspaceActions.openTerminal(at: repo.path) }
            actionButton("Cursor", "chevron.left.forwardslash.chevron.right") { WorkspaceActions.openCursor(repo.path) }
            actionButton("IDEA", "hammer") { WorkspaceActions.openIDEA(repo.path) }
            actionButton("Copy", "doc.on.doc") { WorkspaceActions.copy(repo.path) }
            Spacer()
        }
    }

    private func actionButton(_ title: String, _ symbol: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Label(title, systemImage: symbol)
        }
        .controlSize(.regular)
    }

    private func metadataCard(_ repo: RepoItem) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(title: "Repository")
                MetaRow(title: "Group", value: repo.group)
                MetaRow(title: "Branch", value: repo.branch)
                MetaRow(title: "HEAD", value: repo.headSha)
                MetaRow(title: "Remote", value: repo.remoteUrl)
                MetaRow(title: "Dirty", value: "\(repo.dirtyCount) (staged \(repo.staged ?? 0) / unstaged \(repo.unstaged ?? 0) / untracked \(repo.untracked ?? 0))")
                MetaRow(title: "Ahead", value: "\(repo.ahead ?? 0) / behind \(repo.behind ?? 0)")
                MetaRow(title: "Commit", value: repo.lastCommitSubject)
                MetaRow(title: "Committed", value: repo.lastCommitAt)
            }
        }
    }

    private func worktreeSection(_ repo: RepoItem) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("Worktrees")
                    .font(.headline)
                Spacer()
                Button("Prune Missing") {
                    Task { await model.prune(repo: repo) }
                }
                .controlSize(.small)
            }
            ForEach(repo.worktrees) { worktree in
                WorktreeCard(repo: repo, worktree: worktree) {
                    confirmRemove = worktree
                    forceRemove = worktree.isDirty
                }
            }
        }
    }
}

struct WorktreeCard: View {
    let repo: RepoItem
    let worktree: WorktreeItem
    var onRemove: () -> Void

    var body: some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text(worktree.branch ?? worktree.name)
                        .font(.headline)
                    if worktree.isMain {
                        Text("main")
                            .font(.caption2.weight(.bold))
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(Color.accentColor.opacity(0.14), in: Capsule())
                    }
                    Spacer()
                    Text(statusLabel)
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(worktree.exists ? (worktree.isDirty ? Color.orange : Color.green) : Color.red)
                }
                PathMetaRow(title: "Path", path: worktree.path, revealEnabled: worktree.exists)
                if let tasks = worktree.tasks, !tasks.isEmpty {
                    ForEach(tasks) { task in
                        HStack {
                            Text(task.taskId).font(.caption.monospaced())
                            StatusPill(status: task.status ?? "")
                            Text(task.purpose ?? "")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                                .lineLimit(1)
                        }
                    }
                }
                HStack {
                    Button("Finder") { WorkspaceActions.openFinder(worktree.path) }
                        .disabled(!worktree.exists)
                    Button("Terminal") { WorkspaceActions.openTerminal(at: worktree.path) }
                        .disabled(!worktree.exists)
                    Button("Cursor") { WorkspaceActions.openCursor(worktree.path) }
                        .disabled(!worktree.exists)
                    Button("IDEA") { WorkspaceActions.openIDEA(worktree.path) }
                        .disabled(!worktree.exists)
                    Spacer()
                    if !worktree.isMain && worktree.exists {
                        Button("Remove", role: .destructive, action: onRemove)
                    }
                }
                .controlSize(.small)
            }
        }
    }

    private var statusLabel: String {
        if !worktree.exists { return "missing" }
        if worktree.isDirty { return "dirty \(worktree.dirtyCount)" }
        return "clean"
    }
}
