"""CLI project/task/report/migrate commands and Feishu importer."""

from __future__ import annotations

import io
import json
import os
import unittest
from contextlib import redirect_stdout

from agent_bridge import db, migrate_feishu, work_tasks
from agent_bridge.cli import main
from tests.helpers import IsolatedEnv, ROOT

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "feishu")


def run_cli(argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = main(argv)
    return code, buf.getvalue()


class CliDomainTests(IsolatedEnv):
    def test_project_task_report_and_agent_task_alias(self):
        code, out = run_cli(["project", "create", "--name", "CLI Project", "--owner", "ada"])
        self.assertEqual(code, 0, out)
        created = json.loads(out)
        self.assertEqual(created["project_id"], "P-1")

        code, out = run_cli(["project", "list", "--owner", "ada"])
        self.assertEqual(code, 0, out)
        listed = json.loads(out)
        self.assertEqual(len(listed["projects"]), 1)

        code, out = run_cli(["project", "update", "P-1", "--status", "paused"])
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["status"], "paused")

        code, out = run_cli(["task", "create", "--title", "CLI task", "--project-id", "P-1", "--labels", "cli"])
        self.assertEqual(code, 0, out)
        task = json.loads(out)
        self.assertEqual(task["task_id"], "T-1")

        code, out = run_cli(["task", "move", "T-1", "--status", "in_progress"])
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["status"], "in_progress")

        code, out = run_cli(["task", "note", "T-1", "--note", "from cli"])
        self.assertEqual(code, 0, out)

        code, out = run_cli(["task", "show", "T-1"])
        self.assertEqual(code, 0, out)
        shown = json.loads(out)
        self.assertTrue(any(a["event"] == "note" for a in shown["activity"]))

        code, out = run_cli(["task", "list", "--project-id", "P-1"])
        self.assertEqual(code, 0, out)
        self.assertEqual(len(json.loads(out)["tasks"]), 1)

        code, out = run_cli(["report", "--format", "json"])
        self.assertEqual(code, 0, out)
        report = json.loads(out)
        self.assertIn("overview", report)

        code, out = run_cli(["report", "--format", "markdown", "--period", "week"])
        self.assertEqual(code, 0, out)
        self.assertIn("Weekly digest", out)

        os.environ["MOCK_CODEX_MODE"] = "ok"
        code, out = run_cli(
            [
                "dispatch",
                "--owner-bot",
                "owner-a",
                "--repo",
                self.repo,
                "--prompt",
                "cli dispatch",
                "--cli",
                "codex",
                "--worktree",
                "none",
                "--task",
                "T-1",
            ]
        )
        self.assertEqual(code, 0, out)
        dispatched = json.loads(out)
        self.wait_status(dispatched["task_id"], "done")
        self.assertEqual(db.get_task(dispatched["task_id"])["work_task_id"], "T-1")

        code, out = run_cli(["agent-task", "status", dispatched["task_id"]])
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["task_id"], dispatched["task_id"])

        code, out = run_cli(["project", "archive", "P-1"])
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["status"], "archived")

        code, out = run_cli(["project", "show", "P-1"])
        self.assertEqual(code, 0, out)

        code, out = run_cli(["task", "update", "T-1", "--priority", "high"])
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["priority"], "high")

        code, out = run_cli(
            [
                "task",
                "dispatch",
                "T-1",
                "--owner-bot",
                "owner-a",
                "--repo",
                self.repo,
                "--prompt",
                "task dispatch",
                "--cli",
                "codex",
                "--worktree",
                "none",
                "--dry-run",
            ]
        )
        self.assertEqual(code, 0, out)


class FeishuMigrateTests(IsolatedEnv):
    def test_status_and_priority_maps(self):
        self.assertEqual(migrate_feishu.map_status("待澄清")[0], "todo")
        self.assertEqual(migrate_feishu.map_status(["执行中"])[0], "in_progress")
        self.assertEqual(migrate_feishu.map_status("待验收")[0], "review")
        self.assertEqual(migrate_feishu.map_priority("紧急"), "urgent")
        self.assertEqual(migrate_feishu.map_priority(""), "normal")

    def test_dry_run_real_and_idempotent_second_run(self):
        dry = migrate_feishu.migrate(from_dir=FIXTURES, dry_run=True, include_inquiries=True)
        self.assertTrue(dry["ok"])
        self.assertIn("Feishu migration verification", dry["report"])
        self.assertEqual(dry["source_counts"]["work_tasks"], 4)
        self.assertEqual(work_tasks.list_work_tasks()["tasks"], [])

        first = migrate_feishu.migrate(from_dir=FIXTURES, dry_run=False, include_inquiries=True)
        self.assertEqual(first["tables"]["work_tasks"]["imported"], 4)
        self.assertEqual(first["tables"]["subtasks"]["imported"], 1)
        self.assertEqual(first["tables"]["inquiries"]["imported"], 1)
        self.assertGreaterEqual(first["project_count"], 2)
        self.assertGreaterEqual(first["parent_child"], 1)
        self.assertGreaterEqual(first["relations"], 1)
        tasks = work_tasks.list_work_tasks()["tasks"]
        self.assertEqual(len(tasks), 6)
        parent = [t for t in tasks if t["title"] == "实现登录页"][0]
        self.assertEqual(parent["status"], "todo")
        self.assertEqual(parent["legacy_status"], "待办")
        child = [t for t in tasks if t["title"] == "登录页验收清单"][0]
        self.assertEqual(child["parent_task_id"], parent["task_id"])
        inquiry = [t for t in tasks if t["title"] == "登录失败如何排查"][0]
        self.assertEqual(inquiry["source_kind"], "飞书会话")
        blocked = [t for t in tasks if t["title"] == "阻塞事项"][0]
        self.assertEqual(blocked["status"], "blocked")
        self.assertEqual(blocked["priority"], "urgent")
        callback = [t for t in tasks if t["title"] == "接入回调"][0]
        detail = work_tasks.get_work_task(callback["task_id"])
        self.assertTrue(any(link["kind"] == "related_project" for link in detail["links"]))

        second = migrate_feishu.migrate(from_dir=FIXTURES, dry_run=False, include_inquiries=True)
        self.assertEqual(second["tables"]["work_tasks"]["imported"], 0)
        self.assertEqual(second["tables"]["work_tasks"]["skipped"], 4)
        self.assertEqual(len(work_tasks.list_work_tasks()["tasks"]), 6)

        code, out = run_cli(["migrate", "feishu", "--from-dir", FIXTURES, "--dry-run"])
        self.assertEqual(code, 0, out)
        self.assertIn("source vs imported", out.lower() + out)

        code, out = run_cli(["migrate", "feishu", "--from-dir", FIXTURES, "--json"])
        self.assertEqual(code, 0, out)
        payload = json.loads(out)
        self.assertEqual(payload["tables"]["work_tasks"]["skipped"], 4)

    def test_no_inquiries_flag(self):
        result = migrate_feishu.migrate(from_dir=FIXTURES, include_inquiries=False)
        titles = {t["title"] for t in work_tasks.list_work_tasks()["tasks"]}
        self.assertNotIn("登录失败如何排查", titles)
        self.assertEqual(result["source_counts"]["inquiries"], 0)


class FixturePathTests(unittest.TestCase):
    def test_fixture_dir_exists(self):
        self.assertTrue(os.path.isdir(FIXTURES))
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "agent_bridge", "migrate_feishu.py")))
