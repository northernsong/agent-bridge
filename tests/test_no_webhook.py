"""Task-level notify_enabled / --no-webhook skips webhook and notify_script."""

from __future__ import annotations

import io
import json
import os
import sqlite3
import unittest
from contextlib import redirect_stdout
from typing import Any, Dict, List
from unittest import mock

from agent_bridge import config, core, db, notify, work_tasks
from agent_bridge.cli import main
from agent_bridge.server import serve_in_thread
from tests.helpers import IsolatedEnv, free_port
from tests.test_server import http_json


V3_TASKS = """
CREATE TABLE tasks (
  task_id          TEXT PRIMARY KEY,
  owner_bot        TEXT NOT NULL,
  purpose          TEXT,
  scenario         TEXT,
  cli              TEXT NOT NULL,
  model            TEXT,
  permission       TEXT NOT NULL DEFAULT 'default',
  approval_policy  TEXT NOT NULL DEFAULT 'on-request',
  repo_path        TEXT NOT NULL,
  worktree_path    TEXT,
  branch           TEXT,
  tmux_window      TEXT,
  runner_pid       INTEGER,
  session_id       TEXT,
  turn_no          INTEGER NOT NULL DEFAULT 1,
  status           TEXT NOT NULL DEFAULT 'registered'
                   CHECK (status IN ('registered','running','waiting_input',
                                     'done','failed','stopped','lost')),
  exit_code        INTEGER,
  log_path         TEXT,
  attach_cmd       TEXT,
  takeover_cmd     TEXT,
  pending_request_id TEXT,
  pending_method   TEXT,
  pending_path     TEXT,
  reply_path       TEXT,
  pending_since    TEXT,
  notified_turn    INTEGER NOT NULL DEFAULT 0,
  notified_by      TEXT,
  created_at       TEXT NOT NULL DEFAULT (datetime('now','localtime')),
  updated_at       TEXT NOT NULL DEFAULT (datetime('now','localtime')),
  work_task_id     TEXT
)
"""


def run_cli(argv: List[str]) -> tuple:
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = main(argv)
    return code, buf.getvalue()


