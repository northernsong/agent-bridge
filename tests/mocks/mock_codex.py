#!/usr/bin/env python3
"""Mock `codex app-server --stdio` for tests."""

from __future__ import annotations

import json
import os
import sys
import time
import uuid


def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _log_event(text: str) -> None:
    path = os.environ.get("MOCK_CODEX_LOG")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(text + "\n")


def _writer_dir() -> str:
    home = os.environ.get("AGENT_DISPATCH_HOME") or os.getcwd()
    path = os.path.join(home, "mock-codex-writers")
    os.makedirs(path, exist_ok=True)
    return path


def _lock_path(thread_id: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in thread_id)
    return os.path.join(_writer_dir(), f"{safe}.lock")


def _acquire_writer(thread_id: str) -> bool:
    path = _lock_path(thread_id)
    if os.path.exists(path):
        return False
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(str(os.getpid()))
    return True


def _release_writer(thread_id: str) -> None:
    if not thread_id:
        return
    try:
        os.remove(_lock_path(thread_id))
    except FileNotFoundError:
        pass


def _conflict(rid, thread_id: str) -> None:
    send(
        {
            "jsonrpc": "2.0",
            "id": rid,
            "error": {
                "code": -32000,
                "message": f"thread-store conflict: thread {thread_id} already has an active writer",
            },
        }
    )


def main() -> int:
    mode = os.environ.get("MOCK_CODEX_MODE", "ok")
    thread_id = os.environ.get("MOCK_CODEX_THREAD", "")
    pending_id = None
    held_thread = ""
    pidfile = os.environ.get("MOCK_CODEX_PIDFILE")
    if pidfile:
        with open(pidfile, "w", encoding="utf-8") as fh:
            fh.write(str(os.getpid()))
    try:
        for raw in sys.stdin:
            line = raw.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            method = msg.get("method")
            rid = msg.get("id")
            params = msg.get("params") or {}
            if method:
                _log_event(method)
            if method == "initialize":
                send({"jsonrpc": "2.0", "id": rid, "result": {"serverInfo": {"name": "mock-codex"}}})
            elif method == "initialized":
                continue
            elif method == "thread/start":
                thread_id = thread_id or ("thread-" + uuid.uuid4().hex[:12])
                if not _acquire_writer(thread_id):
                    _conflict(rid, thread_id)
                    continue
                held_thread = thread_id
                send({"jsonrpc": "2.0", "id": rid, "result": {"thread": {"id": thread_id, "source": "vscode"}}})
            elif method == "thread/resume":
                thread_id = params.get("threadId") or thread_id
                if not _acquire_writer(thread_id):
                    _conflict(rid, thread_id)
                    continue
                held_thread = thread_id
                send({"jsonrpc": "2.0", "id": rid, "result": {"thread": {"id": thread_id}}})
            elif method == "thread/unsubscribe":
                if mode == "unsubscribe_error":
                    send(
                        {
                            "jsonrpc": "2.0",
                            "id": rid,
                            "error": {"code": -32601, "message": "Method not found"},
                        }
                    )
                    continue
                _release_writer(params.get("threadId") or thread_id)
                if held_thread == (params.get("threadId") or thread_id):
                    held_thread = ""
                send({"jsonrpc": "2.0", "id": rid, "result": {}})
            elif method == "turn/start":
                send({"jsonrpc": "2.0", "id": rid, "result": {"turn": {"id": "turn-1"}}})
                if mode == "hang":
                    while True:
                        time.sleep(0.2)
                if mode == "approval":
                    pending_id = 9001
                    send(
                        {
                            "jsonrpc": "2.0",
                            "id": pending_id,
                            "method": "item/commandExecution/requestApproval",
                            "params": {"command": "echo hello", "cwd": params.get("cwd") or "", "reason": "test"},
                        }
                    )
                    continue
                if mode == "question":
                    pending_id = 9002
                    send(
                        {
                            "jsonrpc": "2.0",
                            "id": pending_id,
                            "method": "item/tool/requestUserInput",
                            "params": {"questions": [{"id": "q1", "question": "Continue?"}]},
                        }
                    )
                    continue
                send({"jsonrpc": "2.0", "method": "item/agentMessage/delta", "params": {"delta": "mock codex done"}})
                send(
                    {
                        "jsonrpc": "2.0",
                        "method": "item/completed",
                        "params": {"item": {"type": "agentMessage", "text": "mock codex done"}},
                    }
                )
                send({"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"status": "completed"}}})
            elif pending_id is not None and rid == pending_id and "method" not in msg:
                send({"jsonrpc": "2.0", "method": "item/agentMessage/delta", "params": {"delta": "approved"}})
                send(
                    {
                        "jsonrpc": "2.0",
                        "method": "item/completed",
                        "params": {"item": {"type": "agentMessage", "text": "approved"}},
                    }
                )
                send({"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"status": "completed"}}})
                pending_id = None
            elif rid is not None and method:
                send({"jsonrpc": "2.0", "id": rid, "result": {}})
        _log_event("shutdown:eof")
        return 0
    finally:
        # Normal stdin-EOF return releases the writer lock. Default SIGTERM
        # kills this process without running finally, matching Codex
        # thread-store writer conflicts when resume happens too early.
        _release_writer(held_thread or thread_id)


if __name__ == "__main__":
    raise SystemExit(main())
