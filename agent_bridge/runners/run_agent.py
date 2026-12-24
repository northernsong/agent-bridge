"""tmux window wrapper: launch the CLI runner, record status, send callbacks."""

from __future__ import annotations

import argparse
import atexit
import os
import signal
import subprocess
import sys
import time
from typing import List, Optional

from agent_bridge import config, db, notify
from agent_bridge.runners.common import make_logger

log = make_logger("wrapper")

FINISHED = False
CHILD: Optional[subprocess.Popen] = None
TASK_ID = ""
TURN = 1


def _log_path(task: dict) -> str:
    return task.get("log_path") or os.path.join(config.logs_dir(), f"{task['task_id']}.log")


def append_log(path: str, line: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def stop_file(task_id: str) -> str:
    return os.path.join(config.state_dir(), f"{task_id}.stop")


def python_exe() -> str:
    return sys.executable or "python3"


def runner_module(cli: str) -> str:
    if cli == "codex":
        return "agent_bridge.runners.codex_rpc"
    if cli == "grok":
        return "agent_bridge.runners.grok_acp"
    return "agent_bridge.runners.claude_stream"


def build_runner_cmd(task: dict, turn: int) -> List[str]:
    home = config.dispatch_home()
    prompt = os.path.join(config.prompts_dir(), f"{task['task_id']}.turn{turn}.txt")
    raw = os.path.join(config.state_dir(), f"{task['task_id']}.turn{turn}.events.jsonl")
    last = os.path.join(config.state_dir(), f"{task['task_id']}.turn{turn}.last.txt")
    cmd = [
        python_exe(),
        "-u",
        "-m",
        runner_module(task["cli"]),
        "--db",
        config.db_path(),
        "--home",
        home,
        "--task",
        task["task_id"],
        "--turn",
        str(turn),
        "--prompt-file",
        prompt,
        "--cwd",
        task.get("worktree_path") or task.get("repo_path") or os.path.expanduser("~"),
        "--model",
        task.get("model") or "",
        "--permission",
        task.get("permission") or "default",
        "--raw",
        raw,
        "--last",
        last,
        "--session-id",
        task.get("session_id") or "",
    ]
    if task["cli"] == "codex":
        cmd += ["--approval-policy", task.get("approval_policy") or "on-request"]
    return cmd


def finalize(task_id: str, status: str, exit_code: int, send_callback: bool = True) -> None:
    pending = os.path.join(config.state_dir(), f"{task_id}.pending.json")
    reply = os.path.join(config.state_dir(), f"{task_id}.reply.json")
    for fp in (pending, reply):
        try:
            os.remove(fp)
        except FileNotFoundError:
            pass
    db.update_task(
        task_id,
        {
            "status": status,
            "exit_code": exit_code,
            "pending_request_id": None,
            "pending_method": None,
            "pending_path": None,
            "reply_path": None,
            "pending_since": None,
        },
    )
    task = db.get_task(task_id)
    if task and send_callback:
        notify.send_terminal(task, status, exit_code, notified_by="runner")


def on_exit() -> None:
    global FINISHED, CHILD
    if CHILD is not None and CHILD.poll() is None:
        try:
            CHILD.terminate()
        except Exception:
            pass
    if FINISHED or not TASK_ID:
        return
    status = "stopped" if os.path.exists(stop_file(TASK_ID)) else "failed"
    task = db.get_task(TASK_ID)
    if task and task.get("status") in config.ACTIVE_STATUSES:
        finalize(TASK_ID, status, 143, send_callback=True)
        log_path = _log_path(task)
        append_log(log_path, f"[wrapper] exit via trap (status={status})")


def _handle_signal(signum, frame):  # noqa: ARG001
    raise SystemExit(128 + int(signum))


def main(argv: list | None = None) -> int:
    global FINISHED, CHILD, TASK_ID, TURN
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", required=True)
    parser.add_argument("--turn", type=int, required=True)
    args = parser.parse_args(argv)

    config.ensure_runtime_dirs()
    db.init_db()
    task = db.get_task(args.task)
    if not task:
        print(f"task not found: {args.task}", file=sys.stderr)
        return 5

    TASK_ID = args.task
    TURN = args.turn
    log_path = _log_path(task)
    cwd = task.get("worktree_path") or task.get("repo_path") or os.path.expanduser("~")
    if not os.path.isdir(cwd):
        cwd = os.path.expanduser("~")

    db.update_task(
        TASK_ID,
        {
            "status": "running",
            "exit_code": None,
            "turn_no": TURN,
            "runner_pid": os.getpid(),
        },
    )
    db.add_event(TASK_ID, TURN, "dispatch" if TURN == 1 else "resume", task.get("cli"))
    start_line = (
        f"[wrapper] task={TASK_ID} turn={TURN} cli={task['cli']} "
        f"model={task.get('model') or 'default'} permission={task.get('permission')} "
        f"approval_policy={task.get('approval_policy')} cwd={cwd} start"
    )
    append_log(log_path, start_line)
    log(start_line)

    atexit.register(on_exit)
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGHUP, _handle_signal)

    env = os.environ.copy()
    root = config.package_root()
    env["PYTHONPATH"] = root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["AGENT_DISPATCH_HOME"] = config.dispatch_home()

    cmd = build_runner_cmd(task, TURN)
    rc_path = os.path.join(config.state_dir(), f"{TASK_ID}.turn{TURN}.rc")
    try:
        os.remove(rc_path)
    except FileNotFoundError:
        pass

    with open(log_path, "a", encoding="utf-8") as log_fh:
        CHILD = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=env,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            text=True,
        )
        rc = CHILD.wait()
    CHILD = None
    time.sleep(0.2)

    raw_path = os.path.join(config.state_dir(), f"{TASK_ID}.turn{TURN}.events.jsonl")
    status = "done"
    if os.path.exists(stop_file(TASK_ID)):
        status = "stopped"
    elif rc != 0:
        status = "failed"
    elif task["cli"] == "claude" and os.path.isfile(raw_path):
        try:
            with open(raw_path, "r", encoding="utf-8", errors="replace") as fh:
                if '"is_error":true' in fh.read() or '"is_error": true' in fh.read():
                    status = "failed"
                    rc = 1
        except OSError:
            pass

    FINISHED = True
    finalize(TASK_ID, status, rc, send_callback=True)
    fresh = db.get_task(TASK_ID) or task
    end_line = (
        f"[wrapper] end status={status} exit_code={rc} "
        f"session_id={fresh.get('session_id') or 'none'}"
    )
    append_log(log_path, end_line)
    log(end_line)
    takeover = fresh.get("takeover_cmd") or ""
    if fresh.get("session_id") and "{session_id}" in takeover:
        takeover = takeover.replace("{session_id}", fresh["session_id"])
    print()
    print(f"==== {TASK_ID} turn {TURN} finished: status={status} exit={rc} session_id={fresh.get('session_id') or 'none'} ====")
    if takeover:
        print(f"take over: {takeover}")
    print(f"log: {log_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
