import XCTest
@testable import AgentBridgeKit

final class DomainDecodingTests: XCTestCase {
    func testDecodeProjectsListAndDetail() throws {
        let listJSON = """
        {
          "ok": true,
          "projects": [
            {
              "project_id": "P-1",
              "name": "Bridge",
              "status": "active",
              "owner": "ada",
              "description": "Phase 2 UI",
              "start_at": "2026-12-01",
              "due_at": "2026-12-31",
              "sort_order": 0,
              "created_at": "2026-12-23 01:59:05",
              "updated_at": "2026-12-23 01:59:05",
              "archived_at": null,
              "progress": 0.0,
              "done_tasks": 0,
              "non_cancelled_tasks": 2,
              "total_tasks": 2,
              "task_counts": {
                "todo": 1,
                "in_progress": 1,
                "blocked": 0,
                "review": 0,
                "done": 0,
                "on_hold": 0,
                "cancelled": 0
              },
              "active_agent_tasks": 1,
              "repos": ["agent-bridge"],
              "links": [
                {
                  "link_id": 1,
                  "owner_kind": "project",
                  "owner_id": "P-1",
                  "kind": "doc",
                  "title": "spec",
                  "url": "https://example.com/spec"
                }
              ]
            }
          ]
        }
        """.data(using: .utf8)!
        let listing = try JSONCoding.decoder.decode(ProjectListResponse.self, from: listJSON)
        XCTAssertEqual(listing.projects.count, 1)
        XCTAssertEqual(listing.projects[0].projectId, "P-1")
        XCTAssertEqual(listing.projects[0].repos, ["agent-bridge"])
        XCTAssertEqual(listing.projects[0].inProgressCount, 1)
        XCTAssertEqual(listing.projects[0].links?.first?.url, "https://example.com/spec")

        let detailJSON = """
        {
          "project_id": "P-1",
          "name": "Bridge",
          "status": "active",
          "owner": "ada",
          "description": "Phase 2 UI",
          "progress": 0.0,
          "done_tasks": 0,
          "non_cancelled_tasks": 2,
          "total_tasks": 2,
          "task_counts": {"todo": 1, "in_progress": 1, "blocked": 0, "review": 0, "done": 0, "on_hold": 0, "cancelled": 0},
          "active_agent_tasks": 1,
          "repos": ["agent-bridge"],
          "links": [],
          "tasks": [
            {"task_id": "T-1", "title": "Implement Phase 2", "status": "in_progress", "priority": "high", "parent_task_id": null, "assignee": "ada", "due_at": "2026-12-24", "sort_order": 0}
          ],
          "ok": true
        }
        """.data(using: .utf8)!
        let detail = try JSONCoding.decoder.decode(ProjectItem.self, from: detailJSON)
        XCTAssertEqual(detail.ok, true)
        XCTAssertEqual(detail.tasks?.first?.taskId, "T-1")
        XCTAssertNil(detail.tasks?.first?.parentTaskId)
    }

