"""Bot roster (roster.json) with hot-reload and live SQLite enrichment."""

from __future__ import annotations

import json
import os
import threading
from typing import Any, Dict, List, Optional, Tuple

from agent_bridge import config, db
from agent_bridge.errors import BridgeError

ROSTER_VERSION = 1
ACTIVE_AGENT_STATUSES = ("registered", "running", "waiting_input")
BOT_STATUSES = ("active", "idle", "archived")

_lock = threading.RLock()
_cache: Dict[str, Any] = {
    "path": "",
    "mtime": None,
    "data": {
        "version": ROSTER_VERSION,
        "section_id": "",
        "next_index": 1,
        "performance_meta": None,
        "bots": [],
    },
    "error": None,
}


def roster_path() -> str:
    return config.roster_path()


def empty_roster() -> Dict[str, Any]:
    return {
        "version": ROSTER_VERSION,
        "section_id": "",
        "next_index": 1,
        "performance_meta": None,
        "bots": [],
    }


def _normalize_string_list(raw: Any, field: str) -> List[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise BridgeError("bad_args", f"{field} must be an array of strings", exit_code=2, http_status=400)
    out: List[str] = []
    for i, item in enumerate(raw):
        if not isinstance(item, str):
            raise BridgeError(
                "bad_args",
                f"{field}[{i}] must be a string",
                exit_code=2,
                http_status=400,
            )
        text = item.strip()
        if text:
            out.append(text)
    return out


def _normalize_performance_meta(raw: Any) -> Optional[Dict[str, Any]]:
    """Optional top-level growth-cycle metadata. Absent / null → None."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise BridgeError("bad_args", "performance_meta must be an object", exit_code=2, http_status=400)
    return {
        "updated_at": str(raw.get("updated_at") or "").strip() or None,
        "cycle": str(raw.get("cycle") or "").strip() or None,
        "philosophy": str(raw.get("philosophy") or "").strip() or None,
    }


def _normalize_performance(raw: Any, index: int) -> Optional[Dict[str, Any]]:
    """Optional per-bot growth scorecard. Absent / null → None."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise BridgeError(
            "bad_args",
            f"bots[{index}].performance must be an object",
            exit_code=2,
            http_status=400,
        )
    score_raw = raw.get("score")
    rank_raw = raw.get("rank")
    score: Optional[float] = None
    rank: Optional[int] = None
    if score_raw is not None and score_raw != "":
        try:
            score = float(score_raw)
        except (TypeError, ValueError) as exc:
            raise BridgeError(
                "bad_args",
                f"bots[{index}].performance.score must be a number",
                exit_code=2,
                http_status=400,
            ) from exc
        if score != int(score):
            pass  # allow fractional scores
        else:
            score = int(score)
    if rank_raw is not None and rank_raw != "":
        try:
            rank = int(rank_raw)
        except (TypeError, ValueError) as exc:
            raise BridgeError(
                "bad_args",
                f"bots[{index}].performance.rank must be an integer",
                exit_code=2,
                http_status=400,
            ) from exc
    grade = str(raw.get("grade") or "").strip() or None
    growth_tip = str(raw.get("growth_tip") or "").strip() or None
    updated_at = str(raw.get("updated_at") or "").strip() or None
    return {
        "score": score,
        "rank": rank,
        "grade": grade,
        "strengths": _normalize_string_list(raw.get("strengths"), f"bots[{index}].performance.strengths"),
        "weaknesses": _normalize_string_list(raw.get("weaknesses"), f"bots[{index}].performance.weaknesses"),
        "growth_tip": growth_tip,
        "updated_at": updated_at,
    }


def _normalize_bot(raw: Any, index: int) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise BridgeError("bad_args", f"bots[{index}] must be an object", exit_code=2, http_status=400)
    code = str(raw.get("code") or "").strip()
    name = str(raw.get("name") or "").strip()
    if not code:
        raise BridgeError("bad_args", f"bots[{index}].code is required", exit_code=2, http_status=400)
    if not name:
        raise BridgeError("bad_args", f"bots[{index}].name is required", exit_code=2, http_status=400)
    status = str(raw.get("status") or "active").strip() or "active"
    if status not in BOT_STATUSES:
        raise BridgeError(
            "bad_args",
            f"bots[{index}].status must be one of {', '.join(BOT_STATUSES)}",
            exit_code=2,
            http_status=400,
        )
    agent_id = raw.get("agent_id")
    feishu_url = raw.get("feishu_url")
    archived_at = raw.get("archived_at")
    performance = _normalize_performance(raw.get("performance"), index)
    return {
        "code": code,
        "agent_id": str(agent_id).strip() if agent_id not in (None, "") else None,
        "name": name,
        "status": status,
        "project": str(raw.get("project") or "").strip() or None,
        "bridge_project": str(raw.get("bridge_project") or "").strip() or None,
        "bridge_task": str(raw.get("bridge_task") or "").strip() or None,
        "repo": str(raw.get("repo") or "").strip() or None,
        "feishu_url": str(feishu_url).strip() if feishu_url not in (None, "") else None,
        "created_at": str(raw.get("created_at") or "").strip() or None,
        "archived_at": str(archived_at).strip() if archived_at not in (None, "") else None,
        "performance": performance,
    }


