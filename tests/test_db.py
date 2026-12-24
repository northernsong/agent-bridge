"""SQLite schema, state transitions, and terminal callback deduplication."""

from __future__ import annotations

import os
import unittest

from agent_bridge import db, notify
from tests.helpers import IsolatedEnv


class DbTests(IsolatedEnv):
    def test_schema_and_status_check(self):
        db.insert_task(
            {
                "task_id": "t-20261222-001",
                "owner_bot": "owner-a",
                "cli": "codex",
                "repo_path": self.repo,
                "status": "registered",
            }
        )
        task = db.get_task("t-20261222-001")
        self.assertEqual(task["status"], "registered")
        db.update_task("t-20261222-001", {"status": "running"})
        db.update_task("t-20261222-001", {"status": "waiting_input"})
        db.update_task("t-20261222-001", {"status": "done", "exit_code": 0})
        self.assertEqual(db.get_task("t-20261222-001")["status"], "done")
        with self.assertRaises(Exception):
            db.update_task("t-20261222-001", {"status": "killed"})

    def test_events_and_allocate_id(self):
        first = db.allocate_task_id("20261222")
        db.insert_task(
            {
                "task_id": first,
                "owner_bot": "owner-a",
                "cli": "grok",
                "repo_path": self.repo,
            }
        )
        second = db.allocate_task_id("20261222")
        self.assertEqual(first, "t-20261222-001")
        self.assertEqual(second, "t-20261222-002")
        db.add_event(first, 1, "dispatch", "grok")
        events = db.list_events(first)
        self.assertEqual(events[0]["event"], "dispatch")

    def test_terminal_dedup_by_turn(self):
        db.insert_task(
            {
                "task_id": "t-20261222-009",
                "owner_bot": "owner-a",
                "cli": "grok",
                "repo_path": self.repo,
                "turn_no": 1,
                "status": "done",
                "notified_turn": 0,
            }
        )
        task = db.get_task("t-20261222-009")
        first = notify.send_terminal(task, "done", 0, notified_by="runner")
        second = notify.send_terminal(task, "done", 0, notified_by="native")
        self.assertFalse(first["deduped"])
        self.assertTrue(second["deduped"])
        fresh = db.get_task("t-20261222-009")
        self.assertEqual(fresh["notified_turn"], 1)
        db.update_task("t-20261222-009", {"turn_no": 2, "status": "done"})
        third = notify.send_terminal(db.get_task("t-20261222-009"), "done", 0)
        self.assertFalse(third["deduped"])
        self.assertEqual(db.get_task("t-20261222-009")["notified_turn"], 2)

    def test_migration_adds_missing_columns(self):
        path = os.path.join(self.dispatch_home, "legacy.db")
        import sqlite3

        con = sqlite3.connect(path)
        con.execute(
            "CREATE TABLE tasks (task_id TEXT PRIMARY KEY, owner_bot TEXT NOT NULL, cli TEXT NOT NULL, repo_path TEXT NOT NULL, status TEXT)"
        )
        con.commit()
        con.close()
        db.init_db(path)
        con = db.connect(path)
        cols = [r[1] for r in con.execute("PRAGMA table_info(tasks)").fetchall()]
        con.close()
        self.assertIn("approval_policy", cols)
        self.assertIn("notified_turn", cols)
        self.assertIn("pending_method", cols)
        self.assertIn("notify_enabled", cols)


if __name__ == "__main__":
    unittest.main()