    func testDecodeWorkTasksListDetailAndActivity() throws {
        let listJSON = """
        {
          "ok": true,
          "tasks": [
            {
              "task_id": "T-1",
              "project_id": "P-1",
              "parent_task_id": null,
              "title": "Implement Phase 2",
              "status": "in_progress",
              "legacy_status": null,
              "priority": "high",
              "type": null,
              "tracker": null,
              "assignee": "ada",
              "description": "Native SwiftUI",
              "body": null,
              "plan": null,
              "scope": null,
              "current_step": null,
              "next_step": null,
              "blocked_reason": null,
              "result_summary": null,
              "verification": null,
              "review_note": null,
              "repo_note": null,
              "result_path": null,
              "source": "local",
              "source_kind": "manual",
              "created_by": null,
              "due_at": "2026-12-24",
              "last_progress_at": "2026-12-23 01:59:05",
              "sort_order": 0,
              "legacy_no": null,
              "legacy_meta": null,
              "created_at": "2026-12-23 01:59:05",
              "updated_at": "2026-12-23 01:59:05",
              "completed_at": null,
              "labels": ["ui"]
            }
          ]
        }
        """.data(using: .utf8)!
        let listing = try JSONCoding.decoder.decode(WorkTaskListResponse.self, from: listJSON)
        XCTAssertEqual(listing.tasks[0].taskId, "T-1")
        XCTAssertEqual(listing.tasks[0].sourceKind, "manual")
        XCTAssertEqual(listing.tasks[0].labels, ["ui"])
        XCTAssertNil(listing.tasks[0].subtasks)

        let detailJSON = """
        {
          "task_id": "T-1",
          "project_id": "P-1",
          "parent_task_id": null,
          "title": "Implement Phase 2",
          "status": "in_progress",
          "priority": "high",
          "assignee": "ada",
          "description": "Native SwiftUI",
          "source_kind": "manual",
          "labels": ["ui"],
          "subtasks": [
            {
              "task_id": "T-2",
              "project_id": "P-1",
              "parent_task_id": "T-1",
              "title": "Kanban board",
              "status": "todo",
              "priority": "normal",
              "labels": []
            }
          ],
          "links": [
            {"link_id": 2, "owner_kind": "task", "owner_id": "T-1", "kind": "mr", "title": "MR", "url": "https://example.com/mr/1"}
          ],
          "relations": [
            {"task_id": "T-1", "related_task_id": "T-3", "kind": "blocks"}
          ],
          "agent_tasks": [
            {
              "task_id": "t-20261223-001",
              "owner_bot": "macos-app",
              "purpose": "Implement Phase 2",
              "cli": "codex",
              "model": "gpt-6.3-astra",
              "status": "running",
              "repo_path": "/tmp/agent-bridge",
              "worktree_path": "/tmp/worktrees/agent-bridge/phase2",
              "branch": "agent/phase2",
              "created_at": "2026-12-23 01:59:05",
              "updated_at": "2026-12-23 01:59:05",
              "work_task_id": "T-1"
            }
          ],
          "activity": [
            {"id": 1, "task_id": "T-1", "actor": null, "event": "created", "detail": "{\\"title\\": \\"Implement Phase 2\\", \\"status\\": \\"todo\\"}", "created_at": "2026-12-23 01:59:05"}
          ],
          "ok": true
        }
        """.data(using: .utf8)!
        let detail = try JSONCoding.decoder.decode(WorkTask.self, from: detailJSON)
        XCTAssertEqual(detail.subtasks?.first?.taskId, "T-2")
        XCTAssertEqual(detail.links?.first?.kind, "mr")
        XCTAssertEqual(detail.relations?.first?.relatedTaskId, "T-3")
        XCTAssertEqual(detail.agentTasks?.first?.taskId, "t-20261223-001")
        XCTAssertEqual(detail.agentTasks?.first?.workTaskId, "T-1")
        XCTAssertEqual(detail.activity?.first?.event, "created")

        let activityJSON = """
        {"ok": true, "activity": [{"id": 4, "task_id": "T-1", "actor": "ada", "event": "note", "detail": "started investigation", "created_at": "2026-12-23 01:59:05"}]}
        """.data(using: .utf8)!
        let activity = try JSONCoding.decoder.decode(WorkTaskActivityListResponse.self, from: activityJSON)
        XCTAssertEqual(activity.activity.first?.detail, "started investigation")

        let noteJSON = """
        {"ok": true, "activity": {"id": 6, "task_id": "T-1", "actor": null, "event": "note", "detail": "hello", "created_at": "2026-12-23 01:59:05"}}
        """.data(using: .utf8)!
        let note = try JSONCoding.decoder.decode(WorkTaskNoteResponse.self, from: noteJSON)
        XCTAssertEqual(note.activity.event, "note")
    }

    func testDecodeAgentTasksAliasAndWorkTaskID() throws {
        let json = """
        {
          "ok": true,
          "tasks": [
            {
              "task_id": "t-20261223-001",
              "owner_bot": "macos-app",
              "purpose": "Implement Phase 2",
              "cli": "codex",
              "status": "running",
              "work_task_id": "T-1"
            }
          ]
        }
        """.data(using: .utf8)!
        let listing = try JSONCoding.decoder.decode(TaskListResponse.self, from: json)
        XCTAssertEqual(listing.tasks[0].workTaskId, "T-1")
    }

