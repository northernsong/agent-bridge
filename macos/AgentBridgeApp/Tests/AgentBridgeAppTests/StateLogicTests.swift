import XCTest
@testable import AgentBridgeKit

final class StateLogicTests: XCTestCase {
    func testTaskFiltersAndCounts() {
        let tasks = [
            task("t-1", status: "running"),
            task("t-2", status: "waiting_input"),
            task("t-3", status: "done"),
            task("t-4", status: "failed"),
            task("t-5", status: "registered"),
        ]
        XCTAssertEqual(TaskLogic.filter(tasks, by: .all).count, 5)
        XCTAssertEqual(Set(TaskLogic.filter(tasks, by: .running).map(\.taskId)), ["t-1", "t-5"])
        XCTAssertEqual(TaskLogic.filter(tasks, by: .waiting).map(\.taskId), ["t-2"])
        XCTAssertEqual(TaskLogic.filter(tasks, by: .done).map(\.taskId), ["t-3"])
        XCTAssertEqual(TaskLogic.filter(tasks, by: .failed).map(\.taskId), ["t-4"])
        XCTAssertEqual(TaskLogic.runningCount(tasks), 2)
        XCTAssertEqual(TaskLogic.waitingCount(tasks), 1)
        XCTAssertEqual(TaskLogic.activeTasks(tasks).first?.taskId, "t-2")
        XCTAssertEqual(TaskLogic.filterCount(tasks, by: .all), 5)
        XCTAssertEqual(TaskLogic.filterCount(tasks, by: .running), 2)
        XCTAssertEqual(TaskLogic.filterCount(tasks, by: .waiting), 1)
    }

    func testPathDisplayAndLogMerge() {
        XCTAssertTrue(PathDisplay.sameLocation(repo: "/tmp/repo", worktree: "/tmp/repo/"))
        XCTAssertFalse(PathDisplay.sameLocation(repo: "/tmp/repo", worktree: "/tmp/worktrees/repo/feat"))
        XCTAssertEqual(PathDisplay.display(nil), "—")

        let unchanged = LogLogic.merge(existing: ["a", "b"], incoming: ["a", "b"])
        XCTAssertFalse(unchanged.changed)
        XCTAssertFalse(unchanged.appended)

        let appended = LogLogic.merge(existing: ["a", "b"], incoming: ["a", "b", "c"])
        XCTAssertTrue(appended.changed)
        XCTAssertTrue(appended.appended)
        XCTAssertEqual(appended.lines, ["a", "b", "c"])

        let replaced = LogLogic.merge(existing: ["a", "b"], incoming: ["x"])
        XCTAssertTrue(replaced.changed)
        XCTAssertEqual(replaced.lines, ["x"])
    }

    func testRepoGroupingAndSearch() {
        let repos = [
            repo(name: "alpha", group: "engine", branch: "main", worktree: "scan-repos"),
            repo(name: "beta", group: "engine", branch: "dev", worktree: "hotfix"),
            repo(name: "notes", group: "person", branch: "main", worktree: "notes"),
        ]
        let grouped = TaskLogic.groupedRepos(repos, query: "")
        XCTAssertEqual(grouped.map(\.name), ["engine", "person"])
        XCTAssertEqual(grouped.first?.repos.map(\.name), ["alpha", "beta"])

        let searchBranch = TaskLogic.groupedRepos(repos, query: "hotfix")
        XCTAssertEqual(searchBranch.flatMap(\.repos).map(\.name), ["beta"])

        let searchRepo = TaskLogic.groupedRepos(repos, query: "alpha")
        XCTAssertEqual(searchRepo.flatMap(\.repos).map(\.name), ["alpha"])
    }

    func testNotificationTransitions() {
        let previous = ["t-1": "running", "t-2": "running", "t-3": "waiting_input"]
        let current = [
            task("t-1", status: "waiting_input", purpose: "need approval"),
            task("t-2", status: "done", purpose: "finished"),
            task("t-3", status: "waiting_input", purpose: "still waiting"),
            task("t-4", status: "failed", purpose: "boom"),
        ]
        let transitions = TaskLogic.newlyNotifiableTransitions(previous: previous, current: current)
        XCTAssertEqual(Set(transitions.map(\.taskId)), ["t-1", "t-2"])
        XCTAssertFalse(transitions.contains { $0.taskId == "t-3" })
        XCTAssertFalse(transitions.contains { $0.taskId == "t-4" }, "first-seen terminal tasks should not notify")
    }

    private func task(_ id: String, status: String, purpose: String = "demo") -> TaskItem {
        TaskItem(
            taskId: id,
            purpose: purpose,
            cli: "codex",
            model: "gpt-6.3-astra",
            status: status,
            repoPath: "/tmp/repo",
            worktreePath: "/tmp/repo",
            updatedAt: "2026-12-22 00:42:00",
            createdAt: "2026-12-22 00:41:00"
        )
    }

    private func repo(name: String, group: String, branch: String, worktree: String) -> RepoItem {
        RepoItem(
            name: name,
            group: group,
            path: "/tmp/\(group)/\(name)",
            branch: branch,
            dirtyCount: 0,
            worktrees: [
                WorktreeItem(
                    path: "/tmp/worktrees/\(name)/\(worktree)",
                    branch: worktree,
                    isMain: false,
                    isDirty: false,
                    dirtyCount: 0,
                    exists: true
                )
            ]
        )
    }
}
