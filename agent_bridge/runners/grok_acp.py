"""Bidirectional ACP JSON-RPC runner for `grok agent --no-leader stdio`."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any, Dict

from agent_bridge.runners.common import (
    JsonlProcess,
    db_exec,
    install_stop_signals,
    make_logger,
    mark_running_after_reply,
    mark_waiting,
    parse_json_line,
    ts,
    wait_for_reply,
)

log = make_logger("grok-acp")


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--home", required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--turn", type=int, required=True)
    parser.add_argument("--prompt-file", required=True)
    parser.add_argument("--cwd", required=True)
    parser.add_argument("--model", default="")
    parser.add_argument("--permission", default="default")
    parser.add_argument("--raw", required=True)
    parser.add_argument("--last", required=True)
    parser.add_argument("--session-id", default="")
    args = parser.parse_args(argv)

    with open(args.prompt_file, "r", encoding="utf-8") as fh:
        prompt = fh.read().strip()
    cmd = ["grok", "agent", "--no-leader"]
    if args.model:
        cmd += ["-m", args.model]
    if args.permission == "bypass":
        cmd += ["--always-approve"]
    cmd += ["stdio"]
    log(f"launching: {' '.join(cmd)}")

    child = JsonlProcess(cmd, args.cwd, log)
    stop_flag = {"stop": False}
    install_stop_signals(child, stop_flag)

    raw_f = open(args.raw, "a", encoding="utf-8")
    req_seq = 0

    def next_id() -> int:
        nonlocal req_seq
        req_seq += 1
        return req_seq

    def read_msg(timeout: float = 0.5):
        line = child.read_line(timeout)
        if line is None:
            return None
        if line is EOFError:
            return EOFError
        return parse_json_line(raw_f, line)

    def call_sync(method: str, params: Dict[str, Any], timeout: float = 45) -> Dict[str, Any]:
        rid = next_id()
        child.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        deadline = time.time() + timeout
        while time.time() < deadline and not stop_flag["stop"]:
            msg = read_msg(0.5)
            if msg is EOFError:
                raise RuntimeError(f"grok agent exited while waiting for {method}")
            if not msg:
                continue
            if msg.get("id") == rid and "method" not in msg:
                if "error" in msg:
                    raise RuntimeError(f"{method} error: {msg['error']}")
                return msg.get("result") or {}
        raise TimeoutError(f"timed out waiting for {method}")

    exit_code = 1
    try:
        call_sync(
            "initialize",
            {
                "protocolVersion": 1,
                "clientCapabilities": {},
                "clientInfo": {"name": "agent-bridge", "version": "0.1.0"},
            },
            timeout=30,
        )

        if args.turn == 1 or not args.session_id:
            res = call_sync("session/new", {"cwd": args.cwd, "mcpServers": []}, timeout=30)
            sid = res.get("sessionId") or ""
            if not sid:
                raise RuntimeError(f"session/new returned no sessionId: {res}")
            db_exec(
                args.db,
                "UPDATE tasks SET session_id=?, updated_at=datetime('now','localtime') WHERE task_id=?",
                (sid, args.task),
            )
            log(f"session.new session_id={sid}")
        else:
            sid = args.session_id
            try:
                call_sync(
                    "session/load",
                    {"sessionId": sid, "cwd": args.cwd, "mcpServers": []},
                    timeout=30,
                )
                log(f"session.load session_id={sid}")
            except Exception as exc:
                log(f"session/load failed ({exc}), trying session/resume")
                call_sync(
                    "session/resume",
                    {"sessionId": sid, "cwd": args.cwd, "mcpServers": []},
                    timeout=30,
                )
                log(f"session.resume session_id={sid}")

        prompt_id = next_id()
        child.send(
            {
                "jsonrpc": "2.0",
                "id": prompt_id,
                "method": "session/prompt",
                "params": {
                    "sessionId": sid,
                    "prompt": [{"type": "text", "text": prompt}],
                },
            }
        )
        log(f"session.prompt sent id={prompt_id}")

        reply_path = os.path.join(args.home, "state", f"{args.task}.reply.json")
        chunks: list = []
        exit_code = 0

        while not stop_flag["stop"]:
            msg = read_msg(0.5)
            if msg is EOFError:
                log("grok agent closed stdout unexpectedly")
                exit_code = 1
                break
            if not msg:
                if child.poll() is not None:
                    log(f"grok agent exited rc={child.poll()}")
                    exit_code = child.poll() or 1
                    break
                continue

            if msg.get("id") == prompt_id and "method" not in msg:
                full_text = "".join(chunks).strip()
                if full_text:
                    log(f"assistant: {full_text[:2000]}")
                with open(args.last, "w", encoding="utf-8") as lf:
                    lf.write(full_text)
                if "error" in msg:
                    log(f"prompt error: {msg['error']}")
                    exit_code = 1
                else:
                    res = msg.get("result") or {}
                    log(f"prompt completed stopReason={res.get('stopReason')}")
                    exit_code = 0
                break

            if "id" in msg and "method" in msg:
                req_id = msg["id"]
                method = msg["method"]
                params = msg.get("params") or {}
                tool_call = params.get("toolCall") or {}
                summary = (
                    f"Grok permission ({tool_call.get('title') or tool_call.get('kind') or method}): "
                    f"{json.dumps(tool_call.get('rawInput') or params, ensure_ascii=False)[:300]}"
                )
                log(f"SERVER_REQUEST id={req_id} method={method} | {summary}")
                pending_obj = {
                    "task_id": args.task,
                    "cli": "grok",
                    "request_id": req_id,
                    "method": method,
                    "params": params,
                    "summary": summary,
                    "reply_hint": f"agent-bridge reply {args.task} --approve | --deny",
                    "created_at": ts(),
                }
                mark_waiting(args.db, args.home, args.task, pending_obj)
                replied = wait_for_reply(reply_path, stop_flag, child, log)
                if not replied:
                    exit_code = 143 if stop_flag["stop"] else 1
                    break
                child.send({"jsonrpc": "2.0", "id": req_id, "result": replied["result"]})
                log(
                    f"replied to id={req_id} method={method}: "
                    f"{json.dumps(replied['result'], ensure_ascii=False)}"
                )
                mark_running_after_reply(args.db, args.home, args.task)
                continue

            if msg.get("method") == "session/update":
                upd = (msg.get("params") or {}).get("update") or {}
                session_update = upd.get("sessionUpdate") or ""
                if session_update == "agent_message_chunk":
                    content = upd.get("content") or {}
                    if content.get("type") == "text" and content.get("text"):
                        chunks.append(content["text"])
                elif session_update in ("tool_call", "tool_call_update"):
                    log(
                        f"{session_update}: {upd.get('title') or upd.get('toolCallId')} "
                        f"status={upd.get('status')}"
                    )

        if stop_flag["stop"]:
            exit_code = 143
        return exit_code
    except Exception as exc:
        log(f"fatal: {exc}")
        return 1
    finally:
        raw_f.close()
        child.close()


if __name__ == "__main__":
    sys.exit(main())
