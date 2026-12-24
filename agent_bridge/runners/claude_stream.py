"""Claude Code stream-json runner."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from typing import Any, Dict, Optional

from agent_bridge import config, db
from agent_bridge.runners.common import db_exec, make_logger, ts

log = make_logger("claude-stream")


def _set_session(db_path: str, task_id: str, session_id: Optional[str]) -> None:
    if not session_id:
        return
    db_exec(
        db_path,
        "UPDATE tasks SET session_id=?, updated_at=datetime('now','localtime') "
        "WHERE task_id=? AND (session_id IS NULL OR session_id='' OR session_id<>?)",
        (session_id, task_id, session_id),
    )


def parse_event(ev: Dict[str, Any], db_path: str, task_id: str) -> Optional[str]:
    if ev.get("session_id"):
        _set_session(db_path, task_id, ev.get("session_id"))
    etype = ev.get("type", "")
    if etype == "system" and ev.get("subtype") == "init":
        return f"init session_id={ev.get('session_id')} model={ev.get('model')}"
    if etype == "assistant":
        parts = []
        for chunk in (ev.get("message") or {}).get("content") or []:
            if isinstance(chunk, dict):
                if chunk.get("type") == "text":
                    parts.append(chunk.get("text", ""))
                elif chunk.get("type") == "tool_use":
                    parts.append(f"[tool_use {chunk.get('name')}]")
        return "assistant: " + " ".join(parts)[:2000]
    if etype == "result":
        return (
            f"result subtype={ev.get('subtype')} is_error={ev.get('is_error')}: "
            f"{str(ev.get('result', ''))[:2000]}"
        )
    if etype == "rate_limit_event":
        return None
    return etype or json.dumps(ev, ensure_ascii=False)[:300]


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

    cmd = ["claude", "-p", "--output-format", "stream-json", "--verbose"]
    if args.permission == "bypass":
        cmd.append("--dangerously-skip-permissions")
    else:
        cmd += ["--permission-mode", "acceptEdits"]
    if args.model:
        cmd += ["--model", args.model]
    if args.turn == 1:
        if args.session_id:
            cmd += ["--session-id", args.session_id]
    else:
        cmd += ["--resume", args.session_id]
    if config.disable_native_hooks():
        cmd += ["--settings", '{"disableAllHooks":true}']
    log("cmd: " + " ".join(cmd))

    last_text = ""
    is_error = False
    raw_f = open(args.raw, "a", encoding="utf-8")
    try:
        with open(args.prompt_file, "r", encoding="utf-8") as prompt_fh:
            proc = subprocess.Popen(
                cmd,
                stdin=prompt_fh,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                cwd=args.cwd,
            )
        assert proc.stdout is not None
        assert proc.stderr is not None

        def drain_stderr() -> None:
            for line in proc.stderr:
                text = line.rstrip()
                if text:
                    log(f"stderr: {text[:400]}")

        import threading

        threading.Thread(target=drain_stderr, daemon=True).start()

        for line in proc.stdout:
            raw_f.write(line)
            raw_f.flush()
            stripped = line.strip()
            if not stripped:
                continue
            try:
                ev = json.loads(stripped)
            except Exception:
                print(f"[{ts()}] {stripped}", flush=True)
                continue
            if not isinstance(ev, dict):
                print(f"[{ts()}] {stripped}", flush=True)
                continue
            rendered = parse_event(ev, args.db, args.task)
            if rendered:
                print(f"[{ts()}] {rendered}", flush=True)
            if ev.get("type") == "assistant":
                parts = []
                for chunk in (ev.get("message") or {}).get("content") or []:
                    if isinstance(chunk, dict) and chunk.get("type") == "text":
                        parts.append(chunk.get("text", ""))
                if parts:
                    last_text = " ".join(parts)
            if ev.get("type") == "result":
                if ev.get("result"):
                    last_text = str(ev.get("result"))
                if ev.get("is_error"):
                    is_error = True
        rc = proc.wait()
        with open(args.last, "w", encoding="utf-8") as lf:
            lf.write(last_text)
        if is_error:
            return 1
        return rc
    except Exception as exc:
        log(f"fatal: {exc}")
        return 1
    finally:
        raw_f.close()
        _ = db.get_task(args.task, path=args.db)


if __name__ == "__main__":
    sys.exit(main())
