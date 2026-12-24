#!/usr/bin/env python3
"""Mock `grok agent --no-leader stdio` for tests."""

from __future__ import annotations

import json
import os
import sys
import time
import uuid


def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> int:
    mode = os.environ.get("MOCK_GROK_MODE", "ok")
    session_id = os.environ.get("MOCK_GROK_SESSION", "")
    prompt_id = None
    pending_id = None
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
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": 1}})
        elif method == "session/new":
            session_id = session_id or ("grok-" + uuid.uuid4().hex[:12])
            send({"jsonrpc": "2.0", "id": rid, "result": {"sessionId": session_id}})
        elif method in ("session/load", "session/resume"):
            session_id = params.get("sessionId") or session_id
            send({"jsonrpc": "2.0", "id": rid, "result": {"sessionId": session_id}})
        elif method == "session/prompt":
            prompt_id = rid
            if mode == "hang":
                while True:
                    time.sleep(0.2)
            if mode == "permission":
                pending_id = 8001
                send(
                    {
                        "jsonrpc": "2.0",
                        "id": pending_id,
                        "method": "session/request_permission",
                        "params": {
                            "sessionId": session_id,
                            "toolCall": {"title": "shell", "kind": "execute", "rawInput": {"command": "ls"}},
                            "options": [
                                {"optionId": "allow-once", "kind": "allow_once"},
                                {"optionId": "allow-always", "kind": "allow_always"},
                                {"optionId": "reject-once", "kind": "reject_once"},
                            ],
                        },
                    }
                )
                continue
            send(
                {
                    "jsonrpc": "2.0",
                    "method": "session/update",
                    "params": {
                        "sessionId": session_id,
                        "update": {
                            "sessionUpdate": "agent_message_chunk",
                            "content": {"type": "text", "text": "mock grok done"},
                        },
                    },
                }
            )
            send({"jsonrpc": "2.0", "id": prompt_id, "result": {"stopReason": "end_turn"}})
        elif pending_id is not None and rid == pending_id and "method" not in msg:
            send(
                {
                    "jsonrpc": "2.0",
                    "method": "session/update",
                    "params": {
                        "sessionId": session_id,
                        "update": {
                            "sessionUpdate": "agent_message_chunk",
                            "content": {"type": "text", "text": "permission granted"},
                        },
                    },
                }
            )
            send({"jsonrpc": "2.0", "id": prompt_id, "result": {"stopReason": "end_turn"}})
            pending_id = None
        elif rid is not None and method:
            send({"jsonrpc": "2.0", "id": rid, "result": {}})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
