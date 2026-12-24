"""Install or upgrade agent-bridge and optional launchd/systemd daemon."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from agent_bridge import config, db
from agent_bridge.errors import BridgeError

COPY_NAMES = (
    "agent_bridge",
    "bin",
    "service",
    "skill",
    "pyproject.toml",
    "requirements.txt",
    "README.md",
)


def _which(name: str) -> Optional[str]:
    return shutil.which(name)


def check_prereqs() -> Dict[str, str]:
    missing = []
    found = {}
    for name in ("python3", "tmux", "git"):
        path = _which(name)
        if not path:
            missing.append(name)
        else:
            found[name] = path
    if missing:
        raise BridgeError("prereq", "missing tools: " + ", ".join(missing), exit_code=3, http_status=503)
    return found


def _copy_tree(src_root: str, dest_root: str) -> None:
    os.makedirs(dest_root, exist_ok=True)
    for name in COPY_NAMES:
        src = os.path.join(src_root, name)
        dest = os.path.join(dest_root, name)
        if not os.path.exists(src):
            continue
        if os.path.isdir(src):
            if os.path.isdir(dest):
                shutil.rmtree(dest)
            shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(src, dest)
    bin_path = os.path.join(dest_root, "bin", "agent-bridge")
    if os.path.isfile(bin_path):
        os.chmod(bin_path, 0o755)


def sync_install(source: Optional[str] = None, repo_url: str = config.REPO_URL) -> str:
    dest = config.install_home()
    src = source or os.environ.get("AGENT_BRIDGE_SOURCE") or ""
    if not src:
        here = config.package_root()
        if os.path.isdir(os.path.join(here, "agent_bridge")):
            src = here
    if src and os.path.isdir(os.path.join(src, "agent_bridge")):
        _copy_tree(os.path.abspath(src), dest)
        return dest

    git = _which("git")
    if not git:
        raise BridgeError("prereq", "git not found", exit_code=3)
    if os.path.isdir(os.path.join(dest, ".git")):
        proc = subprocess.run(
            [git, "-C", dest, "pull", "--ff-only"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if proc.returncode != 0:
            raise BridgeError("launch", f"git pull failed: {proc.stderr.strip()}", exit_code=4)
        return dest
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.isdir(dest) and os.listdir(dest):
        _copy_tree(dest, dest)
    proc = subprocess.run(
        [git, "clone", repo_url, dest],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if proc.returncode != 0:
        raise BridgeError("launch", f"git clone failed: {proc.stderr.strip()}", exit_code=4)
    return dest


def _render_template(path: str, mapping: Dict[str, str]) -> str:
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    for key, value in mapping.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def install_daemon(install_dir: str, skip: bool = False) -> Dict[str, Any]:
    if skip or os.environ.get("AGENT_BRIDGE_SKIP_DAEMON") == "1":
        return {"installed": False, "reason": "skipped"}
    python = sys.executable or _which("python3") or "python3"
    log_path = os.path.join(config.dispatch_home(), "logs", "agent-bridge.service.log")
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    mapping = {
        "PYTHON": python,
        "INSTALL_DIR": install_dir,
        "DISPATCH_HOME": config.dispatch_home(),
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "LOG": log_path,
        "HOST": config.host(),
        "PORT": str(config.port()),
    }
    system = platform.system()
    if system == "Darwin":
        tmpl = os.path.join(install_dir, "service", "launchd.plist.tmpl")
        dest = os.path.expanduser("~/Library/LaunchAgents/com.agent-bridge.plist")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8") as fh:
            fh.write(_render_template(tmpl, mapping))
        subprocess.run(["launchctl", "unload", dest], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        proc = subprocess.run(["launchctl", "load", dest], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return {"installed": proc.returncode == 0, "kind": "launchd", "path": dest, "detail": proc.stderr.strip()}
    if system == "Linux":
        tmpl = os.path.join(install_dir, "service", "systemd.service.tmpl")
        dest_dir = os.path.expanduser("~/.config/systemd/user")
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, "agent-bridge.service")
        with open(dest, "w", encoding="utf-8") as fh:
            fh.write(_render_template(tmpl, mapping))
        subprocess.run(["systemctl", "--user", "daemon-reload"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        proc = subprocess.run(
            ["systemctl", "--user", "enable", "--now", "agent-bridge.service"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if proc.returncode != 0:
            # Fall back to a background serve if systemd user session is unavailable.
            _spawn_serve(install_dir)
            return {
                "installed": True,
                "kind": "background",
                "path": dest,
                "detail": proc.stderr.strip() or "systemd user session unavailable; started background serve",
            }
        return {"installed": True, "kind": "systemd", "path": dest}
    _spawn_serve(install_dir)
    return {"installed": True, "kind": "background", "detail": f"unsupported platform {system}"}


def _spawn_serve(install_dir: str) -> None:
    env = os.environ.copy()
    env["PYTHONPATH"] = install_dir + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["AGENT_DISPATCH_HOME"] = config.dispatch_home()
    log_path = os.path.join(config.dispatch_home(), "logs", "agent-bridge.service.log")
    log_fh = open(log_path, "a", encoding="utf-8")
    subprocess.Popen(
        [sys.executable or "python3", "-m", "agent_bridge", "serve"],
        cwd=install_dir,
        env=env,
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )


def wait_health(timeout: float = 8.0) -> Dict[str, Any]:
    url = f"http://{config.host()}:{config.port()}/health"
    deadline = time.time() + timeout
    last_error = "timeout"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                import json

                data = json.loads(resp.read().decode("utf-8"))
                if not isinstance(data, dict):
                    last_error = "health response is not an object"
                elif not config.health_matches_local_db(data):
                    last_error = config.health_conflict_detail(data)
                elif data.get("ok"):
                    return data
                else:
                    last_error = data.get("message") or "health not ok"
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            last_error = str(exc)
        time.sleep(0.3)
    raise BridgeError("prereq", f"health check failed: {last_error}", exit_code=3, http_status=503)


def run_init(
    source: Optional[str] = None,
    skip_daemon: bool = False,
    webhook_url: str = "",
    webhook_auth: str = "",
    host: str = "",
    port: Optional[int] = None,
) -> Dict[str, Any]:
    tools = check_prereqs()
    install_dir = sync_install(source=source)
    config.ensure_runtime_dirs()
    db.init_db()
    updates: Dict[str, Any] = {}
    if host:
        updates["host"] = host
    if port:
        updates["port"] = int(port)
    if webhook_url:
        updates["webhook_url"] = webhook_url
    if webhook_auth:
        updates["webhook_auth"] = webhook_auth
    cfg = config.write_config(updates)
    daemon = install_daemon(install_dir, skip=skip_daemon)
    health: Dict[str, Any]
    if skip_daemon or os.environ.get("AGENT_BRIDGE_SKIP_DAEMON") == "1":
        health = {"ok": True, "skipped": True}
    else:
        try:
            health = wait_health()
        except BridgeError:
            _spawn_serve(install_dir)
            health = wait_health()
    return {
        "ok": True,
        "version": __import__("agent_bridge").__version__,
        "install_home": install_dir,
        "dispatch_home": config.dispatch_home(),
        "tools": tools,
        "daemon": daemon,
        "dashboard": f"http://{cfg.get('host', config.host())}:{cfg.get('port', config.port())}/",
        "health_ok": bool(health.get("ok")),
        "callback_configured": bool(cfg.get("webhook_url")),
    }
