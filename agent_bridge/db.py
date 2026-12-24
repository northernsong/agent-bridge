"""SQLite WAL storage for agent tasks, projects, work tasks, and related tables."""

from __future__ import annotations

import sqlite3
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from agent_bridge import config

SCHEMA_VERSION = 4

TASK_COLUMNS = (
    "task_id",
    "owner_bot",
    "purpose",
    "scenario",
    "cli",
    "model",
    "permission",
    "approval_policy",
    "repo_path",
    "worktree_path",
    "branch",
    "tmux_window",
    "runner_pid",
    "session_id",
    "turn_no",
    "status",
    "exit_code",
    "log_path",
    "attach_cmd",
    "takeover_cmd",
    "pending_request_id",
    "pending_method",
    "pending_path",
    "reply_path",
    "pending_since",
    "notified_turn",
    "notified_by",
    "created_at",
    "updated_at",
    "work_task_id",
    "notify_enabled",
)

CREATE_TASKS = """
CREATE TABLE IF NOT EXISTS tasks (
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
  work_task_id     TEXT,
  notify_enabled   INTEGER NOT NULL DEFAULT 1
)
"""

CREATE_EVENTS = """
CREATE TABLE IF NOT EXISTS task_events (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id     TEXT NOT NULL,
  turn_no     INTEGER NOT NULL,
  event       TEXT NOT NULL,
  detail      TEXT,
  created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
)
"""

CREATE_META = """
CREATE TABLE IF NOT EXISTS schema_meta (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
)
"""

MIGRATIONS: Sequence[Tuple[str, str]] = (
    ("approval_policy", "ALTER TABLE tasks ADD COLUMN approval_policy TEXT NOT NULL DEFAULT 'on-request'"),
    ("runner_pid", "ALTER TABLE tasks ADD COLUMN runner_pid INTEGER"),
    ("takeover_cmd", "ALTER TABLE tasks ADD COLUMN takeover_cmd TEXT"),
    ("pending_request_id", "ALTER TABLE tasks ADD COLUMN pending_request_id TEXT"),
    ("pending_method", "ALTER TABLE tasks ADD COLUMN pending_method TEXT"),
    ("pending_path", "ALTER TABLE tasks ADD COLUMN pending_path TEXT"),
    ("reply_path", "ALTER TABLE tasks ADD COLUMN reply_path TEXT"),
    ("pending_since", "ALTER TABLE tasks ADD COLUMN pending_since TEXT"),
    ("work_task_id", "ALTER TABLE tasks ADD COLUMN work_task_id TEXT"),
    ("notify_enabled", "ALTER TABLE tasks ADD COLUMN notify_enabled INTEGER NOT NULL DEFAULT 1"),
)

CREATE_PROJECTS = """
CREATE TABLE IF NOT EXISTS projects (
  project_id   TEXT PRIMARY KEY,
  name         TEXT NOT NULL,
  status       TEXT NOT NULL DEFAULT 'active',
  owner        TEXT,
  description  TEXT,
  start_at     TEXT,
  due_at       TEXT,
  sort_order   INTEGER NOT NULL DEFAULT 0,
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL,
  archived_at  TEXT
)
"""

CREATE_PROJECT_REPOS = """
CREATE TABLE IF NOT EXISTS project_repos (
  project_id  TEXT NOT NULL,
  repo_name   TEXT NOT NULL,
  PRIMARY KEY (project_id, repo_name)
)
"""

CREATE_WORK_TASKS = """
CREATE TABLE IF NOT EXISTS work_tasks (
  task_id          TEXT PRIMARY KEY,
  project_id       TEXT,
  parent_task_id   TEXT,
  title            TEXT NOT NULL,
  status           TEXT NOT NULL DEFAULT 'todo',
  legacy_status    TEXT,
  priority         TEXT NOT NULL DEFAULT 'normal',
  type             TEXT,
  tracker          TEXT,
  assignee         TEXT,
  description      TEXT,
  body             TEXT,
  plan             TEXT,
  scope            TEXT,
  current_step     TEXT,
  next_step        TEXT,
  blocked_reason   TEXT,
  result_summary   TEXT,
  verification     TEXT,
  review_note      TEXT,
  repo_note        TEXT,
  result_path      TEXT,
  source           TEXT,
  source_kind      TEXT,
  created_by       TEXT,
  due_at           TEXT,
  last_progress_at TEXT,
  sort_order       INTEGER NOT NULL DEFAULT 0,
  legacy_no        TEXT,
  legacy_meta      TEXT,
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL,
  completed_at     TEXT
)
"""

