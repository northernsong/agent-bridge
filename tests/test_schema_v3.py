"""Schema v2 → v3 migration and ID generators."""

from __future__ import annotations

import os
import sqlite3
import unittest

from agent_bridge import db
from tests.helpers import IsolatedEnv


V2_TASKS = """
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
  updated_at       TEXT NOT NULL DEFAULT (datetime('now','localtime'))
)
"""


class SchemaV3Tests(IsolatedEnv):
    def test_v2_database_upgrades_in_place(self):
        path = os.path.join(self.dispatch_home, "v2.db")
        con = sqlite3.connect(path)
        con.execute(V2_TASKS)
        con.execute(
            "CREATE TABLE task_events (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL, turn_no INTEGER NOT NULL, event TEXT NOT NULL, detail TEXT, created_at TEXT)"
        )
        con.execute("CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        con.execute("INSERT INTO schema_meta(key, value) VALUES ('version', '2')")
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
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        row = con.execute(
            "SELECT task_id, status, work_task_id, notify_enabled FROM tasks WHERE task_id=?",
            ("t-20261222-001",),
        ).fetchone()
        con.close()
        self.assertIn("work_task_id", cols)
        self.assertIn("notify_enabled", cols)
        for name in (
            "projects",
            "project_repos",
            "work_tasks",
            "work_task_labels",
            "task_links",
            "task_relations",
            "task_activity",
            "migration_sources",
        ):
            self.assertIn(name, tables)
        self.assertEqual(row["status"], "done")
        self.assertIsNone(row["work_task_id"])
        self.assertEqual(row["notify_enabled"], 1)

        db.init_db(path)
        self.assertEqual(db.schema_version(path), 4)

    def test_prefixed_ids_are_monotonic(self):
        first_p = db.allocate_project_id()
        con = db.connect()
        now = db.now_local()
        con.execute(
            "INSERT INTO projects(project_id, name, status, sort_order, created_at, updated_at) VALUES (?, ?, ?, 0, ?, ?)",
            (first_p, "one", "active", now, now),
        )
        con.close()
        second_p = db.allocate_project_id()
        self.assertEqual(first_p, "P-1")
        self.assertEqual(second_p, "P-2")
        first_t = db.allocate_work_task_id()
        self.assertEqual(first_t, "T-1")


if __name__ == "__main__":
    unittest.main()
