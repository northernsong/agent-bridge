"""Prerequisite and runtime diagnostics."""

from __future__ import annotations

import json
import os
import shutil
import urllib.error
import urllib.request
from typing import Any, Dict, List

from agent_bridge import config, db, tmux


def _check(name: str, ok: bool, detail: str) -> Dict[str, Any]:
    return {"name": name, "ok": ok, "detail": detail}


def run_doctor() -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    for tool in ("python3", "tmux", "git"):
        path = shutil.which(tool)
        checks.append(_check(tool, bool(path), path or "not found"))
    for cli in ("codex", "claude", "grok"):
        path = shutil.which(cli)
        checks.append(_check(cli, bool(path), path or "not found (optional until dispatch)"))

    config.ensure_runtime_dirs()
    try:
        db.init_db()
        db_ok = db.db_ok()
        checks.append(_check("database", db_ok, config.db_path()))
    except Exception as exc:
        checks.append(_check("database", False, str(exc)))

    tmux_ok, tmux_info = tmux.tmux_available()
    checks.append(_check("tmux_socket", tmux_ok, f"{config.tmux_socket()}: {tmux_info}"))

    service_ok = False
    service_detail = "not running"
    try:
        url = f"http://{config.host()}:{config.port()}/health"
        with urllib.request.urlopen(url, timeout=1.5) as resp:
            raw = resp.read().decode("utf-8")
            if resp.status != 200:
                service_detail = f"http {resp.status}"
            else:
                try:
                    payload = json.loads(raw) if raw else {}
                except json.JSONDecodeError:
                    payload = {}
                if not isinstance(payload, dict):
                    payload = {}
                if config.health_matches_local_db(payload):
                    service_ok = True
                    service_detail = f"http {resp.status}"
                else:
                    service_detail = config.health_conflict_detail(payload)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        service_detail = str(exc)
    checks.append(_check("service", service_ok, service_detail))

    required = [c for c in checks if c["name"] in ("python3", "tmux", "git", "database")]
    ok = all(c["ok"] for c in required)
    return {
        "ok": ok,
        "checks": checks,
        "dispatch_home": config.dispatch_home(),
        "dashboard": f"http://{config.host()}:{config.port()}/",
        "callback_configured": bool(config.webhook_url() or os.path.isfile(config.notify_script())),
    }