CREATE_WORK_TASK_LABELS = """
CREATE TABLE IF NOT EXISTS work_task_labels (
  task_id  TEXT NOT NULL,
  label    TEXT NOT NULL,
  PRIMARY KEY (task_id, label)
)
"""

CREATE_TASK_LINKS = """
CREATE TABLE IF NOT EXISTS task_links (
  link_id     INTEGER PRIMARY KEY AUTOINCREMENT,
  owner_kind  TEXT NOT NULL,
  owner_id    TEXT NOT NULL,
  kind        TEXT NOT NULL,
  title       TEXT,
  url         TEXT NOT NULL
)
"""

CREATE_TASK_RELATIONS = """
CREATE TABLE IF NOT EXISTS task_relations (
  task_id          TEXT NOT NULL,
  related_task_id  TEXT NOT NULL,
  kind             TEXT NOT NULL DEFAULT 'related',
  PRIMARY KEY (task_id, related_task_id, kind)
)
"""

CREATE_TASK_ACTIVITY = """
CREATE TABLE IF NOT EXISTS task_activity (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id     TEXT NOT NULL,
  actor       TEXT,
  event       TEXT NOT NULL,
  detail      TEXT,
  created_at  TEXT NOT NULL
)
"""

CREATE_MIGRATION_SOURCES = """
CREATE TABLE IF NOT EXISTS migration_sources (
  source            TEXT NOT NULL,
  source_table      TEXT NOT NULL,
  source_record_id  TEXT NOT NULL,
  target_kind       TEXT NOT NULL,
  target_id         TEXT NOT NULL,
  imported_at       TEXT NOT NULL,
  PRIMARY KEY (source, source_table, source_record_id)
)
"""

V3_TABLES = (
    CREATE_PROJECTS,
    CREATE_PROJECT_REPOS,
    CREATE_WORK_TASKS,
    CREATE_WORK_TASK_LABELS,
    CREATE_TASK_LINKS,
    CREATE_TASK_RELATIONS,
    CREATE_TASK_ACTIVITY,
    CREATE_MIGRATION_SOURCES,
)

V3_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_tasks_work_task ON tasks(work_task_id)",
    "CREATE INDEX IF NOT EXISTS idx_work_tasks_project ON work_tasks(project_id)",
    "CREATE INDEX IF NOT EXISTS idx_work_tasks_parent ON work_tasks(parent_task_id)",
    "CREATE INDEX IF NOT EXISTS idx_work_tasks_status ON work_tasks(status)",
    "CREATE INDEX IF NOT EXISTS idx_task_links_owner ON task_links(owner_kind, owner_id)",
    "CREATE INDEX IF NOT EXISTS idx_task_activity_task ON task_activity(task_id)",
)


