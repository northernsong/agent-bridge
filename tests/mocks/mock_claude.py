#!/usr/bin/env python3
"""Mock Claude Code stream-json CLI for tests."""

from __future__ import annotations

import json
import os
import sys
import time
import uuid


def emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> int:
    args = sys.argv[1:]
    mode = os.environ.get("MOCK_CLAUDE_MODE", "ok")
    session_id = os.environ.get("MOCK_CLAUDE_SESSION", "")
    if "--resume" in args:
        idx = args.index("--resume")
        if idx + 1 < len(args):
            session_id = args[idx + 1]
    if "--session-id" in args:
        idx = args.index("--session-id")
        if idx + 1 < len(args):
            session_id = args[idx + 1]
    if not session_id:
        session_id = str(uuid.uuid4())
    prompt = sys.stdin.read()
    if mode == "hang":
        emit({"type": "system", "subtype": "init", "session_id": session_id, "model": "mock-claude"})
        while True:
            time.sleep(0.2)
    emit({"type": "system", "subtype": "init", "session_id": session_id, "model": "mock-claude"})
    text = "mock claude resume" if "--resume" in args else "mock claude done"
    if prompt.strip():
        text = text + ": " + prompt.strip()[:80]
    emit(
        {
            "type": "assistant",
            "session_id": session_id,
            "message": {"content": [{"type": "text", "text": text}]},
        }
    )
    emit(
        {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "session_id": session_id,
            "result": text,
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