    func testDecodeReportsAndExport() throws {
        let overviewJSON = """
        {
          "ok": true,
          "generated_at": "2026-12-23 01:59:05",
          "active_projects": 1,
          "open_tasks": 3,
          "completed_this_week": 0,
          "overdue": 0,
          "blocked": 1,
          "stale_over_7d": 0,
          "project_health": [
            {"project_id": "P-1", "name": "Bridge", "status": "active", "progress": 0.0, "done_tasks": 0, "non_cancelled_tasks": 2, "active_agent_tasks": 1}
          ],
          "agent_tasks_running": 1,
          "projects_by_status": {"planned": 0, "active": 1, "paused": 0, "done": 0, "archived": 0},
          "tasks_by_status": {"todo": 1, "in_progress": 1, "blocked": 1, "review": 0, "done": 0, "on_hold": 0, "cancelled": 0}
        }
        """.data(using: .utf8)!
        let overview = try JSONCoding.decoder.decode(ReportsOverview.self, from: overviewJSON)
        XCTAssertEqual(overview.activeProjects, 1)
        XCTAssertEqual(overview.staleOver7D, 0)
        XCTAssertEqual(overview.projectHealth.first?.projectId, "P-1")

        let tasksJSON = """
        {
          "ok": true,
          "generated_at": "2026-12-23 01:59:05",
          "total": 3,
          "open": 3,
          "status_distribution": {"todo": 1, "in_progress": 1, "blocked": 1, "review": 0, "done": 0, "on_hold": 0, "cancelled": 0},
          "priority_distribution": {"urgent": 0, "high": 1, "normal": 2, "low": 0},
          "daily_completion_trend": [{"date": "2026-12-23", "completed": 0}],
          "weekly_completion_trend": [{"week_start": "2026-12-21", "completed": 0}],
          "overdue": [],
          "blocked": [{"task_id": "T-3", "title": "Standalone", "blocked_reason": "waiting"}],
          "stale_over_7d": [],
          "workload_by_project": [{"project_id": "P-1", "name": "Bridge", "open_tasks": 2}]
        }
        """.data(using: .utf8)!
        let tasks = try JSONCoding.decoder.decode(TasksReport.self, from: tasksJSON)
        XCTAssertEqual(tasks.blocked.first?.blockedReason, "waiting")
        XCTAssertEqual(tasks.dailyCompletionTrend.first?.date, "2026-12-23")
        XCTAssertEqual(tasks.weeklyCompletionTrend.first?.weekStart, "2026-12-21")
        XCTAssertEqual(tasks.workloadByProject.first?.openTasks, 2)

        let agentJSON = """
        {
          "ok": true,
          "generated_at": "2026-12-23 01:59:05",
          "volume": 1,
          "success_rate": 0.0,
          "avg_duration_seconds": 0.0,
          "status_distribution": {"registered": 0, "running": 1, "waiting_input": 0, "done": 0, "failed": 0, "stopped": 0, "lost": 0},
          "by_tool": [{"key": "codex", "volume": 1, "done": 0, "failed": 0, "success_rate": 0.0, "avg_duration_seconds": 0.0}],
          "by_model": [{"key": "gpt-6.3-astra", "volume": 1, "done": 0, "failed": 0, "success_rate": 0.0, "avg_duration_seconds": 0.0}],
          "workload_by_repo": [{"repo_path": "/tmp/agent-bridge", "agent_tasks": 1}]
        }
        """.data(using: .utf8)!
        let agents = try JSONCoding.decoder.decode(AgentTasksReport.self, from: agentJSON)
        XCTAssertEqual(agents.byTool.first?.key, "codex")
        XCTAssertEqual(agents.workloadByRepo.first?.agentTasks, 1)

        let exportJSON = """
        {"ok": true, "format": "markdown", "period": "week", "markdown": "# Weekly digest\\n"}
        """.data(using: .utf8)!
        let export = try JSONCoding.decoder.decode(ReportExport.self, from: exportJSON)
        XCTAssertEqual(export.format, "markdown")
        XCTAssertTrue(export.markdown.contains("Weekly digest"))
    }