def connect(path: Optional[str] = None) -> sqlite3.Connection:
    db = path or config.db_path()
    con = sqlite3.connect(db, timeout=5, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=5000")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def _table_columns(con: sqlite3.Connection, table: str) -> List[str]:
    return [row[1] for row in con.execute(f"PRAGMA table_info({table})").fetchall()]


def init_db(path: Optional[str] = None) -> None:
    config.ensure_runtime_dirs()
    con = connect(path)
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute(CREATE_TASKS)
        con.execute(CREATE_EVENTS)
        con.execute(CREATE_META)
        cols = set(_table_columns(con, "tasks"))
        for name, sql in MIGRATIONS:
            if name not in cols:
                con.execute(sql)
        cols = set(_table_columns(con, "tasks"))
        # Recreate CHECK constraint if an older preview table allowed extra states.
        row = con.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='tasks'"
        ).fetchone()
        sql = (row[0] if row else "") or ""
        if "lost" not in sql or "waiting_input" not in sql or "session_id" not in cols:
            _rebuild_tasks_table(con)
        cols = set(_table_columns(con, "tasks"))
        for name, migrate_sql in MIGRATIONS:
            if name not in cols:
                con.execute(migrate_sql)
        con.execute("CREATE INDEX IF NOT EXISTS idx_tasks_session ON tasks(session_id)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_tasks_owner_status ON tasks(owner_bot, status)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_events_task ON task_events(task_id, turn_no)")
        for sql in V3_TABLES:
            con.execute(sql)
        cols = set(_table_columns(con, "tasks"))
        if "work_task_id" not in cols:
            con.execute("ALTER TABLE tasks ADD COLUMN work_task_id TEXT")
        cols = set(_table_columns(con, "tasks"))
        if "notify_enabled" not in cols:
            con.execute("ALTER TABLE tasks ADD COLUMN notify_enabled INTEGER NOT NULL DEFAULT 1")
        for sql in V3_INDEXES:
            con.execute(sql)
        con.execute(
            "INSERT OR REPLACE INTO schema_meta(key, value) VALUES ('version', ?)",
            (str(SCHEMA_VERSION),),
        )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def _rebuild_tasks_table(con: sqlite3.Connection) -> None:
    cols = _table_columns(con, "tasks")
    con.execute("ALTER TABLE tasks RENAME TO tasks_old")
    con.execute(CREATE_TASKS)
    dest_cols = [c for c in TASK_COLUMNS if c in cols or c in _table_columns(con, "tasks")]
    available = [c for c in dest_cols if c in cols]
    if available:
        joined = ", ".join(available)
        con.execute(f"INSERT INTO tasks ({joined}) SELECT {joined} FROM tasks_old")
    con.execute("DROP TABLE tasks_old")
    con.execute("CREATE INDEX IF NOT EXISTS idx_tasks_session ON tasks(session_id)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_tasks_owner_status ON tasks(owner_bot, status)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_tasks_work_task ON tasks(work_task_id)")


