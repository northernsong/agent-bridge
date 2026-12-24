"""Work Task domain: CRUD, subtasks, labels, links, relations, activity, agent linkage."""

from __future__ import annotations

import datetime
import json
from typing import Any, Dict, List, Optional, Sequence

from agent_bridge import config, db
from agent_bridge.errors import BridgeError
from agent_bridge.projects import LINK_KINDS, add_link, list_links, replace_links, require_project

WORK_TASK_STATUSES = ("todo", "in_progress", "blocked", "review", "done", "on_hold", "cancelled")
PRIORITIES = ("urgent", "high", "normal", "low")
RELATION_KINDS = ("related", "blocks")
ACTIVITY_EVENTS = (
    "created",
    "status_changed",
    "note",
    "agent_task_linked",
    "agent_task_unlinked",
    "agent_task_finished",
    "updated",
)
OPEN_STATUSES = ("todo", "in_progress", "blocked", "review", "on_hold")
TERMINAL_AGENT_STATUSES = ("done", "failed", "stopped", "lost")

WORK_TASK_FIELDS = (
    "project_id",
    "parent_task_id",
    "title",
    "status",
    "legacy_status",
    "priority",
    "type",
    "tracker",
    "assignee",
    "description",
    "body",
    "plan",
    "scope",
    "current_step",
    "next_step",
    "blocked_reason",
    "result_summary",
    "verification",
    "review_note",
    "repo_note",
    "result_path",
    "source",
    "source_kind",
    "created_by",
    "due_at",
    "last_progress_at",
    "sort_order",
    "legacy_no",
    "legacy_meta",
    "completed_at",
)


def _require_status(status: str) -> str:
    if status not in WORK_TASK_STATUSES:
        raise BridgeError(
            "bad_args",
            f"invalid task status: {status} (supports {', '.join(WORK_TASK_STATUSES)})",
            exit_code=2,
        )
    return status


def _require_priority(priority: str) -> str:
    if priority not in PRIORITIES:
        raise BridgeError(
            "bad_args",
            f"invalid priority: {priority} (supports {', '.join(PRIORITIES)})",
            exit_code=2,
        )
    return priority


def _row(con, task_id: str) -> Optional[Dict[str, Any]]:
    row = con.execute("SELECT * FROM work_tasks WHERE task_id=?", (task_id,)).fetchone()
    return db.row_to_dict(row)


