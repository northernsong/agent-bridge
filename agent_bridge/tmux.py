"""tmux -L agents window management."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Dict, List, Optional, Tuple

from agent_bridge import config
from agent_bridge.errors import BridgeError


def tmux_bin() -> str:
    path = shutil.which("tmux")
    if not path:
        raise BridgeError("prereq", "tmux not found", exit_code=3, http_status=503)
    return path


def run_tmux(args: List[str], check: bool = False, timeout: float = 10) -> subprocess.CompletedProcess:
    cmd = [tmux_bin(), "-L", config.tmux_socket()] + args
    return subprocess.run(
        cmd,
        check=check,
        timeout=timeout,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def has_session() -> bool:
    try:
        proc = run_tmux(["has-session", "-t", config.tmux_session()])
        return proc.returncode == 0
    except (BridgeError, subprocess.TimeoutExpired, FileNotFoundError):
        return False


def ensure_session() -> None:
    if has_session():
        return
    proc = run_tmux(["new-session", "-d", "-s", config.tmux_session(), "-n", "_idle"])
    if proc.returncode != 0 and not has_session():
        raise BridgeError(
            "launch",
            f"tmux new-session failed: {proc.stderr.strip()}",
            exit_code=4,
            http_status=500,
        )


def window_target(task_id: str) -> str:
    return f"{config.tmux_session()}:{task_id}"


def list_windows() -> Dict[str, Dict[str, Optional[int]]]:
    if not has_session():
        return {}
    proc = run_tmux(
        [
            "list-windows",
            "-t",
            config.tmux_session(),
            "-F",
            "#{window_name} #{pane_dead} #{pane_dead_status} #{pane_pid}",
        ]
    )
    if proc.returncode != 0:
        return {}
    out: Dict[str, Dict[str, Optional[int]]] = {}
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        name = parts[0]
        dead = parts[1] == "1"
        exit_status = None
        pane_pid = None
        if len(parts) >= 3 and parts[2].lstrip("-").isdigit():
            exit_status = int(parts[2])
        if len(parts) >= 4 and parts[3].isdigit():
            pane_pid = int(parts[3])
        out[name] = {
            "state": "dead" if dead else "alive",
            "pane_exit_status": exit_status,
            "pane_pid": pane_pid,
        }
    return out


def window_state(task_id: str) -> str:
    info = list_windows().get(task_id)
    if not info:
        return "missing"
    return str(info["state"])


def pane_pid(task_id: str) -> Optional[int]:
    info = list_windows().get(task_id)
    if not info:
        return None
    pid = info.get("pane_pid")
    return int(pid) if pid else None


def new_window(task_id: str, cwd: str, command: str) -> str:
    ensure_session()
    proc = run_tmux(
        [
            "new-window",
            "-d",
            "-t",
            f"{config.tmux_session()}:",
            "-n",
            task_id,
            "-c",
            cwd,
            "-P",
            "-F",
            "#{window_id}",
            command,
        ]
    )
    if proc.returncode != 0:
        raise BridgeError(
            "launch",
            f"tmux new-window failed: {proc.stderr.strip()}",
            exit_code=4,
            http_status=500,
        )
    window_id = proc.stdout.strip()
    run_tmux(["set-window-option", "-t", window_id, "remain-on-exit", "on"])
    return window_id


def kill_window(task_id: str) -> None:
    run_tmux(["kill-window", "-t", window_target(task_id)])


def attach_cmd(task_id: str) -> str:
    return f"tmux -L {config.tmux_socket()} attach -t {config.tmux_session()}:{task_id}"


def descendants(pid: int) -> List[int]:
    found: List[int] = []
    try:
        proc = subprocess.run(
            ["pgrep", "-P", str(pid)],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return found
    for line in proc.stdout.split():
        if not line.isdigit():
            continue
        child = int(line)
        found.extend(descendants(child))
        found.append(child)
    return found


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def kill_pids(pids: List[int], sig: int) -> None:
    for pid in pids:
        try:
            os.kill(pid, sig)
        except OSError:
            pass


def tmux_available() -> Tuple[bool, str]:
    try:
        proc = subprocess.run(
            [tmux_bin(), "-V"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5,
        )
        if proc.returncode == 0:
            return True, proc.stdout.strip()
        return False, proc.stderr.strip() or "tmux failed"
    except Exception as exc:
        return False, str(exc)
