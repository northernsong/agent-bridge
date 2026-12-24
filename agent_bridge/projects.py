"""Project domain: CRUD, repo/link management, and computed progress."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from agent_bridge import db
from agent_bridge.errors import BridgeError

PROJECT_STATUSES = ("planned", "active", "paused", "done", "archived")
LINK_KINDS = ("doc", "delivery", "result", "source", "mr", "jira", "related_project", "other")
WORK_TASK_STATUSES = ("todo", "in_progress", "blocked", "review", "done", "on_hold", "cancelled")
OPEN_WORK_STATUSES = ("todo", "in_progress", "blocked", "review", "on_hold")
AGENT_ACTIVE_STATUSES = ("registered", "running", "waiting_input")

PROJECT_FIELDS = (
    "name",
    "status",
    "owner",
    "description",
    "start_at",
    "due_at",
    "sort_order",
)


def _require_status(status: str) -> str:
    if status not in PROJECT_STATUSES:
        raise BridgeError(
            "bad_args",
            f"invalid project status: {status} (supports {', '.join(PROJECT_STATUSES)})",
            exit_code=2,
        )
    return status


def _row(con, project_id: str) -> Optional[Dict[str, Any]]:
    row = con.execute("SELECT * FROM projects WHERE project_id=?", (project_id,)).fetchone()
    return db.row_to_dict(row)


def get_project_row(project_id: str, path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    db.init_db(path)
    con = db.connect(path)
    try:
        return _row(con, project_id)
    finally:
        con.close()


def require_project(project_id: str, path: Optional[str] = None) -> Dict[str, Any]:
    project = get_project_row(project_id, path=path)
    if not project:
        raise BridgeError("not_found", f"project not found: {project_id}", exit_code=5, http_status=404)
    return project


def list_repos(project_id: str, path: Optional[str] = None) -> List[str]:
    con = db.connect(path)
    try:
        rows = con.execute(
            "SELECT repo_name FROM project_repos WHERE project_id=? ORDER BY repo_name",
            (project_id,),
        ).fetchall()
        return [row["repo_name"] for row in rows]
    finally:
        con.close()


def list_links(owner_kind: str, owner_id: str, path: Optional[str] = None) -> List[Dict[str, Any]]:
    con = db.connect(path)
    try:
        rows = con.execute(
            "SELECT * FROM task_links WHERE owner_kind=? AND owner_id=? ORDER BY link_id",
            (owner_kind, owner_id),
        ).fetchall()
        return [db.row_to_dict(r) for r in rows]  # type: ignore[misc]
    finally:
        con.close()


def _normalize_repos(repos: Any) -> List[str]:
    if repos is None:
        return []
    if isinstance(repos, str):
        items = [p.strip() for p in repos.split(",") if p.strip()]
        return items
    if isinstance(repos, (list, tuple)):
        out = []
        for item in repos:
            if isinstance(item, dict):
                name = str(item.get("repo_name") or item.get("name") or "").strip()
            else:
                name = str(item or "").strip()
            if name:
                out.append(name)
        return out
    raise BridgeError("bad_args", "repos must be a list of names", exit_code=2)


def _normalize_links(links: Any) -> List[Dict[str, Any]]:
    if links is None:
        return []
    if not isinstance(links, (list, tuple)):
        raise BridgeError("bad_args", "links must be a list", exit_code=2)
    out = []
    for item in links:
        if not isinstance(item, dict):
            raise BridgeError("bad_args", "each link must be an object", exit_code=2)
        url = str(item.get("url") or "").strip()
        if not url:
            raise BridgeError("bad_args", "link url is required", exit_code=2)
        kind = str(item.get("kind") or "other").strip() or "other"
        if kind not in LINK_KINDS:
            raise BridgeError("bad_args", f"invalid link kind: {kind}", exit_code=2)
        out.append(
            {
                "kind": kind,
                "title": (str(item.get("title")).strip() if item.get("title") is not None else None),
                "url": url,
            }
        )
    return out


def replace_repos(project_id: str, repos: Sequence[str], path: Optional[str] = None) -> None:
    con = db.connect(path)
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute("DELETE FROM project_repos WHERE project_id=?", (project_id,))
        seen = set()
        for name in repos:
            if name in seen:
                continue
            seen.add(name)
            con.execute(
                "INSERT INTO project_repos(project_id, repo_name) VALUES (?, ?)",
                (project_id, name),
            )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def replace_links(
    owner_kind: str,
    owner_id: str,
    links: Sequence[Dict[str, Any]],
    path: Optional[str] = None,
) -> None:
    con = db.connect(path)
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            "DELETE FROM task_links WHERE owner_kind=? AND owner_id=?",
            (owner_kind, owner_id),
        )
        for item in links:
            con.execute(
                "INSERT INTO task_links(owner_kind, owner_id, kind, title, url) VALUES (?, ?, ?, ?, ?)",
                (owner_kind, owner_id, item["kind"], item.get("title"), item["url"]),
            )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def add_link(
    owner_kind: str,
    owner_id: str,
    kind: str,
    url: str,
    title: Optional[str] = None,
    path: Optional[str] = None,
) -> Dict[str, Any]:
    if kind not in LINK_KINDS:
        raise BridgeError("bad_args", f"invalid link kind: {kind}", exit_code=2)
    url = (url or "").strip()
    if not url:
        raise BridgeError("bad_args", "link url is required", exit_code=2)
    con = db.connect(path)
    try:
        cur = con.execute(
            "INSERT INTO task_links(owner_kind, owner_id, kind, title, url) VALUES (?, ?, ?, ?, ?)",
            (owner_kind, owner_id, kind, title, url),
        )
        row = con.execute("SELECT * FROM task_links WHERE link_id=?", (cur.lastrowid,)).fetchone()
        return db.row_to_dict(row) or {}
    finally:
        con.close()


def compute_progress(project_id: str, path: Optional[str] = None) -> Dict[str, Any]:
    con = db.connect(path)
    try:
        rows = con.execute(
            "SELECT status, COUNT(*) AS n FROM work_tasks WHERE project_id=? GROUP BY status",
            (project_id,),
        ).fetchall()
        counts = {status: 0 for status in WORK_TASK_STATUSES}
        for row in rows:
            counts[row["status"]] = int(row["n"])
        total = sum(counts.values())
        cancelled = counts.get("cancelled", 0)
        done = counts.get("done", 0)
        denom = total - cancelled
        progress = (float(done) / float(denom)) if denom else 0.0
        task_ids = [
            r["task_id"]
            for r in con.execute(
                "SELECT task_id FROM work_tasks WHERE project_id=?",
                (project_id,),
            ).fetchall()
        ]
        active_agents = 0
        if task_ids:
            placeholders = ", ".join("?" for _ in task_ids)
            active_placeholders = ", ".join("?" for _ in AGENT_ACTIVE_STATUSES)
            row = con.execute(
                f"SELECT COUNT(*) AS n FROM tasks WHERE work_task_id IN ({placeholders}) "
                f"AND status IN ({active_placeholders})",
                list(task_ids) + list(AGENT_ACTIVE_STATUSES),
            ).fetchone()
            active_agents = int(row["n"] if row else 0)
        return {
            "progress": progress,
            "done_tasks": done,
            "non_cancelled_tasks": denom,
            "total_tasks": total,
            "task_counts": counts,
            "active_agent_tasks": active_agents,
        }
    finally:
        con.close()


def _tasks_summary(project_id: str, path: Optional[str] = None) -> List[Dict[str, Any]]:
    con = db.connect(path)
    try:
        rows = con.execute(
            "SELECT task_id, title, status, priority, parent_task_id, assignee, due_at, sort_order "
            "FROM work_tasks WHERE project_id=? ORDER BY sort_order, task_id",
            (project_id,),
        ).fetchall()
        return [db.row_to_dict(r) for r in rows]  # type: ignore[misc]
    finally:
        con.close()


def serialize_project(project: Dict[str, Any], detail: bool = False, path: Optional[str] = None) -> Dict[str, Any]:
    project_id = project["project_id"]
    stats = compute_progress(project_id, path=path)
    item = dict(project)
    item.update(stats)
    item["repos"] = list_repos(project_id, path=path)
    item["links"] = list_links("project", project_id, path=path)
    if detail:
        item["tasks"] = _tasks_summary(project_id, path=path)
    return item


def list_projects(
    status: str = "",
    owner: str = "",
    q: str = "",
    path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    db.init_db(path)
    clauses = ["1=1"]
    params: List[Any] = []
    if status:
        _require_status(status)
        clauses.append("status=?")
        params.append(status)
    if owner:
        clauses.append("owner=?")
        params.append(owner)
    if q:
        clauses.append("(name LIKE ? OR description LIKE ? OR project_id LIKE ?)")
        like = f"%{q}%"
        params.extend([like, like, like])
    sql = (
        "SELECT * FROM projects WHERE "
        + " AND ".join(clauses)
        + " ORDER BY sort_order, project_id"
    )
    con = db.connect(path)
    try:
        rows = con.execute(sql, params).fetchall()
        projects = [db.row_to_dict(r) for r in rows]
    finally:
        con.close()
    return [serialize_project(p, detail=False, path=path) for p in projects]  # type: ignore[arg-type]


def get_project(project_id: str, path: Optional[str] = None) -> Dict[str, Any]:
    db.init_db(path)
    project = require_project(project_id, path=path)
    payload = serialize_project(project, detail=True, path=path)
    payload["ok"] = True
    return payload


def create_project(fields: Dict[str, Any], path: Optional[str] = None) -> Dict[str, Any]:
    db.init_db(path)
    name = str(fields.get("name") or "").strip()
    if not name:
        raise BridgeError("bad_args", "name is required", exit_code=2)
    status = str(fields.get("status") or "active")
    _require_status(status)
    now = db.now_local()
    project_id = str(fields.get("project_id") or "").strip() or db.allocate_project_id(path)
    sort_order = fields.get("sort_order", 0)
    try:
        sort_order = int(sort_order or 0)
    except (TypeError, ValueError):
        raise BridgeError("bad_args", "sort_order must be an integer", exit_code=2)
    archived_at = now if status == "archived" else None
    con = db.connect(path)
    try:
        existing = _row(con, project_id)
        if existing:
            raise BridgeError("conflict", f"project already exists: {project_id}", exit_code=2, http_status=409)
        con.execute(
            "INSERT INTO projects(project_id, name, status, owner, description, start_at, due_at, "
            "sort_order, created_at, updated_at, archived_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                project_id,
                name,
                status,
                fields.get("owner"),
                fields.get("description"),
                fields.get("start_at"),
                fields.get("due_at"),
                sort_order,
                now,
                now,
                archived_at,
            ),
        )
    finally:
        con.close()
    if "repos" in fields:
        replace_repos(project_id, _normalize_repos(fields.get("repos")), path=path)
    if "links" in fields:
        replace_links("project", project_id, _normalize_links(fields.get("links")), path=path)
    return get_project(project_id, path=path)


def update_project(project_id: str, fields: Dict[str, Any], path: Optional[str] = None) -> Dict[str, Any]:
    db.init_db(path)
    project = require_project(project_id, path=path)
    updates: Dict[str, Any] = {}
    for key in PROJECT_FIELDS:
        if key in fields:
            updates[key] = fields[key]
    if "name" in updates:
        name = str(updates["name"] or "").strip()
        if not name:
            raise BridgeError("bad_args", "name is required", exit_code=2)
        updates["name"] = name
    if "status" in updates:
        _require_status(str(updates["status"]))
        if updates["status"] == "archived" and project.get("status") != "archived":
            updates["archived_at"] = db.now_local()
        if updates["status"] != "archived":
            updates["archived_at"] = None
    if "sort_order" in updates:
        try:
            updates["sort_order"] = int(updates["sort_order"] or 0)
        except (TypeError, ValueError):
            raise BridgeError("bad_args", "sort_order must be an integer", exit_code=2)
    if updates:
        updates["updated_at"] = db.now_local()
        assignments = ", ".join(f"{k}=?" for k in updates)
        con = db.connect(path)
        try:
            con.execute(
                f"UPDATE projects SET {assignments} WHERE project_id=?",
                list(updates.values()) + [project_id],
            )
        finally:
            con.close()
    if "repos" in fields:
        replace_repos(project_id, _normalize_repos(fields.get("repos")), path=path)
    if "links" in fields:
        replace_links("project", project_id, _normalize_links(fields.get("links")), path=path)
    return get_project(project_id, path=path)


def archive_project(project_id: str, path: Optional[str] = None) -> Dict[str, Any]:
    return update_project(project_id, {"status": "archived"}, path=path)


def find_project_by_link_url(url: str, path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    url = (url or "").strip()
    if not url:
        return None
    db.init_db(path)
    con = db.connect(path)
    try:
        row = con.execute(
            "SELECT p.* FROM projects p "
            "JOIN task_links l ON l.owner_kind='project' AND l.owner_id=p.project_id "
            "WHERE l.url=? LIMIT 1",
            (url,),
        ).fetchone()
        if row:
            return db.row_to_dict(row)
        row = con.execute(
            "SELECT * FROM projects WHERE description=? LIMIT 1",
            (url,),
        ).fetchone()
        return db.row_to_dict(row)
    finally:
        con.close()
