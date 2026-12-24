"""Task registration, state transitions, reply validation, lost detection."""

from __future__ import annotations

import datetime
import json
import os
import shutil
import signal
import subprocess
import time
import uuid
from typing import Any, Dict, List, Optional

from agent_bridge import config, db, notify, tmux
from agent_bridge.errors import BridgeError
from agent_bridge.reply import build_reply_result, write_reply_file
from agent_bridge.worktree import allocate_worktree_target

SUPPORTED_CLI = ("codex", "claude", "grok")
SCENARIOS = ("dev", "small", "deep", "deep-small", "review", "review-small")
APPROVAL_POLICIES = ("on-request", "untrusted", "never")


def _now_day() -> str:
    return datetime.datetime.now().strftime("%Y%m%d")


def takeover_template(cli: str) -> str:
    if cli == "codex":
        return "codex resume {session_id}"
    if cli == "claude":
        return "claude --resume {session_id}"
    if cli == "grok":
        return "grok -r {session_id}"
    return ""


def render_takeover(cli: str, session_id: Optional[str]) -> Optional[str]:
    if not session_id:
        return None
    tmpl = takeover_template(cli)
    return tmpl.replace("{session_id}", session_id) if tmpl else None


def _require_cli(cli: str) -> None:
    if cli not in SUPPORTED_CLI:
        raise BridgeError("bad_args", f"unsupported cli: {cli} (supports codex, claude, grok)", exit_code=2)
    if not shutil.which(cli):
        raise BridgeError("prereq", f"{cli} CLI not found", exit_code=3, http_status=503)


def _require_tools() -> None:
    if not shutil.which("python3") and not shutil.which("python"):
        raise BridgeError("prereq", "python3 not found", exit_code=3, http_status=503)
    if not shutil.which("tmux"):
        raise BridgeError("prereq", "tmux not found", exit_code=3, http_status=503)


def _reject_banned_model(model: str) -> None:
    lowered = (model or "").lower()
    if "6.1" in lowered or "gpt-6.1" in lowered:
        raise BridgeError("bad_args", "6.1 models are not allowed; use gpt-6.3-astra", exit_code=2)