    func testDecodeEmptyDomainPayloads() throws {
        let projects = try JSONCoding.decoder.decode(
            ProjectListResponse.self,
            from: Data(#"{"ok": true, "projects": []}"#.utf8)
        )
        XCTAssertTrue(projects.projects.isEmpty)

        let tasks = try JSONCoding.decoder.decode(
            WorkTaskListResponse.self,
            from: Data(#"{"ok": true, "tasks": []}"#.utf8)
        )
        XCTAssertTrue(tasks.tasks.isEmpty)

        let overview = try JSONCoding.decoder.decode(
            ReportsOverview.self,
            from: Data("""
            {"ok": true, "generated_at": "2026-12-23 01:59:05", "active_projects": 0, "open_tasks": 0,
             "completed_this_week": 0, "overdue": 0, "blocked": 0, "stale_over_7d": 0, "project_health": [],
             "agent_tasks_running": 0,
             "projects_by_status": {"planned": 0, "active": 0, "paused": 0, "done": 0, "archived": 0},
             "tasks_by_status": {"todo": 0, "in_progress": 0, "blocked": 0, "review": 0, "done": 0, "on_hold": 0, "cancelled": 0}}
            """.utf8)
        )
        XCTAssertTrue(ReportLogic.isEmptyOverview(overview))

        let taskReport = try JSONCoding.decoder.decode(
            TasksReport.self,
            from: Data("""
            {"ok": true, "generated_at": "2026-12-23 01:59:05", "total": 0, "open": 0,
             "status_distribution": {"todo": 0, "in_progress": 0, "blocked": 0, "review": 0, "done": 0, "on_hold": 0, "cancelled": 0},
             "priority_distribution": {"urgent": 0, "high": 0, "normal": 0, "low": 0},
             "daily_completion_trend": [{"date": "2026-12-23", "completed": 0}],
             "weekly_completion_trend": [{"week_start": "2026-12-21", "completed": 0}],
             "overdue": [], "blocked": [], "stale_over_7d": [], "workload_by_project": []}
            """.utf8)
        )
        XCTAssertEqual(taskReport.total, 0)

        let agentReport = try JSONCoding.decoder.decode(
            AgentTasksReport.self,
            from: Data("""
            {"ok": true, "generated_at": "2026-12-23 01:59:05", "volume": 0, "success_rate": 0.0,
             "avg_duration_seconds": 0.0,
             "status_distribution": {"registered": 0, "running": 0, "waiting_input": 0, "done": 0, "failed": 0, "stopped": 0, "lost": 0},
             "by_tool": [], "by_model": [], "workload_by_repo": []}
            """.utf8)
        )
        XCTAssertEqual(agentReport.volume, 0)

        let exportJSON = """
        {"ok": true, "format": "markdown", "period": "week", "markdown": "# Weekly digest\\n\\n- (none)\\n"}
        """.data(using: .utf8)!
        let export = try JSONCoding.decoder.decode(ReportExport.self, from: exportJSON)
        XCTAssertEqual(export.period, "week")
    }
}

final class WorkTaskLogicTests: XCTestCase {
    func testKanbanGroupingAndStatusFiltering() {
        let tasks = [
            WorkTask(taskId: "T-1", projectId: "P-1", title: "Todo item", status: "todo", priority: "high", sourceKind: "manual"),
            WorkTask(taskId: "T-2", projectId: "P-1", title: "Doing", status: "in_progress", priority: "normal"),
            WorkTask(taskId: "T-3", projectId: "P-1", parentTaskId: "T-2", title: "Subtask", status: "todo", priority: "low"),
            WorkTask(taskId: "T-4", projectId: nil, title: "Blocked", status: "blocked", priority: "urgent"),
            WorkTask(taskId: "T-5", projectId: "P-1", title: "Cancelled", status: "cancelled", priority: "normal"),
            WorkTask(taskId: "T-6", projectId: "P-2", title: "Review me", status: "review", priority: "high", sourceKind: "feishu"),
        ]

        let visible = WorkTaskLogic.filter(tasks, with: WorkTaskFilter())
        XCTAssertEqual(Set(visible.map(\.taskId)), ["T-1", "T-2", "T-3", "T-4", "T-6"])

        let columns = WorkTaskLogic.kanbanColumns(visible, includeCancelled: false)
        XCTAssertEqual(columns.map(\.status), [.todo, .inProgress, .blocked, .review, .onHold, .done])
        XCTAssertEqual(columns.first { $0.status == .todo }?.tasks.map(\.taskId), ["T-1", "T-3"])
        XCTAssertEqual(columns.first { $0.status == .blocked }?.tasks.map(\.taskId), ["T-4"])
        XCTAssertNil(columns.first { $0.status == .cancelled })

        let withCancelled = WorkTaskLogic.filter(tasks, with: WorkTaskFilter(includeCancelled: true))
        let cancelledColumns = WorkTaskLogic.kanbanColumns(withCancelled, includeCancelled: true)
        XCTAssertEqual(cancelledColumns.last?.status, .cancelled)
        XCTAssertEqual(cancelledColumns.last?.tasks.map(\.taskId), ["T-5"])

        let projectOnly = WorkTaskLogic.filter(tasks, with: WorkTaskFilter(projectId: "P-1", includeSubtasks: false))
        XCTAssertEqual(Set(projectOnly.map(\.taskId)), ["T-1", "T-2"])

        let search = WorkTaskLogic.filter(tasks, with: WorkTaskFilter(query: "review"))
        XCTAssertEqual(search.map(\.taskId), ["T-6"])

        let source = WorkTaskLogic.filter(tasks, with: WorkTaskFilter(sourceKind: "feishu"))
        XCTAssertEqual(source.map(\.taskId), ["T-6"])

        XCTAssertEqual(WorkTaskLogic.sourceKinds(in: tasks), ["feishu", "manual"])
        XCTAssertEqual(
            WorkTaskLogic.defaultDispatchPrompt(for: tasks[0]),
            "Todo item"
        )
        XCTAssertEqual(
            WorkTaskLogic.defaultDispatchPrompt(
                for: WorkTask(taskId: "T-9", title: "Title", status: "todo", description: "Details")
            ),
            "Title\n\nDetails"
        )
    }
}
