"""Shared helpers for tmux-hosted bidirectional runners.

Stdout is drained by a dedicated reader thread into a queue.Queue so a pipe
write that contains multiple JSONL lines cannot stall on select()+readline()
buffering.
"""

from __future__ import annotations

import datetime
import json
import os
import queue
import signal
import sqlite3
import subprocess
import threading
import time
from typing import Any, Callable, Dict, Optional, TextIO

from agent_bridge import db, notify


def ts() -> str:
    return datetime.datetime.now().strftime("%F %T")


def make_logger(prefix: str) -> Callable[[str], None]:
    def log(msg: str) -> None:
        print(f"[{ts()}] [{prefix}] {msg}", flush=True)

    return log


def db_exec(db_path: str, sql: str, params: tuple = ()) -> None:
    con = sqlite3.connect(db_path, timeout=5, isolation_level=None)
    con.execute("PRAGMA busy_timeout=5000")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute(sql, params)
    con.close()


def db_get_task(db_path: str, task_id: str) -> Dict[str, Any]:
    task = db.get_task(task_id, path=db_path)
    return task or {}


def atomic_write_json(path: str, payload: Dict[str, Any]) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def clear_pending(home: str, task_id: str, db_path: str) -> None:
    pending_path = os.path.join(home, "state", f"{task_id}.pending.json")
    reply_path = os.path.join(home, "state", f"{task_id}.reply.json")
    for fp in (pending_path, reply_path):
        try:
            os.remove(fp)
        except FileNotFoundError:
            pass
    db_exec(
        db_path,
        "UPDATE tasks SET pending_request_id=NULL, pending_method=NULL, "
        "pending_path=NULL, reply_path=NULL, pending_since=NULL, "
        "updated_at=datetime('now','localtime') WHERE task_id=?",
        (task_id,),
    )


class JsonlProcess:
    """Child CLI process with reader-thread stdout queue."""

    def __init__(
        self,
        cmd: list,
        cwd: str,
        log: Callable[[str], None],
        stderr_filter: Optional[Callable[[str], bool]] = None,
    ) -> None:
        self.cmd = cmd
        self.log = log
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            cwd=cwd,
        )
        self.line_q: queue.Queue = queue.Queue()
        self._stderr_filter = stderr_filter
        threading.Thread(target=self._drain_stdout, daemon=True).start()
        threading.Thread(target=self._drain_stderr, daemon=True).start()

    def _drain_stdout(self) -> None:
        try:
            assert self.proc.stdout is not None
            for line in self.proc.stdout:
                self.line_q.put(line)
        finally:
            self.line_q.put(None)

    def _drain_stderr(self) -> None:
        assert self.proc.stderr is not None
        for line in self.proc.stderr:
            text = line.rstrip()
            if not text:
                continue
            if self._stderr_filter and not self._stderr_filter(text):
                continue
            self.log(f"stderr: {text[:400]}")

    def send(self, obj: Dict[str, Any]) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def read_line(self, timeout: float = 0.5) -> Any:
        try:
            line = self.line_q.get(timeout=timeout)
        except queue.Empty:
            return None
        if line is None:
            return EOFError
        return line

    def poll(self) -> Optional[int]:
        return self.proc.poll()

    def terminate(self) -> None:
        try:
            self.proc.terminate()
        except Exception:
            pass

    def close(self) -> None:
        """Shut down the child, preferring a clean stdin-EOF exit.

        Stdio JSON-RPC servers such as `codex app-server --stdio` observe EOF
        on stdin, flush state, and release thread-store writer locks. Only if
        the process is still running after a short grace period do we fall
        back to SIGTERM and then SIGKILL. Safe to call more than once and
        when the process has already exited.
        """
        stdin = self.proc.stdin
        if stdin is not None:
            try:
                stdin.close()
            except (BrokenPipeError, OSError, ValueError):
                pass
        exited = self.proc.poll() is not None
        if not exited:
            try:
                self.proc.wait(timeout=2)
                exited = True
            except subprocess.TimeoutExpired:
                pass
            except Exception:
                pass
        if not exited:
            try:
                self.proc.terminate()
            except Exception:
                pass
            try:
                self.proc.wait(timeout=3)
                exited = True
            except subprocess.TimeoutExpired:
                pass
            except Exception:
                pass
        if not exited:
            try:
                self.proc.kill()
            except Exception:
                pass
            try:
                self.proc.wait(timeout=2)
            except Exception:
                pass
        elif self.proc.poll() is not None:
            try:
                self.proc.wait(timeout=0)
            except Exception:
                pass
        for stream in (self.proc.stdout, self.proc.stderr):
            if stream is None:
                continue
            try:
                stream.close()
            except Exception:
                pass


def install_stop_signals(proc: JsonlProcess, flag: Dict[str, bool]) -> None:
    def handle(signum, frame):  # noqa: ARG001
        flag["stop"] = True
        proc.terminate()

    signal.signal(signal.SIGINT, handle)
    signal.signal(signal.SIGTERM, handle)
    signal.signal(signal.SIGHUP, handle)


def parse_json_line(raw_f: TextIO, line: str) -> Optional[Dict[str, Any]]:
    raw_f.write(line if line.endswith("\n") else line + "\n")
    raw_f.flush()
    try:
        msg = json.loads(line)
    except Exception:
        return None
    return msg if isinstance(msg, dict) else None


def wait_for_reply(
    reply_path: str,
    stop_flag: Dict[str, bool],
    proc: JsonlProcess,
    log: Callable[[str], None],
) -> Optional[Dict[str, Any]]:
    while not stop_flag["stop"] and proc.poll() is None:
        if os.path.exists(reply_path):
            try:
                with open(reply_path, "r", encoding="utf-8") as fh:
                    return json.load(fh)
            except Exception as exc:
                log(f"error reading reply.json: {exc}")
        time.sleep(0.2)
    return None


def mark_waiting(
    db_path: str,
    home: str,
    task_id: str,
    pending_obj: Dict[str, Any],
) -> None:
    pending_path = os.path.join(home, "state", f"{task_id}.pending.json")
    reply_path = os.path.join(home, "state", f"{task_id}.reply.json")
    os.makedirs(os.path.join(home, "state"), exist_ok=True)
    atomic_write_json(pending_path, pending_obj)
    db_exec(
        db_path,
        "UPDATE tasks SET status='waiting_input', pending_request_id=?, pending_method=?, "
        "pending_path=?, reply_path=?, pending_since=datetime('now','localtime'), "
        "updated_at=datetime('now','localtime') WHERE task_id=?",
        (
            str(pending_obj.get("request_id")),
            pending_obj.get("method"),
            pending_path,
            reply_path,
            task_id,
        ),
    )
    task = db_get_task(db_path, task_id)
    if task:
        notify.send_waiting(task, pending_obj.get("method") or "", pending_obj.get("summary") or "")


def mark_running_after_reply(db_path: str, home: str, task_id: str) -> None:
    clear_pending(home, task_id, db_path)
    db_exec(
        db_path,
        "UPDATE tasks SET status='running', updated_at=datetime('now','localtime') WHERE task_id=?",
        (task_id,),
    )
    task = db_get_task(db_path, task_id)
    if task:
        db.add_event(task_id, int(task.get("turn_no") or 1), "reply", None, path=db_path)