def _git_root(repo: str) -> str:
    path = os.path.abspath(os.path.expanduser(repo))
    if not os.path.isdir(path):
        raise BridgeError("prereq", "repo path not found", exit_code=3, http_status=400)
    proc = subprocess.run(
        ["git", "-C", path, "rev-parse", "--show-toplevel"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if proc.returncode != 0:
        raise BridgeError("prereq", f"not a git repository: {path}", exit_code=3, http_status=400)
    return proc.stdout.strip()


def _write_prompt(task_id: str, turn: int, prompt: Optional[str], prompt_file: Optional[str]) -> str:
    dest = os.path.join(config.prompts_dir(), f"{task_id}.turn{turn}.txt")
    if prompt_file:
        src = os.path.abspath(os.path.expanduser(prompt_file))
        if not os.path.isfile(src):
            raise BridgeError("bad_args", f"prompt file not found: {prompt_file}", exit_code=2)
        shutil.copyfile(src, dest)
    elif prompt is not None:
        with open(dest, "w", encoding="utf-8") as fh:
            fh.write(prompt if prompt.endswith("\n") else prompt + "\n")
    else:
        raise BridgeError("bad_args", "prompt or prompt_file is required", exit_code=2)
    return dest


def _runner_shell_command(task_id: str, turn: int) -> str:
    root = config.package_root()
    python = shutil.which("python3") or "python3"
    home = config.dispatch_home()
    env_prefix = (
        f"PYTHONPATH={_sh_quote(root)} "
        f"AGENT_DISPATCH_HOME={_sh_quote(home)} "
        f"AGENT_DISPATCH_TMUX_SOCKET={_sh_quote(config.tmux_socket())} "
        f"AGENT_DISPATCH_TMUX_SESSION={_sh_quote(config.tmux_session())} "
    )
    if os.environ.get("AGENT_DISPATCH_WEBHOOK_URL"):
        env_prefix += f"AGENT_DISPATCH_WEBHOOK_URL={_sh_quote(os.environ['AGENT_DISPATCH_WEBHOOK_URL'])} "
    if os.environ.get("AGENT_DISPATCH_DISABLE_NATIVE_HOOKS"):
        env_prefix += (
            "AGENT_DISPATCH_DISABLE_NATIVE_HOOKS="
            f"{_sh_quote(os.environ['AGENT_DISPATCH_DISABLE_NATIVE_HOOKS'])} "
        )
    if os.environ.get("AGENT_BRIDGE_CONFIG"):
        env_prefix += f"AGENT_BRIDGE_CONFIG={_sh_quote(os.environ['AGENT_BRIDGE_CONFIG'])} "
    if os.environ.get("PATH"):
        env_prefix += f"PATH={_sh_quote(os.environ['PATH'])} "
    # Extra mock-control vars used by the test suite.
    for key, value in os.environ.items():
        if key.startswith("MOCK_") or key.startswith("AGENT_BRIDGE_"):
            env_prefix += f"{key}={_sh_quote(value)} "
    return (
        f"exec env {env_prefix}{_sh_quote(python)} -u -m agent_bridge.runners.run_agent "
        f"--task {_sh_quote(task_id)} --turn {int(turn)}"
    )


def _sh_quote(value: str) -> str:
    return "'" + value.replace("'", "'\"'\"'") + "'"


def pending_summary(task_id: str) -> Optional[Dict[str, Any]]:
    path = os.path.join(config.state_dir(), f"{task_id}.pending.json")
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return {
            "method": data.get("method"),
            "summary": data.get("summary"),
            "created_at": data.get("created_at"),
            "reply_hint": data.get("reply_hint"),
            "request_id": data.get("request_id"),
            "cli": data.get("cli"),
            "params": data.get("params"),
        }
    except (OSError, json.JSONDecodeError):
        return None


def reconcile_lost(grace_seconds: int = 5) -> List[str]:
    marked: List[str] = []
    windows = tmux.list_windows()
    now = datetime.datetime.now()
    for task in db.list_tasks(running_only=True):
        state = windows.get(task["task_id"], {}).get("state", "missing")
        if state == "alive":
            continue
        updated = task.get("updated_at") or ""
        try:
            updated_dt = datetime.datetime.strptime(updated, "%Y-%m-%d %H:%M:%S")
            age = (now - updated_dt).total_seconds()
        except ValueError:
            age = grace_seconds
        if age >= grace_seconds:
            changed = db.update_task_if_status(
                task["task_id"],
                {"status": "lost"},
                config.ACTIVE_STATUSES,
            )
            if changed:
                db.add_event(task["task_id"], int(task.get("turn_no") or 1), "lost", state)
                marked.append(task["task_id"])
                from agent_bridge.work_tasks import on_agent_task_finished

                fresh = db.get_task(task["task_id"]) or task
                on_agent_task_finished(fresh, status="lost")
    return marked


def serialize_task(task: Dict[str, Any], tail: int = 0) -> Dict[str, Any]:
    windows = tmux.list_windows()
    info = windows.get(task["task_id"], {"state": "missing", "pane_exit_status": None})
    sid = task.get("session_id") or None
    item = {
        "ok": True,
        "task_id": task["task_id"],
        "owner_bot": task["owner_bot"],
        "purpose": task.get("purpose"),
        "scenario": task.get("scenario"),
        "cli": task["cli"],
        "model": task.get("model"),
        "permission": task.get("permission"),
        "approval_policy": task.get("approval_policy"),
        "session_id": sid,
        "status": task["status"],
        "turn_no": task.get("turn_no"),
        "notified_turn": task.get("notified_turn"),
        "notified_by": task.get("notified_by"),
        "exit_code": task.get("exit_code"),
        "tmux_window": task.get("tmux_window"),
        "tmux_window_state": info.get("state", "missing"),
        "tmux_alive": info.get("state") == "alive",
        "repo_path": task.get("repo_path"),
        "worktree_path": task.get("worktree_path"),
        "branch": task.get("branch"),
        "log_path": task.get("log_path"),
        "attach_cmd": tmux.attach_cmd(task["task_id"]),
        "takeover_cmd": render_takeover(task["cli"], sid),
        "updated_at": task.get("updated_at"),
        "created_at": task.get("created_at"),
        "pending_request_id": task.get("pending_request_id"),
        "pending_method": task.get("pending_method"),
        "work_task_id": task.get("work_task_id"),
    }
    pending = pending_summary(task["task_id"]) if task["status"] == "waiting_input" else None
    if pending is not None:
        item["pending_request"] = pending
    if tail > 0 and task.get("log_path") and os.path.isfile(task["log_path"]):
        with open(task["log_path"], "r", encoding="utf-8", errors="replace") as fh:
            item["log_tail"] = fh.read().splitlines()[-tail:]
    return item


def dispatch(
    owner_bot: str,
    repo: str,
    prompt: Optional[str] = None,
    prompt_file: Optional[str] = None,
    cli: str = "codex",
    model: str = "",
    scenario: str = "dev",
    worktree: str = "new",
    branch: str = "",
    worktree_name: str = "",
    permission: str = "default",
    approval_policy: str = "",
    purpose: str = "",
    dry_run: bool = False,
    work_task_id: str = "",
    notify_enabled: bool = True,
) -> Dict[str, Any]:
    if not owner_bot:
        raise BridgeError("bad_args", "owner_bot is required", exit_code=2)
    if not repo:
        raise BridgeError("bad_args", "repo is required", exit_code=2)
    if worktree not in ("new", "none"):
        raise BridgeError("bad_args", "worktree must be new|none", exit_code=2)
    if permission not in ("default", "bypass"):
        raise BridgeError("bad_args", "permission must be default|bypass", exit_code=2)
    if permission == "bypass" and worktree != "new":
        raise BridgeError("bad_args", "permission bypass is only allowed with worktree new", exit_code=2)
    if scenario and scenario not in SCENARIOS:
        raise BridgeError("bad_args", f"unsupported scenario: {scenario}", exit_code=2)
    if not approval_policy:
        approval_policy = "never" if permission == "bypass" else "on-request"
    if approval_policy not in APPROVAL_POLICIES:
        raise BridgeError("bad_args", "approval_policy must be on-request|untrusted|never", exit_code=2)
    if approval_policy == "never" and permission != "bypass":
        raise BridgeError(
            "bad_args",
            "approval_policy never is only allowed with permission bypass",
            exit_code=2,
        )

    _require_tools()
    _require_cli(cli)
    repo_path = _git_root(repo)
    if not model:
        model = config.default_model(cli)
    _reject_banned_model(model)

    config.ensure_runtime_dirs()
    db.init_db()
    bound_work_task_id = (work_task_id or "").strip()
    if bound_work_task_id:
        from agent_bridge.work_tasks import require_work_task

        require_work_task(bound_work_task_id)
    task_id = db.allocate_task_id(_now_day())
    worktree_path = repo_path
    branch_name = ""
    if worktree == "new":
        worktree_path, branch_name, _slug = allocate_worktree_target(
            repo_path,
            task_id,
            worktree_name=worktree_name,
            branch=branch,
            purpose=purpose,
        )
        os.makedirs(os.path.dirname(worktree_path), exist_ok=True)
        if not dry_run:
            proc = subprocess.run(
                ["git", "-C", repo_path, "worktree", "add", "-b", branch_name, worktree_path, "HEAD"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            if proc.returncode != 0:
                raise BridgeError(
                    "launch",
                    f"git worktree add failed: {proc.stderr.strip()}",
                    exit_code=4,
                    http_status=500,
                )

    _write_prompt(task_id, 1, prompt, prompt_file)
    log_path = os.path.join(config.logs_dir(), f"{task_id}.log")
    session_id = str(uuid.uuid4()) if cli == "claude" else ""
    attach = tmux.attach_cmd(task_id)
    db.insert_task(
        {
            "task_id": task_id,
            "owner_bot": owner_bot,
            "purpose": purpose,
            "scenario": scenario,
            "cli": cli,
            "model": model,
            "permission": permission,
            "approval_policy": approval_policy,
            "repo_path": repo_path,
            "worktree_path": worktree_path,
            "branch": branch_name,
            "tmux_window": f"{config.tmux_session()}:{task_id}",
            "session_id": session_id or None,
            "turn_no": 1,
            "status": "registered",
            "log_path": log_path,
            "attach_cmd": attach,
            "takeover_cmd": takeover_template(cli),
            "work_task_id": bound_work_task_id or None,
            "notify_enabled": 1 if notify_enabled else 0,
        }
    )
    db.add_event(task_id, 1, "dispatch", f"{cli} {model}")
    if bound_work_task_id:
        from agent_bridge.work_tasks import on_agent_task_linked

        on_agent_task_linked(db.get_task(task_id) or {"task_id": task_id, "work_task_id": bound_work_task_id})

    if dry_run:
        payload = {
            "ok": True,
            "dry_run": True,
            "task_id": task_id,
            "tmux_target": f"{config.tmux_session()}:{task_id}",
            "worktree_path": worktree_path,
            "cli": cli,
            "model": model,
            "approval_policy": approval_policy,
            "status": "registered",
            "work_task_id": bound_work_task_id or None,
        }
        return payload

    try:
        tmux.new_window(task_id, worktree_path, _runner_shell_command(task_id, 1))
    except BridgeError:
        db.update_task(task_id, {"status": "failed"})
        from agent_bridge.work_tasks import on_agent_task_finished

        on_agent_task_finished(db.get_task(task_id) or {"task_id": task_id}, status="failed")
        raise

    time.sleep(1)
    task = db.get_task(task_id) or {}
    payload = serialize_task(task)
    payload["ok"] = True
    return payload


def _resolve_task(task_id: str = "", session_id: str = "") -> Dict[str, Any]:
    task = None
    if task_id:
        task = db.get_task(task_id)
    elif session_id:
        task = db.get_task_by_session(session_id)
    if not task:
        raise BridgeError("not_found", "task not found", exit_code=5, http_status=404)
    return task


def resume(
    task_id: str = "",
    session_id: str = "",
    prompt: Optional[str] = None,
    prompt_file: Optional[str] = None,
    model: str = "",
    approval_policy: str = "",
) -> Dict[str, Any]:
    db.init_db()
    reconcile_lost()
    task = _resolve_task(task_id, session_id)
    if not task.get("session_id"):
        raise BridgeError("not_found", f"task {task['task_id']} has no session_id yet", exit_code=5, http_status=404)
    if model:
        _reject_banned_model(model)
    if approval_policy and approval_policy not in APPROVAL_POLICIES:
        raise BridgeError("bad_args", f"invalid approval_policy: {approval_policy}", exit_code=2)

    state = tmux.window_state(task["task_id"])
    if state == "alive":
        raise BridgeError(
            "still_running",
            f"task {task['task_id']} is still running (status={task['status']})",
            exit_code=6,
            http_status=409,
        )

    turn = int(task.get("turn_no") or 1) + 1
    _write_prompt(task["task_id"], turn, prompt, prompt_file)
    for name in (
        f"{task['task_id']}.stop",
        f"{task['task_id']}.pending.json",
        f"{task['task_id']}.reply.json",
    ):
        try:
            os.remove(os.path.join(config.state_dir(), name))
        except FileNotFoundError:
            pass

    updates: Dict[str, Any] = {"turn_no": turn, "status": "registered", "exit_code": None}
    if model:
        updates["model"] = model
    if approval_policy:
        updates["approval_policy"] = approval_policy
    db.update_task(task["task_id"], updates)
    db.add_event(task["task_id"], turn, "resume", None)

    cwd = task.get("worktree_path") or task.get("repo_path") or os.path.expanduser("~")
    if not os.path.isdir(cwd):
        cwd = os.path.expanduser("~")
    if state == "dead":
        tmux.kill_window(task["task_id"])
    tmux.new_window(task["task_id"], cwd, _runner_shell_command(task["task_id"], turn))
    time.sleep(1)
    fresh = db.get_task(task["task_id"]) or task
    payload = serialize_task(fresh)
    payload["ok"] = True
    return payload


def reply(
    task_id: str,
    action: str,
    answer: str = "",
    raw_json: str = "",
) -> Dict[str, Any]:
    db.init_db()
    task = _resolve_task(task_id)
    pending_path = os.path.join(config.state_dir(), f"{task_id}.pending.json")
    reply_path = os.path.join(config.state_dir(), f"{task_id}.reply.json")
    if task.get("status") != "waiting_input" or not os.path.isfile(pending_path):
        raise BridgeError(
            "not_waiting",
            f"task {task_id} is not waiting_input (status={task.get('status')})",
            exit_code=8,
            http_status=409,
        )
    with open(pending_path, "r", encoding="utf-8") as fh:
        pending = json.load(fh)
    result = build_reply_result(pending, action, answer=answer, raw_json=raw_json)
    write_reply_file(reply_path, pending, result)
    db.add_event(task_id, int(task.get("turn_no") or 1), "reply", action)
    return {
        "ok": True,
        "task_id": task_id,
        "method": pending.get("method"),
        "action": action,
        "result": result,
    }


def status(
    task_id: str = "",
    owner_bot: str = "",
    running_only: bool = False,
    tail: int = 0,
) -> Any:
    db.init_db()
    reconcile_lost()
    if task_id:
        task = db.get_task(task_id)
        if not task:
            raise BridgeError("not_found", f"task not found: {task_id}", exit_code=5, http_status=404)
        return serialize_task(task, tail=tail)
    tasks = db.list_tasks(owner_bot=owner_bot or None, running_only=running_only)
    return [serialize_task(t, tail=tail) for t in tasks]


def stop(task_id: str, force: bool = False) -> Dict[str, Any]:
    db.init_db()
    task = _resolve_task(task_id)
    pending = os.path.join(config.state_dir(), f"{task_id}.pending.json")
    reply_path = os.path.join(config.state_dir(), f"{task_id}.reply.json")
    for fp in (pending, reply_path):
        try:
            os.remove(fp)
        except FileNotFoundError:
            pass

    state = tmux.window_state(task_id)
    if state != "alive":
        if task.get("status") in config.ACTIVE_STATUSES:
            db.update_task(task_id, {"status": "stopped"})
        fresh = db.get_task(task_id) or task
        if fresh.get("status") == "stopped":
            from agent_bridge.work_tasks import on_agent_task_finished

            on_agent_task_finished(fresh, status="stopped")
        raise BridgeError(
            "window_missing",
            "window not running",
            exit_code=7,
            http_status=409,
            extra={
                "task_id": task_id,
                "status": fresh.get("status"),
                "tmux_window_state": state,
            },
        )

    stop_path = os.path.join(config.state_dir(), f"{task_id}.stop")
    with open(stop_path, "w", encoding="utf-8") as fh:
        fh.write("stop\n")

    wpid = tmux.pane_pid(task_id)
    desc = tmux.descendants(wpid) if wpid else []
    if not force and wpid:
        try:
            os.kill(wpid, signal.SIGINT)
        except OSError:
            pass
        for _ in range(10):
            if tmux.window_state(task_id) != "alive":
                break
            time.sleep(0.5)
    if tmux.window_state(task_id) == "alive" and wpid:
        try:
            os.kill(wpid, signal.SIGTERM)
        except OSError:
            pass
        for _ in range(6):
            if tmux.window_state(task_id) != "alive":
                break
            time.sleep(0.5)
    if tmux.window_state(task_id) == "alive":
        tmux.kill_window(task_id)
        time.sleep(1)
    time.sleep(0.5)

    fresh = db.get_task(task_id) or task
    if fresh.get("status") != "stopped":
        db.update_task_if_status(
            task_id,
            {"status": "stopped"},
            ("registered", "running", "waiting_input", "failed", "lost"),
        )
    leftover = [pid for pid in desc if tmux.pid_alive(pid)]
    if leftover:
        tmux.kill_pids(leftover, signal.SIGTERM)
        time.sleep(1)
        still = [pid for pid in leftover if tmux.pid_alive(pid)]
        tmux.kill_pids(still, signal.SIGKILL)

    db.add_event(task_id, int(task.get("turn_no") or 1), "stop", "force" if force else "graceful")
    fresh = db.get_task(task_id) or task
    if fresh.get("status") == "stopped":
        notify.send_terminal(fresh, "stopped", fresh.get("exit_code"), notified_by="runner")
    return {
        "ok": True,
        "task_id": task_id,
        "status": (db.get_task(task_id) or fresh).get("status"),
        "exit_code": (db.get_task(task_id) or fresh).get("exit_code"),
        "tmux_window_state": tmux.window_state(task_id),
        "notified_turn": (db.get_task(task_id) or fresh).get("notified_turn"),
        "notified_by": (db.get_task(task_id) or fresh).get("notified_by"),
    }


def health() -> Dict[str, Any]:
    config.ensure_runtime_dirs()
    db.init_db()
    reconcile_lost()
    tmux_ok, tmux_info = tmux.tmux_available()
    db_available = db.db_ok()
    counts = db.counts_by_status()
    alive = 0
    for name, info in tmux.list_windows().items():
        if name != "_idle" and info.get("state") == "alive":
            alive += 1
    ok = bool(tmux_ok and db_available)
    return {
        "ok": ok,
        "service": "agent-bridge",
        "version": __import__("agent_bridge").__version__,
        "host": config.host(),
        "port": config.port(),
        "tmux": {"ok": tmux_ok, "info": tmux_info, "socket": config.tmux_socket()},
        "db_path": config.db_path(),
        "database": {"ok": db_available, "path": config.db_path()},
        "runners_alive": alive,
        "counts": counts,
        "dashboard": f"http://{config.host()}:{config.port()}/",
    }


def summary() -> Dict[str, Any]:
    data = health()
    waiting = []
    for task in db.list_tasks():
        if task.get("status") == "waiting_input":
            waiting.append(serialize_task(task))
    data["waiting"] = waiting
    data["tasks"] = status()
    return data