def get_work_task_row(task_id: str, path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    db.init_db(path)
    con = db.connect(path)
    try:
        return _row(con, task_id)
    finally:
        con.close()


def require_work_task(task_id: str, path: Optional[str] = None) -> Dict[str, Any]:
    task = get_work_task_row(task_id, path=path)
    if not task:
        raise BridgeError("not_found", f"work task not found: {task_id}", exit_code=5, http_status=404)
    return task


def _labels(task_id: str, path: Optional[str] = None) -> List[str]:
    con = db.connect(path)
    try:
        rows = con.execute(
            "SELECT label FROM work_task_labels WHERE task_id=? ORDER BY label",
            (task_id,),
        ).fetchall()
        return [row["label"] for row in rows]
    finally:
        con.close()


def replace_labels(task_id: str, labels: Sequence[str], path: Optional[str] = None) -> None:
    con = db.connect(path)
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute("DELETE FROM work_task_labels WHERE task_id=?", (task_id,))
        seen = set()
        for raw in labels:
            label = str(raw or "").strip()
            if not label or label in seen:
                continue
            seen.add(label)
            con.execute(
                "INSERT INTO work_task_labels(task_id, label) VALUES (?, ?)",
                (task_id, label),
            )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def _normalize_labels(labels: Any) -> List[str]:
    if labels is None:
        return []
    if isinstance(labels, str):
        return [p.strip() for p in labels.split(",") if p.strip()]
    if isinstance(labels, (list, tuple)):
        return [str(x).strip() for x in labels if str(x).strip()]
    raise BridgeError("bad_args", "labels must be a list", exit_code=2)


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
        title = item.get("title")
        out.append({"kind": kind, "title": None if title is None else str(title), "url": url})
    return out


def list_relations(task_id: str, path: Optional[str] = None) -> List[Dict[str, Any]]:
    con = db.connect(path)
    try:
        rows = con.execute(
            "SELECT * FROM task_relations WHERE task_id=? OR related_task_id=? "
            "ORDER BY kind, task_id, related_task_id",
            (task_id, task_id),
        ).fetchall()
        return [db.row_to_dict(r) for r in rows]  # type: ignore[misc]
    finally:
        con.close()


def add_relation(
    task_id: str,
    related_task_id: str,
    kind: str = "related",
    path: Optional[str] = None,
) -> Dict[str, Any]:
    require_work_task(task_id, path=path)
    require_work_task(related_task_id, path=path)
    if task_id == related_task_id:
        raise BridgeError("bad_args", "cannot relate a task to itself", exit_code=2)
    kind = kind or "related"
    if kind not in RELATION_KINDS:
        raise BridgeError("bad_args", f"invalid relation kind: {kind}", exit_code=2)
    con = db.connect(path)
    try:
        con.execute(
            "INSERT OR IGNORE INTO task_relations(task_id, related_task_id, kind) VALUES (?, ?, ?)",
            (task_id, related_task_id, kind),
        )
    finally:
        con.close()
    return {"task_id": task_id, "related_task_id": related_task_id, "kind": kind}


def replace_relations(task_id: str, relations: Any, path: Optional[str] = None) -> None:
    if relations is None:
        relations = []
    if not isinstance(relations, (list, tuple)):
        raise BridgeError("bad_args", "relations must be a list", exit_code=2)
    parsed = []
    for item in relations:
        if isinstance(item, str):
            parsed.append((item, "related"))
        elif isinstance(item, dict):
            related = str(item.get("related_task_id") or item.get("task_id") or "").strip()
            kind = str(item.get("kind") or "related")
            parsed.append((related, kind))
        else:
            raise BridgeError("bad_args", "invalid relation entry", exit_code=2)
    con = db.connect(path)
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute("DELETE FROM task_relations WHERE task_id=?", (task_id,))
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()
    for related, kind in parsed:
        add_relation(task_id, related, kind=kind, path=path)


def list_activity(task_id: str, path: Optional[str] = None) -> List[Dict[str, Any]]:
    require_work_task(task_id, path=path)
    con = db.connect(path)
    try:
        rows = con.execute(
            "SELECT * FROM task_activity WHERE task_id=? ORDER BY id",
            (task_id,),
        ).fetchall()
        return [db.row_to_dict(r) for r in rows]  # type: ignore[misc]
    finally:
        con.close()


def add_activity(
    task_id: str,
    event: str,
    detail: Optional[str] = None,
    actor: Optional[str] = None,
    path: Optional[str] = None,
    touch_progress: bool = False,
) -> Dict[str, Any]:
    if event not in ACTIVITY_EVENTS:
        raise BridgeError("bad_args", f"invalid activity event: {event}", exit_code=2)
    now = db.now_local()
    con = db.connect(path)
    try:
        cur = con.execute(
            "INSERT INTO task_activity(task_id, actor, event, detail, created_at) VALUES (?, ?, ?, ?, ?)",
            (task_id, actor, event, detail, now),
        )
        if touch_progress:
            con.execute(
                "UPDATE work_tasks SET last_progress_at=?, updated_at=? WHERE task_id=?",
                (now, now, task_id),
            )
        row = con.execute("SELECT * FROM task_activity WHERE id=?", (cur.lastrowid,)).fetchone()
        return db.row_to_dict(row) or {}
    finally:
        con.close()


def add_note(
    task_id: str,
    note: str,
    actor: Optional[str] = None,
    path: Optional[str] = None,
) -> Dict[str, Any]:
    require_work_task(task_id, path=path)
    text = (note or "").strip()
    if not text:
        raise BridgeError("bad_args", "note is required", exit_code=2)
    item = add_activity(task_id, "note", detail=text, actor=actor, path=path, touch_progress=True)
    return {"ok": True, "activity": item}


def _validate_parent(task_id: Optional[str], parent_task_id: Optional[str], path: Optional[str] = None) -> None:
    if not parent_task_id:
        return
    if task_id and parent_task_id == task_id:
        raise BridgeError("bad_args", "task cannot be its own parent", exit_code=2)
    parent = require_work_task(parent_task_id, path=path)
    if parent.get("parent_task_id"):
        raise BridgeError("bad_args", "subtask depth cannot exceed 1", exit_code=2)
    if task_id:
        con = db.connect(path)
        try:
            child = con.execute(
                "SELECT task_id FROM work_tasks WHERE parent_task_id=? LIMIT 1",
                (task_id,),
            ).fetchone()
        finally:
            con.close()
        if child:
            raise BridgeError("bad_args", "a parent task cannot become a subtask", exit_code=2)


def _validate_project(project_id: Optional[str], path: Optional[str] = None) -> None:
    if project_id:
        require_project(project_id, path=path)


def _subtasks(task_id: str, path: Optional[str] = None) -> List[Dict[str, Any]]:
    con = db.connect(path)
    try:
        rows = con.execute(
            "SELECT * FROM work_tasks WHERE parent_task_id=? ORDER BY sort_order, task_id",
            (task_id,),
        ).fetchall()
        items = []
        for row in rows:
            item = db.row_to_dict(row) or {}
            item["labels"] = _labels(item["task_id"], path=path)
            items.append(item)
        return items
    finally:
        con.close()


def list_linked_agent_tasks(task_id: str, path: Optional[str] = None) -> List[Dict[str, Any]]:
    con = db.connect(path)
    try:
        rows = con.execute(
            "SELECT * FROM tasks WHERE work_task_id=? ORDER BY created_at, task_id",
            (task_id,),
        ).fetchall()
        return [db.row_to_dict(r) for r in rows]  # type: ignore[misc]
    finally:
        con.close()


def serialize_work_task(task: Dict[str, Any], detail: bool = False, path: Optional[str] = None) -> Dict[str, Any]:
    item = dict(task)
    item["labels"] = _labels(task["task_id"], path=path)
    if detail:
        item["subtasks"] = _subtasks(task["task_id"], path=path)
        item["links"] = list_links("task", task["task_id"], path=path)
        item["relations"] = list_relations(task["task_id"], path=path)
        item["agent_tasks"] = list_linked_agent_tasks(task["task_id"], path=path)
        item["activity"] = list_activity(task["task_id"], path=path)
    return item


def list_work_tasks(
    project_id: str = "",
    status: str = "",
    priority: str = "",
    label: str = "",
    assignee: str = "",
    parent_task_id: Optional[str] = None,
    q: str = "",
    source_kind: str = "",
    unassigned_project: bool = False,
    group_by: str = "",
    path: Optional[str] = None,
) -> Dict[str, Any]:
    db.init_db(path)
    clauses = ["1=1"]
    params: List[Any] = []
    if unassigned_project:
        clauses.append("project_id IS NULL")
    elif project_id:
        clauses.append("project_id=?")
        params.append(project_id)
    if status:
        _require_status(status)
        clauses.append("status=?")
        params.append(status)
    if priority:
        _require_priority(priority)
        clauses.append("priority=?")
        params.append(priority)
    if assignee:
        clauses.append("assignee=?")
        params.append(assignee)
    if parent_task_id is not None and parent_task_id != "":
        if parent_task_id in ("null", "none", "-"):
            clauses.append("parent_task_id IS NULL")
        else:
            clauses.append("parent_task_id=?")
            params.append(parent_task_id)
    if source_kind:
        clauses.append("source_kind=?")
        params.append(source_kind)
    if q:
        clauses.append("(title LIKE ? OR description LIKE ? OR task_id LIKE ? OR body LIKE ?)")
        like = f"%{q}%"
        params.extend([like, like, like, like])
    if label:
        clauses.append(
            "task_id IN (SELECT task_id FROM work_task_labels WHERE label=?)"
        )
        params.append(label)
    sql = (
        "SELECT * FROM work_tasks WHERE "
        + " AND ".join(clauses)
        + " ORDER BY sort_order, task_id"
    )
    con = db.connect(path)
    try:
        rows = con.execute(sql, params).fetchall()
        tasks = [serialize_work_task(db.row_to_dict(r) or {}, detail=False, path=path) for r in rows]
    finally:
        con.close()
    payload: Dict[str, Any] = {"ok": True, "tasks": tasks}
    if group_by:
        if group_by not in ("status", "priority", "project_id", "assignee", "parent_task_id"):
            raise BridgeError("bad_args", f"unsupported group_by: {group_by}", exit_code=2)
        groups: Dict[str, List[Dict[str, Any]]] = {}
        for task in tasks:
            key = task.get(group_by)
            label_key = "" if key is None else str(key)
            groups.setdefault(label_key, []).append(task)
        payload["groups"] = groups
        payload["group_by"] = group_by
    return payload


def get_work_task(task_id: str, path: Optional[str] = None) -> Dict[str, Any]:
    db.init_db(path)
    task = require_work_task(task_id, path=path)
    payload = serialize_work_task(task, detail=True, path=path)
    payload["ok"] = True
    return payload


def create_work_task(fields: Dict[str, Any], path: Optional[str] = None) -> Dict[str, Any]:
    db.init_db(path)
    title = str(fields.get("title") or "").strip()
    if not title:
        raise BridgeError("bad_args", "title is required", exit_code=2)
    status = str(fields.get("status") or "todo")
    _require_status(status)
    priority = str(fields.get("priority") or "normal")
    _require_priority(priority)
    project_id = fields.get("project_id")
    if project_id == "":
        project_id = None
    parent_task_id = fields.get("parent_task_id")
    if parent_task_id == "":
        parent_task_id = None
    _validate_project(project_id, path=path)
    _validate_parent(None, parent_task_id, path=path)
    now = db.now_local()
    task_id = str(fields.get("task_id") or "").strip() or db.allocate_work_task_id(path)
    sort_order = fields.get("sort_order", 0)
    try:
        sort_order = int(sort_order or 0)
    except (TypeError, ValueError):
        raise BridgeError("bad_args", "sort_order must be an integer", exit_code=2)
    completed_at = fields.get("completed_at")
    if status == "done" and not completed_at:
        completed_at = now
    if status != "done":
        completed_at = None
    values = {
        "task_id": task_id,
        "project_id": project_id,
        "parent_task_id": parent_task_id,
        "title": title,
        "status": status,
        "legacy_status": fields.get("legacy_status"),
        "priority": priority,
        "type": fields.get("type"),
        "tracker": fields.get("tracker"),
        "assignee": fields.get("assignee"),
        "description": fields.get("description"),
        "body": fields.get("body"),
        "plan": fields.get("plan"),
        "scope": fields.get("scope"),
        "current_step": fields.get("current_step"),
        "next_step": fields.get("next_step"),
        "blocked_reason": fields.get("blocked_reason"),
        "result_summary": fields.get("result_summary"),
        "verification": fields.get("verification"),
        "review_note": fields.get("review_note"),
        "repo_note": fields.get("repo_note"),
        "result_path": fields.get("result_path"),
        "source": fields.get("source"),
        "source_kind": fields.get("source_kind"),
        "created_by": fields.get("created_by"),
        "due_at": fields.get("due_at"),
        "last_progress_at": fields.get("last_progress_at") or now,
        "sort_order": sort_order,
        "legacy_no": fields.get("legacy_no"),
        "legacy_meta": fields.get("legacy_meta")
        if isinstance(fields.get("legacy_meta"), str) or fields.get("legacy_meta") is None
        else json.dumps(fields.get("legacy_meta"), ensure_ascii=False),
        "created_at": fields.get("created_at") or now,
        "updated_at": now,
        "completed_at": completed_at,
    }
    con = db.connect(path)
    try:
        if _row(con, task_id):
            raise BridgeError("conflict", f"work task already exists: {task_id}", exit_code=2, http_status=409)
        keys = list(values.keys())
        con.execute(
            f"INSERT INTO work_tasks ({', '.join(keys)}) VALUES ({', '.join('?' for _ in keys)})",
            [values[k] for k in keys],
        )
    finally:
        con.close()
    if "labels" in fields:
        replace_labels(task_id, _normalize_labels(fields.get("labels")), path=path)
    if "links" in fields:
        replace_links("task", task_id, _normalize_links(fields.get("links")), path=path)
    if "relations" in fields:
        replace_relations(task_id, fields.get("relations"), path=path)
    add_activity(
        task_id,
        "created",
        detail=json.dumps({"title": title, "status": status}, ensure_ascii=False),
        actor=fields.get("created_by") or fields.get("actor"),
        path=path,
    )
    return get_work_task(task_id, path=path)


def update_work_task(task_id: str, fields: Dict[str, Any], path: Optional[str] = None) -> Dict[str, Any]:
    db.init_db(path)
    current = require_work_task(task_id, path=path)
    updates: Dict[str, Any] = {}
    for key in WORK_TASK_FIELDS:
        if key in fields:
            updates[key] = fields[key]
    if "title" in updates:
        title = str(updates["title"] or "").strip()
        if not title:
            raise BridgeError("bad_args", "title is required", exit_code=2)
        updates["title"] = title
    if "status" in updates:
        _require_status(str(updates["status"]))
    if "priority" in updates:
        _require_priority(str(updates["priority"]))
    if "project_id" in updates:
        if updates["project_id"] == "":
            updates["project_id"] = None
        _validate_project(updates.get("project_id"), path=path)
    if "parent_task_id" in updates:
        if updates["parent_task_id"] == "":
            updates["parent_task_id"] = None
        _validate_parent(task_id, updates.get("parent_task_id"), path=path)
    if "sort_order" in updates:
        try:
            updates["sort_order"] = int(updates["sort_order"] or 0)
        except (TypeError, ValueError):
            raise BridgeError("bad_args", "sort_order must be an integer", exit_code=2)
    if "legacy_meta" in updates and updates["legacy_meta"] is not None and not isinstance(updates["legacy_meta"], str):
        updates["legacy_meta"] = json.dumps(updates["legacy_meta"], ensure_ascii=False)

    new_status = str(updates.get("status") or current["status"])
    old_status = current["status"]
    now = db.now_local()
    if "status" in updates and new_status != old_status:
        if new_status == "done":
            updates["completed_at"] = now
        elif old_status == "done":
            updates["completed_at"] = None
        updates["last_progress_at"] = now
    if updates:
        updates["updated_at"] = now
        assignments = ", ".join(f"{k}=?" for k in updates)
        con = db.connect(path)
        try:
            con.execute(
                f"UPDATE work_tasks SET {assignments} WHERE task_id=?",
                list(updates.values()) + [task_id],
            )
        finally:
            con.close()
        if "status" in updates and new_status != old_status:
            add_activity(
                task_id,
                "status_changed",
                detail=json.dumps({"from": old_status, "to": new_status}, ensure_ascii=False),
                actor=fields.get("actor"),
                path=path,
            )
        else:
            add_activity(
                task_id,
                "updated",
                detail=json.dumps({k: updates[k] for k in updates if k != "updated_at"}, ensure_ascii=False),
                actor=fields.get("actor"),
                path=path,
            )
    if "labels" in fields:
        replace_labels(task_id, _normalize_labels(fields.get("labels")), path=path)
    if "links" in fields:
        replace_links("task", task_id, _normalize_links(fields.get("links")), path=path)
    if "relations" in fields:
        replace_relations(task_id, fields.get("relations"), path=path)
    return get_work_task(task_id, path=path)


def move_work_task(
    task_id: str,
    status: str = "",
    sort_order: Optional[int] = None,
    actor: Optional[str] = None,
    path: Optional[str] = None,
) -> Dict[str, Any]:
    fields: Dict[str, Any] = {}
    if status:
        fields["status"] = status
    if sort_order is not None:
        fields["sort_order"] = sort_order
    if actor:
        fields["actor"] = actor
    if not fields:
        raise BridgeError("bad_args", "status or sort_order is required", exit_code=2)
    return update_work_task(task_id, fields, path=path)


def _parse_dt(value: Optional[str]) -> Optional[datetime.datetime]:
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(text[:19] if "T" in fmt else text[:19], fmt)
        except ValueError:
            continue
    try:
        return datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _duration_seconds(task: Dict[str, Any]) -> Optional[int]:
    start = _parse_dt(task.get("created_at"))
    end = _parse_dt(task.get("updated_at")) or datetime.datetime.now()
    if not start:
        return None
    return max(0, int((end - start).total_seconds()))


def _agent_summary(task: Dict[str, Any]) -> str:
    purpose = str(task.get("purpose") or "").strip()
    if purpose:
        return purpose
    log_path = task.get("log_path")
    if log_path:
        try:
            with open(log_path, "r", encoding="utf-8", errors="replace") as fh:
                lines = [ln.strip() for ln in fh.read().splitlines() if ln.strip()]
            if lines:
                return lines[-1][:300]
        except OSError:
            pass
    return ""


def link_agent_task(
    work_task_id: str,
    agent_task_id: str,
    actor: Optional[str] = None,
    path: Optional[str] = None,
    auto_start: bool = True,
) -> Dict[str, Any]:
    db.init_db(path)
    work = require_work_task(work_task_id, path=path)
    agent = db.get_task(agent_task_id, path=path)
    if not agent:
        raise BridgeError("not_found", f"agent task not found: {agent_task_id}", exit_code=5, http_status=404)
    previous = agent.get("work_task_id")
    if previous and previous != work_task_id:
        add_activity(
            previous,
            "agent_task_unlinked",
            detail=json.dumps({"agent_task_id": agent_task_id, "moved_to": work_task_id}, ensure_ascii=False),
            actor=actor,
            path=path,
        )
    db.update_task(agent_task_id, {"work_task_id": work_task_id}, path=path)
    add_activity(
        work_task_id,
        "agent_task_linked",
        detail=json.dumps({"agent_task_id": agent_task_id, "cli": agent.get("cli")}, ensure_ascii=False),
        actor=actor,
        path=path,
        touch_progress=True,
    )
    if auto_start and work.get("status") == "todo" and config.task_auto_start_on_dispatch():
        update_work_task(work_task_id, {"status": "in_progress", "actor": actor}, path=path)
    return get_work_task(work_task_id, path=path)


def unlink_agent_task(
    work_task_id: str,
    agent_task_id: str,
    actor: Optional[str] = None,
    path: Optional[str] = None,
) -> Dict[str, Any]:
    db.init_db(path)
    require_work_task(work_task_id, path=path)
    agent = db.get_task(agent_task_id, path=path)
    if not agent:
        raise BridgeError("not_found", f"agent task not found: {agent_task_id}", exit_code=5, http_status=404)
    if agent.get("work_task_id") != work_task_id:
        raise BridgeError(
            "bad_args",
            f"agent task {agent_task_id} is not linked to {work_task_id}",
            exit_code=2,
        )
    db.update_task(agent_task_id, {"work_task_id": None}, path=path)
    add_activity(
        work_task_id,
        "agent_task_unlinked",
        detail=json.dumps({"agent_task_id": agent_task_id}, ensure_ascii=False),
        actor=actor,
        path=path,
        touch_progress=True,
    )
    return get_work_task(work_task_id, path=path)


def on_agent_task_linked(
    agent_task: Dict[str, Any],
    actor: Optional[str] = None,
    path: Optional[str] = None,
) -> None:
    work_task_id = agent_task.get("work_task_id")
    if not work_task_id:
        return
    link_agent_task(str(work_task_id), agent_task["task_id"], actor=actor, path=path, auto_start=True)


def on_agent_task_finished(
    agent_task: Dict[str, Any],
    status: Optional[str] = None,
    path: Optional[str] = None,
) -> None:
    """Record terminal agent-task activity on the parent work task. Never auto-marks done."""
    if not agent_task:
        return
    work_task_id = agent_task.get("work_task_id")
    if not work_task_id:
        fresh = db.get_task(agent_task.get("task_id") or "", path=path)
        if not fresh:
            return
        agent_task = fresh
        work_task_id = agent_task.get("work_task_id")
    if not work_task_id:
        return
    work = get_work_task_row(str(work_task_id), path=path)
    if not work:
        return
    final_status = status or agent_task.get("status") or ""
    if final_status not in TERMINAL_AGENT_STATUSES:
        return
    turn_no = int(agent_task.get("turn_no") or 1)
    marker = f"{agent_task.get('task_id')}#{turn_no}"
    existing = list_activity(str(work_task_id), path=path)
    for item in existing:
        if item.get("event") != "agent_task_finished":
            continue
        detail = item.get("detail") or ""
        if marker in detail:
            return
    payload = {
        "agent_task_id": agent_task.get("task_id"),
        "turn_no": turn_no,
        "marker": marker,
        "status": final_status,
        "duration_seconds": _duration_seconds(agent_task),
        "branch": agent_task.get("branch"),
        "cli": agent_task.get("cli"),
        "model": agent_task.get("model"),
        "summary": _agent_summary(agent_task),
    }
    add_activity(
        str(work_task_id),
        "agent_task_finished",
        detail=json.dumps(payload, ensure_ascii=False),
        path=path,
        touch_progress=True,
    )
    if (
        config.task_auto_review_on_agent_done()
        and final_status == "done"
        and work.get("status") == "in_progress"
    ):
        update_work_task(str(work_task_id), {"status": "review"}, path=path)


def dispatch_for_work_task(work_task_id: str, fields: Dict[str, Any], path: Optional[str] = None) -> Dict[str, Any]:
    from agent_bridge import core

    require_work_task(work_task_id, path=path)
    result = core.dispatch(
        owner_bot=str(fields.get("owner_bot") or ""),
        repo=str(fields.get("repo") or fields.get("repo_path") or ""),
        prompt=fields.get("prompt"),
        prompt_file=fields.get("prompt_file"),
        cli=str(fields.get("cli") or "codex"),
        model=str(fields.get("model") or ""),
        scenario=str(fields.get("scenario") or "dev"),
        worktree=str(fields.get("worktree") or "new"),
        branch=str(fields.get("branch") or ""),
        worktree_name=str(fields.get("worktree_name") or ""),
        permission=str(fields.get("permission") or "default"),
        approval_policy=str(fields.get("approval_policy") or ""),
        purpose=str(fields.get("purpose") or ""),
        dry_run=bool(fields.get("dry_run")),
        work_task_id=work_task_id,
        notify_enabled=_notify_enabled_from_fields(fields),
    )
    result["work_task"] = get_work_task(work_task_id, path=path)
    return result


def _notify_enabled_from_fields(fields: Dict[str, Any]) -> bool:
    if "notify_enabled" in fields:
        value = fields.get("notify_enabled")
        if value in (0, False, "0", "false", "False", "no", "off", None, ""):
            return False
        return bool(value)
    if fields.get("no_webhook") in (True, 1, "1", "true", "True", "yes", "on"):
        return False
    return True