def validate_roster(payload: Any) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise BridgeError("bad_args", "roster body must be a JSON object", exit_code=2, http_status=400)
    version = payload.get("version", ROSTER_VERSION)
    try:
        version_i = int(version)
    except (TypeError, ValueError) as exc:
        raise BridgeError("bad_args", "version must be an integer", exit_code=2, http_status=400) from exc
    if version_i != ROSTER_VERSION:
        raise BridgeError(
            "bad_args",
            f"unsupported roster version: {version_i} (expected {ROSTER_VERSION})",
            exit_code=2,
            http_status=400,
        )
    bots_raw = payload.get("bots")
    if bots_raw is None:
        bots_raw = []
    if not isinstance(bots_raw, list):
        raise BridgeError("bad_args", "bots must be an array", exit_code=2, http_status=400)
    bots = [_normalize_bot(item, i) for i, item in enumerate(bots_raw)]
    codes = [b["code"] for b in bots]
    if len(codes) != len(set(codes)):
        raise BridgeError("bad_args", "bot codes must be unique", exit_code=2, http_status=400)
    next_index = payload.get("next_index", len(bots) + 1)
    try:
        next_index_i = int(next_index)
    except (TypeError, ValueError) as exc:
        raise BridgeError("bad_args", "next_index must be an integer", exit_code=2, http_status=400) from exc
    section_id = str(payload.get("section_id") or "").strip()
    performance_meta = _normalize_performance_meta(payload.get("performance_meta"))
    return {
        "version": ROSTER_VERSION,
        "section_id": section_id,
        "next_index": max(1, next_index_i),
        "performance_meta": performance_meta,
        "bots": bots,
    }


