"""Overview, task, agent-task metrics, and Markdown digest export."""

from __future__ import annotations

import datetime
from typing import Any, Dict, List, Optional, Tuple

from agent_bridge import db
from agent_bridge.errors import BridgeError
from agent_bridge.projects import PROJECT_STATUSES, WORK_TASK_STATUSES, compute_progress
from agent_bridge.work_tasks import OPEN_STATUSES, PRIORITIES

AGENT_STATUSES = (
    "registered",
    "running",
    "waiting_input",
    "done",
    "failed",
    "stopped",
    "lost",
)
AGENT_TERMINAL = ("done", "failed", "stopped", "lost")


def _parse_dt(value: Optional[str]) -> Optional[datetime.datetime]:
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            width = 19 if fmt != "%Y-%m-%d" else 10
            return datetime.datetime.strptime(text[:width], fmt)
        except ValueError:
            continue
    try:
        return datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _now() -> datetime.datetime:
    return datetime.datetime.now()


def _period_bounds(period: str) -> Tuple[datetime.datetime, datetime.datetime]:
    now = _now()
    if period == "day":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return start, now
    if period == "week":
        start = (now - datetime.timedelta(days=now.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        return start, now
    raise BridgeError("bad_args", "period must be day|week", exit_code=2)


def _in_range(value: Optional[str], start: datetime.datetime, end: datetime.datetime) -> bool:
    dt = _parse_dt(value)
    if not dt:
        return False
    return start <= dt <= end


def _all_work_tasks(path: Optional[str] = None) -> List[Dict[str, Any]]:
    con = db.connect(path)
    try:
        rows = con.execute("SELECT * FROM work_tasks ORDER BY task_id").fetchall()
        return [db.row_to_dict(r) for r in rows]  # type: ignore[misc]
    finally:
        con.close()


def _all_agent_tasks(path: Optional[str] = None) -> List[Dict[str, Any]]:
    return db.list_tasks(path=path)


def _all_projects(path: Optional[str] = None) -> List[Dict[str, Any]]:
    con = db.connect(path)
    try:
        rows = con.execute("SELECT * FROM projects ORDER BY project_id").fetchall()
        return [db.row_to_dict(r) for r in rows]  # type: ignore[misc]
    finally:
        con.close()


def _is_overdue(task: Dict[str, Any], now: datetime.datetime) -> bool:
    if task.get("status") in ("done", "cancelled"):
        return False
    due = _parse_dt(task.get("due_at"))
    return bool(due and due < now)


def _is_stale(task: Dict[str, Any], now: datetime.datetime, days: int = 7) -> bool:
    if task.get("status") in ("done", "cancelled"):
        return False
    stamp = _parse_dt(task.get("last_progress_at") or task.get("updated_at") or task.get("created_at"))
    if not stamp:
        return False
    return (now - stamp) > datetime.timedelta(days=days)


def _duration_seconds(task: Dict[str, Any]) -> Optional[float]:
    start = _parse_dt(task.get("created_at"))
    end = _parse_dt(task.get("updated_at"))
    if not start or not end:
        return None
    return max(0.0, (end - start).total_seconds())


def overview(path: Optional[str] = None) -> Dict[str, Any]:
    db.init_db(path)
    now = _now()
    week_start, week_end = _period_bounds("week")
    projects = _all_projects(path)
    tasks = _all_work_tasks(path)
    agents = _all_agent_tasks(path)
    active_projects = [p for p in projects if p.get("status") == "active"]
    open_tasks = [t for t in tasks if t.get("status") in OPEN_STATUSES]
    completed_week = [
        t for t in tasks if t.get("status") == "done" and _in_range(t.get("completed_at") or t.get("updated_at"), week_start, week_end)
    ]
    overdue = [t for t in tasks if _is_overdue(t, now)]
    blocked = [t for t in tasks if t.get("status") == "blocked"]
    stale = [t for t in tasks if _is_stale(t, now)]
    health = []
    for project in projects:
        stats = compute_progress(project["project_id"], path=path)
        health.append(
            {
                "project_id": project["project_id"],
                "name": project["name"],
                "status": project["status"],
                "progress": stats["progress"],
                "done_tasks": stats["done_tasks"],
                "non_cancelled_tasks": stats["non_cancelled_tasks"],
                "active_agent_tasks": stats["active_agent_tasks"],
            }
        )
    return {
        "ok": True,
        "generated_at": db.now_local(),
        "active_projects": len(active_projects),
        "open_tasks": len(open_tasks),
        "completed_this_week": len(completed_week),
        "overdue": len(overdue),
        "blocked": len(blocked),
        "stale_over_7d": len(stale),
        "project_health": health,
        "agent_tasks_running": len([a for a in agents if a.get("status") in ("registered", "running", "waiting_input")]),
        "projects_by_status": _count_by(projects, "status", PROJECT_STATUSES),
        "tasks_by_status": _count_by(tasks, "status", WORK_TASK_STATUSES),
    }


def _count_by(rows: List[Dict[str, Any]], key: str, keys: Tuple[str, ...]) -> Dict[str, int]:
    out = {k: 0 for k in keys}
    for row in rows:
        value = row.get(key)
        if value in out:
            out[value] += 1
        elif value:
            out[str(value)] = out.get(str(value), 0) + 1
    return out


def _trend(tasks: List[Dict[str, Any]], days: int) -> List[Dict[str, Any]]:
    now = _now().replace(hour=0, minute=0, second=0, microsecond=0)
    buckets = []
    for i in range(days - 1, -1, -1):
        day = now - datetime.timedelta(days=i)
        nxt = day + datetime.timedelta(days=1)
        count = 0
        for task in tasks:
            if task.get("status") != "done":
                continue
            stamp = _parse_dt(task.get("completed_at") or task.get("updated_at"))
            if stamp and day <= stamp < nxt:
                count += 1
        buckets.append({"date": day.strftime("%Y-%m-%d"), "completed": count})
    return buckets


def tasks_report(path: Optional[str] = None) -> Dict[str, Any]:
    db.init_db(path)
    now = _now()
    tasks = _all_work_tasks(path)
    projects = {p["project_id"]: p for p in _all_projects(path)}
    workload_project: Dict[str, int] = {}
    for task in tasks:
        if task.get("status") in ("done", "cancelled"):
            continue
        key = task.get("project_id") or "(standalone)"
        workload_project[key] = workload_project.get(key, 0) + 1
    overdue = [
        {"task_id": t["task_id"], "title": t["title"], "due_at": t.get("due_at"), "status": t["status"]}
        for t in tasks
        if _is_overdue(t, now)
    ]
    stale = [
        {
            "task_id": t["task_id"],
            "title": t["title"],
            "last_progress_at": t.get("last_progress_at"),
            "status": t["status"],
        }
        for t in tasks
        if _is_stale(t, now)
    ]
    return {
        "ok": True,
        "generated_at": db.now_local(),
        "total": len(tasks),
        "open": len([t for t in tasks if t.get("status") in OPEN_STATUSES]),
        "status_distribution": _count_by(tasks, "status", WORK_TASK_STATUSES),
        "priority_distribution": _count_by(tasks, "priority", PRIORITIES),
        "daily_completion_trend": _trend(tasks, 14),
        "weekly_completion_trend": _weekly_trend(tasks, 8),
        "overdue": overdue,
        "blocked": [
            {"task_id": t["task_id"], "title": t["title"], "blocked_reason": t.get("blocked_reason")}
            for t in tasks
            if t.get("status") == "blocked"
        ],
        "stale_over_7d": stale,
        "workload_by_project": [
            {
                "project_id": pid,
                "name": (projects.get(pid) or {}).get("name") if pid != "(standalone)" else "(standalone)",
                "open_tasks": count,
            }
            for pid, count in sorted(workload_project.items())
        ],
    }


def _weekly_trend(tasks: List[Dict[str, Any]], weeks: int) -> List[Dict[str, Any]]:
    now = _now()
    this_monday = (now - datetime.timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    out = []
    for i in range(weeks - 1, -1, -1):
        start = this_monday - datetime.timedelta(weeks=i)
        end = start + datetime.timedelta(days=7)
        count = 0
        for task in tasks:
            if task.get("status") != "done":
                continue
            stamp = _parse_dt(task.get("completed_at") or task.get("updated_at"))
            if stamp and start <= stamp < end:
                count += 1
        out.append({"week_start": start.strftime("%Y-%m-%d"), "completed": count})
    return out


def agent_tasks_report(path: Optional[str] = None) -> Dict[str, Any]:
    db.init_db(path)
    agents = _all_agent_tasks(path)
    by_tool: Dict[str, Dict[str, Any]] = {}
    by_model: Dict[str, Dict[str, Any]] = {}
    by_repo: Dict[str, int] = {}
    success = 0
    terminal = 0
    durations: List[float] = []
    for task in agents:
        cli = str(task.get("cli") or "unknown")
        model = str(task.get("model") or "default")
        repo = str(task.get("repo_path") or "")
        by_repo[repo] = by_repo.get(repo, 0) + 1
        for bucket, key in ((by_tool, cli), (by_model, model)):
            item = bucket.setdefault(
                key,
                {"key": key, "volume": 0, "done": 0, "failed": 0, "success_rate": 0.0, "avg_duration_seconds": 0.0, "_durations": []},
            )
            item["volume"] += 1
            if task.get("status") == "done":
                item["done"] += 1
            if task.get("status") in ("failed", "lost"):
                item["failed"] += 1
            dur = _duration_seconds(task)
            if dur is not None and task.get("status") in AGENT_TERMINAL:
                item["_durations"].append(dur)
        if task.get("status") in AGENT_TERMINAL:
            terminal += 1
            if task.get("status") == "done":
                success += 1
            dur = _duration_seconds(task)
            if dur is not None:
                durations.append(dur)
    def _finalize(bucket: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
        rows = []
        for item in bucket.values():
            durs = item.pop("_durations")
            finished = item["done"] + item["failed"]
            item["success_rate"] = (float(item["done"]) / float(finished)) if finished else 0.0
            item["avg_duration_seconds"] = (sum(durs) / float(len(durs))) if durs else 0.0
            rows.append(item)
        rows.sort(key=lambda r: (-r["volume"], r["key"]))
        return rows

    return {
        "ok": True,
        "generated_at": db.now_local(),
        "volume": len(agents),
        "success_rate": (float(success) / float(terminal)) if terminal else 0.0,
        "avg_duration_seconds": (sum(durations) / float(len(durations))) if durations else 0.0,
        "status_distribution": _count_by(agents, "status", AGENT_STATUSES),
        "by_tool": _finalize(by_tool),
        "by_model": _finalize(by_model),
        "workload_by_repo": [
            {"repo_path": repo, "agent_tasks": count} for repo, count in sorted(by_repo.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
    }


def export_markdown(period: str = "week", path: Optional[str] = None) -> Dict[str, Any]:
    db.init_db(path)
    if period not in ("day", "week"):
        raise BridgeError("bad_args", "period must be day|week", exit_code=2)
    start, end = _period_bounds(period)
    ov = overview(path=path)
    task_rep = tasks_report(path=path)
    agent_rep = agent_tasks_report(path=path)
    tasks = _all_work_tasks(path)
    completed = [
        t
        for t in tasks
        if t.get("status") == "done" and _in_range(t.get("completed_at") or t.get("updated_at"), start, end)
    ]
    created = [t for t in tasks if _in_range(t.get("created_at"), start, end)]
    title = "Daily digest" if period == "day" else "Weekly digest"
    lines = [
        f"# {title}",
        "",
        f"- Period: {start.strftime('%Y-%m-%d')} → {end.strftime('%Y-%m-%d %H:%M')}",
        f"- Active projects: {ov['active_projects']}",
        f"- Open tasks: {ov['open_tasks']}",
        f"- Completed in period: {len(completed)}",
        f"- Created in period: {len(created)}",
        f"- Overdue: {ov['overdue']}",
        f"- Blocked: {ov['blocked']}",
        f"- Stale >7d: {ov['stale_over_7d']}",
        f"- Agent tasks: {agent_rep['volume']} (success rate {agent_rep['success_rate']:.0%})",
        "",
        "## Project health",
        "",
    ]
    if ov["project_health"]:
        for item in ov["project_health"]:
            pct = int(round(float(item["progress"]) * 100))
            lines.append(
                f"- {item['project_id']} {item['name']} [{item['status']}]: {pct}% "
                f"({item['done_tasks']}/{item['non_cancelled_tasks']})"
            )
    else:
        lines.append("- (none)")
    lines.extend(["", "## Status distribution", ""])
    for status, count in task_rep["status_distribution"].items():
        lines.append(f"- {status}: {count}")
    lines.extend(["", "## Completed", ""])
    if completed:
        for task in completed:
            lines.append(f"- {task['task_id']} {task['title']}")
    else:
        lines.append("- (none)")
    lines.extend(["", "## Blocked / overdue", ""])
    flagged = task_rep["blocked"] + [
        {"task_id": t["task_id"], "title": t["title"], "blocked_reason": "overdue"}
        for t in task_rep["overdue"]
    ]
    if flagged:
        seen = set()
        for item in flagged:
            if item["task_id"] in seen:
                continue
            seen.add(item["task_id"])
            reason = item.get("blocked_reason") or ""
            suffix = f" — {reason}" if reason else ""
            lines.append(f"- {item['task_id']} {item['title']}{suffix}")
    else:
        lines.append("- (none)")
    markdown = "\n".join(lines) + "\n"
    return {
        "ok": True,
        "format": "markdown",
        "period": period,
        "markdown": markdown,
    }


def render_table(payload: Dict[str, Any]) -> str:
    lines = []
    for key, value in payload.items():
        if key in ("ok",):
            continue
        if isinstance(value, (str, int, float)):
            lines.append(f"{key}: {value}")
        elif isinstance(value, dict):
            lines.append(f"{key}:")
            for sub_k, sub_v in value.items():
                lines.append(f"  {sub_k}: {sub_v}")
        elif isinstance(value, list):
            lines.append(f"{key}: {len(value)} items")
    return "\n".join(lines) + "\n"
