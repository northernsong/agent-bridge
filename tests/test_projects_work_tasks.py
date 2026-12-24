"""Projects, work tasks, agent linkage, reports, and REST aliases."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

from agent_bridge import core, db, projects, reports, work_tasks
from agent_bridge.errors import BridgeError
from agent_bridge.server import serve_in_thread
from tests.helpers import IsolatedEnv, free_port


def http_json(method: str, url: str, body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        raise AssertionError(f"{method} {url} -> {exc.code} {raw}") from exc


class ProjectWorkTaskTests(IsolatedEnv):
    def test_project_crud_progress_repos_links(self):
        created = projects.create_project(
            {
                "name": "Bridge",
                "owner": "ada",
                "repos": ["agent-bridge"],
                "links": [{"kind": "doc", "title": "spec", "url": "https://example.com/spec"}],
            }
        )
        self.assertEqual(created["project_id"], "P-1")
        self.assertEqual(created["progress"], 0.0)
        self.assertEqual(created["repos"], ["agent-bridge"])
        self.assertEqual(created["links"][0]["url"], "https://example.com/spec")

        t1 = work_tasks.create_work_task({"title": "one", "project_id": "P-1"})
        t2 = work_tasks.create_work_task({"title": "two", "project_id": "P-1"})
        work_tasks.create_work_task({"title": "skip", "project_id": "P-1", "status": "cancelled"})
        work_tasks.update_work_task(t1["task_id"], {"status": "done"})
        detail = projects.get_project("P-1")
        self.assertEqual(detail["done_tasks"], 1)
        self.assertEqual(detail["non_cancelled_tasks"], 2)
        self.assertAlmostEqual(detail["progress"], 0.5)
        self.assertEqual(detail["task_counts"]["cancelled"], 1)
        self.assertEqual(len(detail["tasks"]), 3)

        updated = projects.update_project("P-1", {"status": "paused", "sort_order": 9, "repos": ["agent-bridge", "docs"]})
        self.assertEqual(updated["status"], "paused")
        self.assertEqual(updated["sort_order"], 9)
        self.assertEqual(updated["repos"], ["agent-bridge", "docs"])
        archived = projects.archive_project("P-1")
        self.assertEqual(archived["status"], "archived")
        self.assertTrue(archived["archived_at"])
        listed = projects.list_projects(status="archived", owner="ada", q="Bridge")
        self.assertEqual(len(listed), 1)
        self.assertEqual(t2["task_id"], "T-2")

    def test_work_task_subtasks_labels_links_relations_activity(self):
        projects.create_project({"name": "P"})
        parent = work_tasks.create_work_task(
            {"title": "parent", "project_id": "P-1", "labels": ["alpha"], "priority": "high"}
        )
        child = work_tasks.create_work_task({"title": "child", "parent_task_id": parent["task_id"]})
        self.assertEqual(child["parent_task_id"], parent["task_id"])
        with self.assertRaises(BridgeError):
            work_tasks.create_work_task({"title": "too deep", "parent_task_id": child["task_id"]})
        other = work_tasks.create_work_task({"title": "other"})
        work_tasks.add_relation(parent["task_id"], other["task_id"], kind="blocks")
        work_tasks.update_work_task(
            parent["task_id"],
            {"links": [{"kind": "mr", "title": "MR", "url": "https://example.com/mr/1"}]},
        )
        work_tasks.add_note(parent["task_id"], "started investigation", actor="ada")
        moved = work_tasks.move_work_task(parent["task_id"], status="in_progress")
        self.assertEqual(moved["status"], "in_progress")
        done = work_tasks.update_work_task(parent["task_id"], {"status": "done"})
        self.assertTrue(done["completed_at"])
        reopened = work_tasks.update_work_task(parent["task_id"], {"status": "review"})
        self.assertIsNone(reopened["completed_at"])
        detail = work_tasks.get_work_task(parent["task_id"])
        self.assertEqual(detail["labels"], ["alpha"])
        self.assertEqual(len(detail["subtasks"]), 1)
        self.assertEqual(detail["links"][0]["kind"], "mr")
        self.assertTrue(any(r["kind"] == "blocks" for r in detail["relations"]))
        events = [a["event"] for a in detail["activity"]]
        self.assertIn("created", events)
        self.assertIn("note", events)
        self.assertIn("status_changed", events)
        listed = work_tasks.list_work_tasks(label="alpha", group_by="status")
        self.assertEqual(len(listed["tasks"]), 1)
        self.assertIn("review", listed["groups"])
        standalone = work_tasks.list_work_tasks(unassigned_project=True)
        ids = {t["task_id"] for t in standalone["tasks"]}
        self.assertIn(other["task_id"], ids)

    def test_agent_task_linkage_auto_start_and_finish(self):
        os.environ["MOCK_CODEX_MODE"] = "ok"
        task = work_tasks.create_work_task({"title": "dispatch me"})
        self.assertEqual(task["status"], "todo")
        result = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="hello",
            cli="codex",
            worktree="none",
            work_task_id=task["task_id"],
        )
        self.wait_status(result["task_id"], "done")
        agent = db.get_task(result["task_id"])
        self.assertEqual(agent["work_task_id"], task["task_id"])
        detail = work_tasks.get_work_task(task["task_id"])
        self.assertEqual(detail["status"], "in_progress")
        events = [a["event"] for a in detail["activity"]]
        self.assertIn("agent_task_linked", events)
        self.assertIn("agent_task_finished", events)
        self.assertIn("status_changed", events)

        os.environ["AGENT_BRIDGE_TASK_AUTO_REVIEW_ON_AGENT_DONE"] = "1"
        task2 = work_tasks.create_work_task({"title": "review me", "status": "in_progress"})
        result2 = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="hello again",
            cli="codex",
            worktree="none",
            work_task_id=task2["task_id"],
        )
        self.wait_status(result2["task_id"], "done")
        reviewed = work_tasks.get_work_task(task2["task_id"])
        self.assertEqual(reviewed["status"], "review")

        os.environ["AGENT_BRIDGE_TASK_AUTO_START_ON_DISPATCH"] = "0"
        task3 = work_tasks.create_work_task({"title": "stay todo"})
        result3 = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="no auto start",
            cli="codex",
            worktree="none",
            dry_run=True,
            work_task_id=task3["task_id"],
        )
        stayed = work_tasks.get_work_task(task3["task_id"])
        self.assertEqual(stayed["status"], "todo")
        self.assertEqual(result3["work_task_id"], task3["task_id"])

        work_tasks.unlink_agent_task(task["task_id"], result["task_id"])
        self.assertIsNone(db.get_task(result["task_id"])["work_task_id"])
        work_tasks.link_agent_task(task["task_id"], result["task_id"])
        self.assertEqual(db.get_task(result["task_id"])["work_task_id"], task["task_id"])

    def test_reports(self):
        projects.create_project({"name": "R"})
        work_tasks.create_work_task({"title": "open", "project_id": "P-1", "status": "blocked"})
        done = work_tasks.create_work_task({"title": "done", "project_id": "P-1"})
        work_tasks.update_work_task(done["task_id"], {"status": "done"})
        ov = reports.overview()
        self.assertGreaterEqual(ov["active_projects"], 1)
        self.assertGreaterEqual(ov["blocked"], 1)
        tr = reports.tasks_report()
        self.assertIn("status_distribution", tr)
        self.assertIn("daily_completion_trend", tr)
        ar = reports.agent_tasks_report()
        self.assertIn("by_tool", ar)
        exported = reports.export_markdown(period="week")
        self.assertIn("Weekly digest", exported["markdown"])
        day = reports.export_markdown(period="day")
        self.assertIn("Daily digest", day["markdown"])


class DomainServerTests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        self.port = free_port()
        os.environ["AGENT_BRIDGE_PORT"] = str(self.port)
        self.httpd, self.thread = serve_in_thread("127.0.0.1", self.port)
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def test_rest_projects_work_tasks_reports_and_aliases(self):
        created = http_json("POST", self.base + "/projects", {"name": "REST", "repos": ["agent-bridge"]})
        self.assertEqual(created["project_id"], "P-1")
        listed = http_json("GET", self.base + "/projects?q=REST")
        self.assertEqual(len(listed["projects"]), 1)
        patched = http_json("PATCH", self.base + "/projects/P-1", {"status": "paused", "sort_order": 3})
        self.assertEqual(patched["status"], "paused")

        task = http_json("POST", self.base + "/work-tasks", {"title": "REST task", "project_id": "P-1"})
        self.assertEqual(task["task_id"], "T-1")
        shown = http_json("GET", self.base + "/work-tasks/T-1")
        self.assertEqual(shown["title"], "REST task")
        moved = http_json("PATCH", self.base + "/work-tasks/T-1", {"status": "in_progress"})
        self.assertEqual(moved["status"], "in_progress")
        note = http_json("POST", self.base + "/work-tasks/T-1/activity", {"note": "hello"})
        self.assertTrue(note["ok"])
        activity = http_json("GET", self.base + "/work-tasks/T-1/activity")
        self.assertTrue(any(a["event"] == "note" for a in activity["activity"]))

        os.environ["MOCK_CODEX_MODE"] = "hang"
        dispatched = http_json(
            "POST",
            self.base + "/work-tasks/T-1/dispatch",
            {
                "owner_bot": "owner-a",
                "repo": self.repo,
                "prompt": "hang",
                "cli": "codex",
                "worktree": "none",
            },
        )
        agent_id = dispatched["task_id"]
        self.wait_status(agent_id, {"running", "registered", "waiting_input"})
        alias_list = http_json("GET", self.base + "/agent-tasks")
        self.assertTrue(alias_list["ok"])
        alias_one = http_json("GET", self.base + f"/agent-tasks/{agent_id}")
        self.assertEqual(alias_one["task_id"], agent_id)
        linked = http_json("GET", self.base + "/work-tasks/T-1")
        self.assertTrue(any(a["task_id"] == agent_id for a in linked["agent_tasks"]))
        http_json("DELETE", self.base + f"/work-tasks/T-1/agent-tasks/{agent_id}")
        relink = http_json("POST", self.base + f"/work-tasks/T-1/agent-tasks/{agent_id}", {})
        self.assertTrue(any(a["task_id"] == agent_id for a in relink["agent_tasks"]))
        http_json("POST", self.base + f"/tasks/{agent_id}/stop", {})

        overview = http_json("GET", self.base + "/reports/overview")
        self.assertTrue(overview["ok"])
        self.assertIn("project_health", overview)
        tasks_rep = http_json("GET", self.base + "/reports/tasks")
        self.assertIn("status_distribution", tasks_rep)
        agent_rep = http_json("GET", self.base + "/reports/agent-tasks")
        self.assertIn("success_rate", agent_rep)
        export = http_json("GET", self.base + "/reports/export?format=markdown&period=week")
        self.assertIn("Weekly digest", export["markdown"])

        listing = http_json("GET", self.base + "/tasks")
        self.assertTrue(listing["ok"])
        health = http_json("GET", self.base + "/health")
        self.assertEqual(health["service"], "agent-bridge")
