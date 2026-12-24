"""Bidirectional JSON-RPC runner for `codex app-server --stdio`."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any, Dict

from agent_bridge import config
from agent_bridge.runners.common import (
    JsonlProcess,
    db_exec,
    db_get_task,
    install_stop_signals,
    make_logger,
    mark_running_after_reply,
    mark_waiting,
    parse_json_line,
    ts,
    wait_for_reply,
)

log = make_logger("codex-rpc")


def summarize_request(method: str, params: Dict[str, Any]) -> str:
    if method in ("item/commandExecution/requestApproval", "execCommandApproval"):
        cmd = params.get("command") or params.get("parsedCmd") or ""
        if isinstance(cmd, list):
            cmd = " ".join(str(x) for x in cmd)
        cwd = params.get("cwd") or ""
        reason = params.get("reason") or ""
        return f"Command approval: {cmd} (cwd={cwd})" + (f" reason={reason}" if reason else "")
    if method in ("item/fileChange/requestApproval", "applyPatchApproval"):
        root = params.get("grantRoot") or ""
        reason = params.get("reason") or ""
        return f"File change approval: grantRoot={root}" + (f" reason={reason}" if reason else "")
    if method == "item/permissions/requestApproval":
        return f"Permissions approval: {json.dumps(params.get('permissions') or {}, ensure_ascii=False)[:300]}"
    if method == "item/tool/requestUserInput":
        questions = [q.get("question", "") for q in (params.get("questions") or [])]
        return "User input requested: " + "; ".join(questions)[:400]
    if method == "mcpServer/elicitation/request":
        return f"MCP elicitation ({params.get('serverName', '')}): {str(params.get('message', ''))[:300]}"
    return f"{method}: {json.dumps(params, ensure_ascii=False)[:300]}"


def _stderr_ok(text: str) -> bool:
    return "MCP server unavailable" not in text and "rmcp::transport::worker" not in text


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
    parser.add_argument("--approval-policy", default="on-request")
    parser.add_argument("--raw", required=True)
    parser.add_argument("--last", required=True)
    parser.add_argument("--session-id", default="")
    args = parser.parse_args(argv)

    with open(args.prompt_file, "r", encoding="utf-8") as fh:
        prompt = fh.read().strip()
    sandbox = "danger-full-access" if args.permission == "bypass" else "workspace-write"
    approval_policy = "never" if args.permission == "bypass" else args.approval_policy

    cmd = ["codex", "app-server", "--stdio"]
    if config.disable_native_hooks():
        cmd += ["--disable", "hooks"]
    log(
        f"launching: {' '.join(cmd)} (model={args.model or 'default'} "
        f"sandbox={sandbox} approvalPolicy={approval_policy})"
    )

    child = JsonlProcess(cmd, args.cwd, log, stderr_filter=_stderr_ok)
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

    def call_sync(method: str, params: Dict[str, Any], timeout: float = 60) -> Dict[str, Any]:
        rid = next_id()
        child.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        deadline = time.time() + timeout
        while time.time() < deadline and not stop_flag["stop"]:
            msg = read_msg(0.5)
            if msg is EOFError:
                raise RuntimeError(f"codex app-server exited while waiting for {method}")
            if not msg:
                continue
            if msg.get("id") == rid and "method" not in msg:
                if "error" in msg:
                    raise RuntimeError(f"{method} error: {msg['error']}")
                return msg.get("result") or {}
        raise TimeoutError(f"timed out waiting for {method}")

    exit_code = 1
    thread_id = ""
    try:
        call_sync(
            "initialize",
            {
                "clientInfo": {"name": "vscode", "version": "1.0.0"},
                "capabilities": {"experimentalApi": True},
            },
            timeout=30,
        )
        child.send({"jsonrpc": "2.0", "method": "initialized", "params": {}})

        if args.turn == 1 or not args.session_id:
            t_params: Dict[str, Any] = {
                "cwd": args.cwd,
                "sandbox": sandbox,
                "approvalPolicy": approval_policy,
            }
            if args.model:
                t_params["model"] = args.model
            res = call_sync("thread/start", t_params, timeout=30)
            thread_id = (res.get("thread") or {}).get("id") or res.get("threadId") or ""
            if not thread_id:
                raise RuntimeError(f"thread/start returned no thread id: {res}")
            db_exec(
                args.db,
                "UPDATE tasks SET session_id=?, updated_at=datetime('now','localtime') WHERE task_id=?",
                (thread_id, args.task),
            )
            log(f"thread.started thread_id={thread_id}")
        else:
            thread_id = args.session_id
            r_params: Dict[str, Any] = {
                "threadId": thread_id,
                "cwd": args.cwd,
                "sandbox": sandbox,
                "approvalPolicy": approval_policy,
            }
            if args.model:
                r_params["model"] = args.model
            call_sync("thread/resume", r_params, timeout=30)
            log(f"thread.resumed thread_id={thread_id}")

        turn_params: Dict[str, Any] = {
            "threadId": thread_id,
            "input": [{"type": "text", "text": prompt}],
            "cwd": args.cwd,
            "approvalPolicy": approval_policy,
        }
        if args.model:
            turn_params["model"] = args.model
        t_res = call_sync("turn/start", turn_params, timeout=30)
        turn_id = (t_res.get("turn") or {}).get("id") or ""
        log(f"turn.started turn_id={turn_id}")

        pending_path = os.path.join(args.home, "state", f"{args.task}.pending.json")
        reply_path = os.path.join(args.home, "state", f"{args.task}.reply.json")
        last_agent_text = ""
        delta_buf: list = []
        exit_code = 0

        while not stop_flag["stop"]:
            msg = read_msg(0.5)
            if msg is EOFError:
                log("codex app-server closed stdout unexpectedly")
                exit_code = 1
                break
            if not msg:
                if child.poll() is not None:
                    log(f"codex app-server exited rc={child.poll()}")
                    exit_code = child.poll() or 1
                    break
                continue

            if "id" in msg and "method" in msg:
                req_id = msg["id"]
                method = msg["method"]
                params = msg.get("params") or {}
                summary = summarize_request(method, params)
                log(f"SERVER_REQUEST id={req_id} method={method} | {summary}")
                pending_obj = {
                    "task_id": args.task,
                    "cli": "codex",
                    "request_id": req_id,
                    "method": method,
                    "params": params,
                    "summary": summary,
                    "reply_hint": f"agent-bridge reply {args.task} --approve | --deny | --answer",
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

            method = msg.get("method", "")
            params = msg.get("params") or {}
            if method == "item/agentMessage/delta":
                delta = params.get("delta") or ""
                if delta:
                    delta_buf.append(delta)
            elif method == "item/completed":
                item = params.get("item") or {}
                itype = item.get("type") or ""
                if itype in ("agentMessage", "agent_message"):
                    text = item.get("text") or "".join(delta_buf)
                    delta_buf.clear()
                    if text:
                        last_agent_text = text
                        log(f"agent_message: {text[:2000]}")
                elif itype in ("commandExecution", "command_execution"):
                    log(
                        f"commandExecution status={item.get('status')} "
                        f"exit={item.get('exitCode')} cmd={str(item.get('command', ''))[:200]}"
                    )
                elif itype in ("fileChange", "file_change"):
                    log(f"fileChange status={item.get('status')}")
            elif method == "turn/completed":
                tinfo = params.get("turn") or {}
                tstatus = tinfo.get("status") or "completed"
                if not last_agent_text and delta_buf:
                    last_agent_text = "".join(delta_buf)
                with open(args.last, "w", encoding="utf-8") as lf:
                    lf.write(last_agent_text)
                log(f"turn.completed status={tstatus}")
                exit_code = 0 if tstatus == "completed" else 1
                break
            elif method == "error":
                log(f"error notification: {json.dumps(params, ensure_ascii=False)[:500]}")

        if stop_flag["stop"]:
            exit_code = 143
        return exit_code
    except Exception as exc:
        log(f"fatal: {exc}")
        return 1
    finally:
        # Best-effort unsubscribe so Codex can drop the thread-store writer
        # lock before we close stdin. Failures must never turn a completed
        # turn into a runner failure or block shutdown. Keep raw_f open until
        # after this call: call_sync -> read_msg writes to raw_f.
        if thread_id and child.poll() is None and not stop_flag["stop"]:
            try:
                call_sync(
                    "thread/unsubscribe",
                    {"threadId": thread_id},
                    timeout=2.0,
                )
            except Exception:
                pass
        try:
            raw_f.close()
        except Exception:
            pass
        child.close()
        _ = pending_path if "pending_path" in locals() else None
        _ = db_get_task(args.db, args.task)


if __name__ == "__main__":
    sys.exit(main())