class SchemaV4MigrationTests(IsolatedEnv):
    def test_v3_database_adds_notify_enabled_default_on(self) -> None:
        path = os.path.join(self.dispatch_home, "v3.db")
        con = sqlite3.connect(path)
        con.execute(V3_TASKS)
        con.execute(
            "CREATE TABLE task_events (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL, turn_no INTEGER NOT NULL, event TEXT NOT NULL, detail TEXT, created_at TEXT)"
        )
        con.execute("CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        con.execute("INSERT INTO schema_meta(key, value) VALUES ('version', '3')")
        con.execute(
            "INSERT INTO tasks(task_id, owner_bot, cli, repo_path, status) VALUES (?, ?, ?, ?, ?)",
            ("t-20261222-001", "owner-a", "codex", self.repo, "done"),
        )
        con.commit()
        con.close()

        db.init_db(path)
        self.assertEqual(db.schema_version(path), 4)
        con = db.connect(path)
        cols = [r[1] for r in con.execute("PRAGMA table_info(tasks)").fetchall()]
        row = con.execute(
            "SELECT notify_enabled FROM tasks WHERE task_id=?",
            ("t-20261222-001",),
        ).fetchone()
        con.close()
        self.assertIn("notify_enabled", cols)
        self.assertEqual(row["notify_enabled"], 1)

        db.init_db(path)
        self.assertEqual(db.schema_version(path), 4)


class NoWebhookSkipTests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        os.environ.pop("AGENT_DISPATCH_WEBHOOK_URL", None)
        os.environ.pop("AGENT_DISPATCH_WEBHOOK_AUTH", None)
        self.marker = os.path.join(self.home, "notify-script-ran")
        script = os.path.join(self.home, "notify.sh")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\n")
            fh.write(f"echo ran >> {self.marker}\n")
        os.chmod(script, 0o755)
        os.environ["AGENT_DISPATCH_NOTIFY"] = script
        config.write_config(
            {
                "webhook_url": "https://global.example.test/hook",
                "webhook_auth": "global-secret",
                "notify_script": script,
            }
        )
        self.posts: List[Dict[str, Any]] = []

    def _insert(self, task_id: str, notify_enabled: int) -> Dict[str, Any]:
        db.insert_task(
            {
                "task_id": task_id,
                "owner_bot": "owner-a",
                "cli": "codex",
                "repo_path": self.repo,
                "status": "waiting_input",
                "turn_no": 1,
                "notify_enabled": notify_enabled,
            }
        )
        task = db.get_task(task_id)
        assert task is not None
        return task

    def test_send_waiting_skips_webhook_and_notify_script(self) -> None:
        task = self._insert("t-20261222-101", 0)

        def boom(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("webhook should not be called")

        with mock.patch("urllib.request.urlopen", side_effect=boom):
            result = notify.send_waiting(task, "approval", "need approval")
        self.assertEqual(result, "skipped:no_webhook")
        self.assertFalse(os.path.exists(self.marker))

    def test_send_terminal_skips_webhook_and_notify_script(self) -> None:
        db.insert_task(
            {
                "task_id": "t-20261222-102",
                "owner_bot": "owner-a",
                "cli": "codex",
                "repo_path": self.repo,
                "status": "done",
                "turn_no": 1,
                "notify_enabled": 0,
            }
        )
        task = db.get_task("t-20261222-102")

        def boom(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("webhook should not be called")

        with mock.patch("urllib.request.urlopen", side_effect=boom):
            result = notify.send_terminal(task, "done", 0)
        self.assertEqual(result["delivery"], "skipped:no_webhook")
        self.assertFalse(os.path.exists(self.marker))
        events = db.list_events("t-20261222-102")
        details = [item.get("detail") or "" for item in events]
        self.assertTrue(any("skipped:no_webhook" in detail for detail in details))

    def test_enabled_task_still_posts_webhook(self) -> None:
        task = self._insert("t-20261222-103", 1)
        captured: Dict[str, Any] = {}

        class _Resp:
            status = 200

            def __enter__(self) -> "_Resp":
                return self

            def __exit__(self, *args: Any) -> bool:
                return False

        def fake_urlopen(req: Any, timeout: float = 10) -> _Resp:
            captured["url"] = req.full_url
            return _Resp()

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            result = notify.send_waiting(task, "approval", "need approval")
        self.assertEqual(result, "webhook http=200")
        self.assertEqual(captured["url"], "https://global.example.test/hook")
        self.assertFalse(os.path.exists(self.marker))


class NoWebhookDispatchTests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        os.environ.pop("AGENT_DISPATCH_WEBHOOK_URL", None)
        os.environ["MOCK_CODEX_MODE"] = "ok"

    def test_core_dispatch_stores_notify_enabled_false(self) -> None:
        result = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="no webhook",
            cli="codex",
            worktree="none",
            notify_enabled=False,
        )
        task = db.get_task(result["task_id"])
        self.assertEqual(task["notify_enabled"], 0)
        self.wait_status(result["task_id"], "done")

    def test_cli_dispatch_no_webhook_flag(self) -> None:
        code, out = run_cli(
            [
                "dispatch",
                "--owner-bot",
                "owner-a",
                "--repo",
                self.repo,
                "--prompt",
                "cli no webhook",
                "--cli",
                "codex",
                "--worktree",
                "none",
                "--no-webhook",
            ]
        )
        self.assertEqual(code, 0, out)
        payload = json.loads(out)
        task = db.get_task(payload["task_id"])
        self.assertEqual(task["notify_enabled"], 0)
        self.wait_status(payload["task_id"], "done")

    def test_cli_agent_task_dispatch_no_webhook_flag(self) -> None:
        code, out = run_cli(
            [
                "agent-task",
                "dispatch",
                "--owner-bot",
                "owner-a",
                "--repo",
                self.repo,
                "--prompt",
                "agent-task no webhook",
                "--cli",
                "codex",
                "--worktree",
                "none",
                "--no-webhook",
            ]
        )
        self.assertEqual(code, 0, out)
        payload = json.loads(out)
        self.assertEqual(db.get_task(payload["task_id"])["notify_enabled"], 0)
        self.wait_status(payload["task_id"], "done")

    def test_cli_task_dispatch_no_webhook_flag(self) -> None:
        created = work_tasks.create_work_task({"title": "bind no webhook"})
        code, out = run_cli(
            [
                "task",
                "dispatch",
                created["task_id"],
                "--owner-bot",
                "owner-a",
                "--repo",
                self.repo,
                "--prompt",
                "work task no webhook",
                "--cli",
                "codex",
                "--worktree",
                "none",
                "--no-webhook",
            ]
        )
        self.assertEqual(code, 0, out)
        payload = json.loads(out)
        self.assertEqual(db.get_task(payload["task_id"])["notify_enabled"], 0)
        self.wait_status(payload["task_id"], "done")

    def test_resume_preserves_notify_enabled(self) -> None:
        result = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="resume keeps flag",
            cli="codex",
            worktree="none",
            notify_enabled=False,
        )
        task_id = result["task_id"]
        self.wait_status(task_id, "done")
        self.assertEqual(db.get_task(task_id)["notify_enabled"], 0)
        resumed = core.resume(task_id=task_id, prompt="continue")
        self.assertEqual(resumed["turn_no"], 2)
        self.wait_status(task_id, "done")
        self.assertEqual(db.get_task(task_id)["notify_enabled"], 0)

    def test_core_stop_skips_callbacks_when_notify_disabled(self) -> None:
        os.environ["MOCK_CODEX_MODE"] = "hang"
        marker = os.path.join(self.home, "stop-notify-ran")
        script = os.path.join(self.home, "stop-notify.sh")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\n")
            fh.write(f"echo ran >> {marker}\n")
        os.chmod(script, 0o755)
        os.environ["AGENT_DISPATCH_NOTIFY"] = script
        config.write_config({"webhook_url": "https://global.example.test/hook", "notify_script": script})
        result = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="hang then stop",
            cli="codex",
            worktree="none",
            notify_enabled=False,
        )
        task_id = result["task_id"]
        self.wait_status(task_id, {"running", "registered", "waiting_input"})

        def boom(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("webhook should not be called")

        with mock.patch("urllib.request.urlopen", side_effect=boom):
            stopped = core.stop(task_id, force=True)
        self.assertEqual(stopped["status"], "stopped")
        self.assertFalse(os.path.exists(marker))
        events = db.list_events(task_id)
        details = [item.get("detail") or "" for item in events]
        self.assertTrue(any("skipped:no_webhook" in detail for detail in details))


class NoWebhookHttpTests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        self.port = free_port()
        os.environ["AGENT_BRIDGE_PORT"] = str(self.port)
        os.environ["MOCK_CODEX_MODE"] = "ok"
        self.httpd, self.thread = serve_in_thread("127.0.0.1", self.port)
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def test_post_tasks_notify_enabled_false(self) -> None:
        created = http_json(
            "POST",
            self.base + "/tasks",
            {
                "owner_bot": "owner-a",
                "repo": self.repo,
                "prompt": "http no webhook",
                "cli": "codex",
                "worktree": "none",
                "notify_enabled": False,
            },
        )
        task = db.get_task(created["task_id"])
        self.assertEqual(task["notify_enabled"], 0)
        self.wait_status(created["task_id"], "done")

    def test_work_task_dispatch_notify_enabled_false(self) -> None:
        created = http_json("POST", self.base + "/work-tasks", {"title": "http bind"})
        dispatched = http_json(
            "POST",
            self.base + f"/work-tasks/{created['task_id']}/dispatch",
            {
                "owner_bot": "owner-a",
                "repo": self.repo,
                "prompt": "work http no webhook",
                "cli": "codex",
                "worktree": "none",
                "notify_enabled": False,
            },
        )
        task = db.get_task(dispatched["task_id"])
        self.assertEqual(task["notify_enabled"], 0)
        self.wait_status(dispatched["task_id"], "done")


if __name__ == "__main__":
    unittest.main()
