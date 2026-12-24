"""Webhook / notify.sh callback delivery with per-turn terminal deduplication."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

from agent_bridge import config, db

WEBHOOK_USER_AGENT = "agent-bridge/0.1"


def _authorization_header(token: str) -> str:
    if token.lower().startswith("bearer "):
        return token
    return f"Bearer {token}"


def _webhook_headers(auth: str | None) -> Dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": WEBHOOK_USER_AGENT,
    }
    token = (auth or "").strip()
    if token:
        headers["Authorization"] = _authorization_header(token)
    return headers


def _curl_escape(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
    )


def _post_json_curl(url: str, raw: bytes, headers: Dict[str, str], timeout: float) -> str:
    curl = shutil.which("curl")
    if not curl:
        raise OSError("webhook curl unavailable")
    fd, payload_path = tempfile.mkstemp(prefix="agent-bridge-webhook-", suffix=".json")
    try:
        os.write(fd, raw)
        os.fchmod(fd, 0o600)
        os.close(fd)
        os.chmod(payload_path, 0o600)
        lines = [
            f'url = "{_curl_escape(url)}"',
            "request = POST",
            "silent",
            "show-error",
            f"max-time = {max(1, int(timeout))}",
            'write-out = "%{http_code}"',
            "output = /dev/null",
            f'data-binary = "@{_curl_escape(payload_path)}"',
        ]
        for key, value in headers.items():
            lines.append(f'header = "{_curl_escape(key)}: {_curl_escape(value)}"')
        config_text = "\n".join(lines) + "\n"
        proc = subprocess.run(
            [curl, "-K", "-"],
            input=config_text.encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout + 2,
            check=False,
        )
        status_text = proc.stdout.decode("utf-8", errors="replace").strip()
        try:
            status = int(status_text)
        except ValueError as exc:
            raise OSError("webhook curl failed") from exc
        if 200 <= status < 300:
            return f"webhook http={status}"
        raise OSError(f"webhook http={status}")
    finally:
        try:
            os.remove(payload_path)
        except OSError:
            pass


def _post_json(url: str, payload: Dict[str, Any], auth: str | None, timeout: float = 10) -> str:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = _webhook_headers(auth)
    req = urllib.request.Request(
        url,
        data=raw,
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return f"webhook http={resp.status}"
    except urllib.error.HTTPError as exc:
        try:
            exc.close()
        except Exception:
            pass
        if exc.code == 403 and shutil.which("curl"):
            return _post_json_curl(url, raw, headers, timeout)
        raise


def _notify_script(payload: Dict[str, Any], timeout: float = 10) -> str:
    script = config.notify_script()
    if not (os.path.isfile(script) and os.access(script, os.X_OK)):
        return "skipped"
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    subprocess.run(
        [script, "dispatch-wrapper"],
        input=raw,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=timeout,
        check=False,
    )
    return "notify.sh"


SKIPPED_NO_WEBHOOK = "skipped:no_webhook"


def notify_enabled_for(task: Optional[Dict[str, Any]]) -> bool:
    if not task:
        return True
    value = task.get("notify_enabled", 1)
    if value in (0, False, "0", "false", "False", "no", "off"):
        return False
    if value is None:
        return True
    return bool(value)


def deliver(payload: Dict[str, Any]) -> str:
    url, auth = config.resolve_webhook(payload.get("owner_bot"))
    try:
        if url:
            return _post_json(url, payload, auth)
        return _notify_script(payload)
    except (urllib.error.URLError, TimeoutError, OSError, subprocess.SubprocessError) as exc:
        return f"error:{exc}"


def log_tail(log_path: Optional[str], n: int = 15) -> str:
    if not log_path or not os.path.isfile(log_path):
        return ""
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()[-n:]
        return "\n".join(lines)[-1500:]
    except OSError:
        return ""


def send_waiting(
    task: Dict[str, Any],
    method: str,
    summary: str,
) -> str:
    payload = {
        "source": "dispatch-wrapper",
        "event": "waiting_input",
        "task_id": task.get("task_id"),
        "owner_bot": task.get("owner_bot"),
        "session_id": task.get("session_id"),
        "cli": task.get("cli"),
        "model": task.get("model"),
        "status": "waiting_input",
        "turn_no": task.get("turn_no"),
        "cwd": task.get("worktree_path") or task.get("repo_path"),
        "orca_terminal": None,
        "orca_pane": None,
        "pending_method": method,
        "summary": summary,
        "log_path": task.get("log_path"),
        "attach_cmd": task.get("attach_cmd"),
        "takeover_cmd": task.get("takeover_cmd"),
        "reply_hint": f"agent-bridge reply {task.get('task_id')} --approve | --deny | --answer <text>",
    }
    db.add_event(task["task_id"], int(task.get("turn_no") or 1), "waiting_input", summary)
    if not notify_enabled_for(task):
        return SKIPPED_NO_WEBHOOK
    return deliver(payload)


def send_terminal(
    task: Dict[str, Any],
    status: str,
    exit_code: Optional[int],
    notified_by: str = "runner",
) -> Dict[str, Any]:
    task_id = task["task_id"]
    turn_no = int(task.get("turn_no") or 1)
    fresh = db.get_task(task_id) or task
    if not db.claim_terminal_notify(task_id, turn_no, notified_by):
        return {"ok": True, "deduped": True, "turn_no": turn_no}
    payload = {
        "source": "dispatch-wrapper",
        "event": "stop",
        "task_id": task_id,
        "owner_bot": fresh.get("owner_bot"),
        "session_id": fresh.get("session_id"),
        "cli": fresh.get("cli"),
        "model": fresh.get("model"),
        "status": status,
        "exit_code": exit_code,
        "turn_no": turn_no,
        "cwd": fresh.get("worktree_path") or fresh.get("repo_path"),
        "log_path": fresh.get("log_path"),
        "tmux_target": fresh.get("tmux_window"),
        "attach_cmd": fresh.get("attach_cmd"),
        "takeover_cmd": fresh.get("takeover_cmd"),
        "orca_terminal": None,
        "orca_pane": None,
        "tail_output": log_tail(fresh.get("log_path")),
    }
    if not notify_enabled_for(fresh):
        result = SKIPPED_NO_WEBHOOK
    else:
        result = deliver(payload)
    db.add_event(task_id, turn_no, "turn_done", f"{status}:{result}")
    try:
        from agent_bridge.work_tasks import on_agent_task_finished

        latest = db.get_task(task_id) or fresh
        on_agent_task_finished(latest, status=status)
    except Exception:
        pass
    return {"ok": True, "deduped": False, "delivery": result, "turn_no": turn_no}