def _read_file(path: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if not os.path.isfile(path):
        return empty_roster(), None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except json.JSONDecodeError as exc:
        return None, f"invalid roster JSON: {exc}"
    except OSError as exc:
        return None, f"cannot read roster: {exc}"
    try:
        return validate_roster(raw), None
    except BridgeError as exc:
        return None, exc.message


def _file_mtime(path: str) -> Optional[float]:
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def load_roster(force: bool = False) -> Dict[str, Any]:
    """Return cached roster, hot-reloading when mtime changes.

    On parse failure, keep the last valid cache and attach a non-fatal error.
    """
    path = roster_path()
    mtime = _file_mtime(path)
    with _lock:
        same_path = _cache["path"] == path
        same_mtime = same_path and _cache["mtime"] == mtime and mtime is not None
        if not force and same_mtime and _cache.get("data") is not None:
            out = dict(_cache["data"])
            out["bots"] = [dict(b) for b in out.get("bots") or []]
            if _cache.get("error"):
                out = dict(out)
                # error is attached at API layer; keep raw for callers
            return {"roster": out, "error": _cache.get("error"), "path": path, "mtime": mtime}

        data, err = _read_file(path)
        if data is not None:
            _cache["path"] = path
            _cache["mtime"] = mtime
            _cache["data"] = data
            _cache["error"] = None
            out = dict(data)
            out["bots"] = [dict(b) for b in data.get("bots") or []]
            return {"roster": out, "error": None, "path": path, "mtime": mtime}

        # Keep last valid cache when parse fails.
        if same_path and _cache.get("data") is not None:
            _cache["error"] = err
            # Do not update mtime so a later fix still reloads; but track warning.
            out = dict(_cache["data"])
            out["bots"] = [dict(b) for b in out.get("bots") or []]
            return {"roster": out, "error": err, "path": path, "mtime": _cache.get("mtime")}

        # No prior cache: empty roster + error.
        empty = empty_roster()
        _cache["path"] = path
        _cache["mtime"] = None
        _cache["data"] = empty
        _cache["error"] = err
        return {"roster": dict(empty), "error": err, "path": path, "mtime": None}


def write_roster(payload: Any) -> Dict[str, Any]:
    """Validate and atomically replace roster.json (mode 0o600)."""
    validated = validate_roster(payload)
    path = roster_path()
    parent = os.path.dirname(path) or "."
    os.makedirs(parent, exist_ok=True)
    tmp = os.path.join(parent, f".roster.{os.getpid()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(validated, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except OSError as exc:
        try:
            if os.path.isfile(tmp):
                os.unlink(tmp)
        except OSError:
            pass
        raise BridgeError("io_error", f"cannot write roster: {exc}", exit_code=1, http_status=500) from exc

    with _lock:
        _cache["path"] = path
        _cache["mtime"] = _file_mtime(path)
        _cache["data"] = validated
        _cache["error"] = None

    out = dict(validated)
    out["bots"] = [dict(b) for b in validated["bots"]]
    return {"ok": True, "path": path, "roster": out}


def reset_cache() -> None:
    """Test helper: clear in-memory roster cache."""
    with _lock:
        _cache["path"] = ""
        _cache["mtime"] = None
        _cache["data"] = empty_roster()
        _cache["error"] = None


def _task_summary(task: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "task_id": task.get("task_id"),
        "status": task.get("status"),
        "cli": task.get("cli"),
        "purpose": task.get("purpose"),
        "repo_path": task.get("repo_path"),
        "work_task_id": task.get("work_task_id"),
        "created_at": task.get("created_at"),
        "updated_at": task.get("updated_at"),
    }


def _resolve_bridge_refs(bot: Dict[str, Any]) -> Dict[str, Any]:
    project_id = bot.get("bridge_project")
    task_id = bot.get("bridge_task")
    bridge_project = None
    bridge_task = None
    if project_id:
        row = db.connect()
        try:
            prow = row.execute("SELECT project_id, name, status FROM projects WHERE project_id=?", (project_id,)).fetchone()
            if prow:
                bridge_project = {
                    "project_id": prow["project_id"],
                    "name": prow["name"],
                    "status": prow["status"],
                    "title": prow["name"],
                }
        finally:
            row.close()
    if task_id:
        con = db.connect()
        try:
            trow = con.execute(
                "SELECT task_id, title, status, project_id FROM work_tasks WHERE task_id=?",
                (task_id,),
            ).fetchone()
            if trow:
                bridge_task = {
                    "task_id": trow["task_id"],
                    "title": trow["title"],
                    "status": trow["status"],
                    "project_id": trow["project_id"],
                }
        finally:
            con.close()
    return {"bridge_project_ref": bridge_project, "bridge_task_ref": bridge_task}


def compute_effective_state(
    bot: Dict[str, Any],
    active_tasks: List[Dict[str, Any]],
) -> str:
    if bot.get("archived_at") or bot.get("status") == "archived":
        return "archived"
    statuses = {str(t.get("status") or "") for t in active_tasks}
    if "waiting_input" in statuses:
        return "waiting_input"
    if bot.get("status") == "active" or "running" in statuses:
        return "active"
    return "idle"


def enrich_bot(bot: Dict[str, Any], all_tasks: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    name = bot.get("name") or ""
    if all_tasks is None:
        matched = db.list_tasks(owner_bot=name)
    else:
        matched = [t for t in all_tasks if t.get("owner_bot") == name]
    matched_sorted = sorted(
        matched,
        key=lambda t: (t.get("updated_at") or t.get("created_at") or "", t.get("task_id") or ""),
        reverse=True,
    )
    active_tasks = [t for t in matched_sorted if t.get("status") in ACTIVE_AGENT_STATUSES]
    latest = matched_sorted[0] if matched_sorted else None
    counts: Dict[str, int] = {}
    for t in matched:
        st = str(t.get("status") or "unknown")
        counts[st] = counts.get(st, 0) + 1
    refs = _resolve_bridge_refs(bot)
    effective = compute_effective_state(bot, active_tasks)
    out = dict(bot)
    out["effective_state"] = effective
    out["active_tasks"] = [_task_summary(t) for t in active_tasks]
    out["latest_task"] = _task_summary(latest) if latest else None
    out["task_counts"] = counts
    out["bridge_project_ref"] = refs["bridge_project_ref"]
    out["bridge_task_ref"] = refs["bridge_task_ref"]
    return out


def get_roster(include_archived: bool = False) -> Dict[str, Any]:
    loaded = load_roster()
    roster = loaded["roster"]
    bots = [enrich_bot(b) for b in roster.get("bots") or []]
    if not include_archived:
        bots = [b for b in bots if b.get("effective_state") != "archived" and b.get("status") != "archived"]
    # Ensure performance is always present (null when unrated) for API consumers.
    for bot in bots:
        if "performance" not in bot:
            bot["performance"] = None
        elif bot.get("performance") is not None and not isinstance(bot["performance"], dict):
            bot["performance"] = None
    performance_meta = roster.get("performance_meta")
    if performance_meta is not None and not isinstance(performance_meta, dict):
        performance_meta = None
    payload: Dict[str, Any] = {
        "ok": True,
        "path": loaded["path"],
        "version": roster.get("version", ROSTER_VERSION),
        "section_id": roster.get("section_id") or "",
        "next_index": roster.get("next_index", 1),
        "performance_meta": performance_meta,
        "bots": bots,
        "counts": {
            "total": len(bots),
            "active": sum(1 for b in bots if b.get("effective_state") == "active"),
            "waiting_input": sum(1 for b in bots if b.get("effective_state") == "waiting_input"),
            "idle": sum(1 for b in bots if b.get("effective_state") == "idle"),
            "archived": sum(1 for b in bots if b.get("effective_state") == "archived"),
        },
    }
    if loaded.get("error"):
        payload["error"] = loaded["error"]
        payload["warning"] = loaded["error"]
    return payload