def row_to_dict(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    return {k: row[k] for k in row.keys()}


def get_task(task_id: str, path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    con = connect(path)
    try:
        row = con.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        return row_to_dict(row)
    finally:
        con.close()


def get_task_by_session(session_id: str, path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    con = connect(path)
    try:
        row = con.execute(
            "SELECT * FROM tasks WHERE session_id=? ORDER BY created_at DESC LIMIT 1",
            (session_id,),
        ).fetchone()
        return row_to_dict(row)
    finally:
        con.close()


def list_tasks(
    owner_bot: Optional[str] = None,
    running_only: bool = False,
    path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    clauses = ["1=1"]
    params: List[Any] = []
    if owner_bot:
        clauses.append("owner_bot=?")
        params.append(owner_bot)
    if running_only:
        clauses.append("status IN ('registered','running','waiting_input')")
    sql = "SELECT * FROM tasks WHERE " + " AND ".join(clauses) + " ORDER BY created_at, task_id"
    con = connect(path)
    try:
        rows = con.execute(sql, params).fetchall()
        return [row_to_dict(r) for r in rows]  # type: ignore[misc]
    finally:
        con.close()


def insert_task(
    fields: Dict[str, Any],
    path: Optional[str] = None,
    notify_enabled: bool = True,
) -> None:
    payload = dict(fields)
    if "notify_enabled" in payload:
        payload["notify_enabled"] = 0 if not payload["notify_enabled"] else 1
    else:
        payload["notify_enabled"] = 0 if not notify_enabled else 1
    keys = [k for k in payload.keys()]
    placeholders = ", ".join("?" for _ in keys)
    sql = f"INSERT INTO tasks ({', '.join(keys)}) VALUES ({placeholders})"
    con = connect(path)
    try:
        con.execute(sql, [payload[k] for k in keys])
    finally:
        con.close()


def update_task(task_id: str, fields: Dict[str, Any], path: Optional[str] = None) -> None:
    if not fields:
        return
    assignments = ", ".join(f"{k}=?" for k in fields.keys())
    sql = (
        f"UPDATE tasks SET {assignments}, updated_at=datetime('now','localtime') "
        "WHERE task_id=?"
    )
    con = connect(path)
    try:
        con.execute(sql, list(fields.values()) + [task_id])
    finally:
        con.close()


def update_task_if_status(
    task_id: str,
    fields: Dict[str, Any],
    statuses: Iterable[str],
    path: Optional[str] = None,
) -> int:
    status_list = list(statuses)
    assignments = ", ".join(f"{k}=?" for k in fields.keys())
    placeholders = ", ".join("?" for _ in status_list)
    sql = (
        f"UPDATE tasks SET {assignments}, updated_at=datetime('now','localtime') "
        f"WHERE task_id=? AND status IN ({placeholders})"
    )
    con = connect(path)
    try:
        cur = con.execute(sql, list(fields.values()) + [task_id] + status_list)
        return cur.rowcount
    finally:
        con.close()


def now_local() -> str:
    import datetime

    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def schema_version(path: Optional[str] = None) -> int:
    con = connect(path)
    try:
        row = con.execute("SELECT value FROM schema_meta WHERE key='version'").fetchone()
        if not row:
            return 0
        try:
            return int(row[0])
        except (TypeError, ValueError):
            return 0
    finally:
        con.close()


def allocate_prefixed_id(prefix: str, table: str, column: str, path: Optional[str] = None) -> str:
    """Allocate the next monotonic ID like P-1 / T-1 from the max numeric suffix."""
    if table not in ("projects", "work_tasks"):
        raise ValueError(f"unsupported id table: {table}")
    if column not in ("project_id", "task_id"):
        raise ValueError(f"unsupported id column: {column}")
    like = prefix + "%"
    start = len(prefix) + 1
    con = connect(path)
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            f"SELECT COALESCE(MAX(CAST(substr({column}, ?) AS INTEGER)), 0) + 1 "
            f"FROM {table} WHERE {column} LIKE ?",
            (start, like),
        ).fetchone()
        nxt = int(row[0] if row else 1)
        con.execute("COMMIT")
        return f"{prefix}{nxt}"
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def allocate_project_id(path: Optional[str] = None) -> str:
    return allocate_prefixed_id("P-", "projects", "project_id", path=path)


def allocate_work_task_id(path: Optional[str] = None) -> str:
    return allocate_prefixed_id("T-", "work_tasks", "task_id", path=path)


def allocate_task_id(day: str, path: Optional[str] = None) -> str:
    prefix = f"t-{day}-"
    con = connect(path)
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            "SELECT COALESCE(MAX(CAST(substr(task_id, 12) AS INTEGER)), 0) + 1 "
            "FROM tasks WHERE task_id LIKE ?",
            (prefix + "%",),
        ).fetchone()
        nxt = int(row[0] if row else 1)
        con.execute("COMMIT")
        return f"{prefix}{nxt:03d}"
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def add_event(
    task_id: str,
    turn_no: int,
    event: str,
    detail: Optional[str] = None,
    path: Optional[str] = None,
) -> None:
    con = connect(path)
    try:
        con.execute(
            "INSERT INTO task_events(task_id, turn_no, event, detail) VALUES (?, ?, ?, ?)",
            (task_id, turn_no, event, detail),
        )
    finally:
        con.close()


def list_events(task_id: str, path: Optional[str] = None) -> List[Dict[str, Any]]:
    con = connect(path)
    try:
        rows = con.execute(
            "SELECT * FROM task_events WHERE task_id=? ORDER BY id",
            (task_id,),
        ).fetchall()
        return [row_to_dict(r) for r in rows]  # type: ignore[misc]
    finally:
        con.close()


def claim_terminal_notify(
    task_id: str,
    turn_no: int,
    notified_by: str,
    path: Optional[str] = None,
) -> bool:
    """Return True if this caller won the right to send the terminal webhook."""
    con = connect(path)
    try:
        con.execute("BEGIN IMMEDIATE")
        cur = con.execute(
            "UPDATE tasks SET notified_turn=?, notified_by=?, "
            "updated_at=datetime('now','localtime') "
            "WHERE task_id=? AND notified_turn < ?",
            (turn_no, notified_by, task_id, turn_no),
        )
        won = cur.rowcount == 1
        if won:
            con.execute(
                "INSERT INTO task_events(task_id, turn_no, event, detail) VALUES (?, ?, 'forwarded', ?)",
                (task_id, turn_no, notified_by),
            )
        con.execute("COMMIT")
        return won
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def counts_by_status(path: Optional[str] = None) -> Dict[str, int]:
    con = connect(path)
    try:
        rows = con.execute("SELECT status, COUNT(*) AS n FROM tasks GROUP BY status").fetchall()
        out = {status: 0 for status in config.ALL_STATUSES}
        for row in rows:
            out[row["status"]] = int(row["n"])
        return out
    finally:
        con.close()


def db_ok(path: Optional[str] = None) -> bool:
    try:
        con = connect(path)
        try:
            con.execute("SELECT 1 FROM tasks LIMIT 1").fetchone()
            return True
        finally:
            con.close()
    except sqlite3.Error:
        return False
