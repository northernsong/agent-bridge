"""Map approve/deny/answer actions onto CLI-specific JSON-RPC results."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from agent_bridge.errors import BridgeError


def build_reply_result(
    pending: Dict[str, Any],
    action: str,
    answer: str = "",
    raw_json: str = "",
) -> Dict[str, Any]:
    method = pending.get("method") or ""
    params = pending.get("params") or {}
    cli = pending.get("cli") or ""

    if action == "raw":
        try:
            result = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise BridgeError("bad_json", str(exc), exit_code=2, http_status=400)
        if not isinstance(result, dict):
            raise BridgeError("bad_json", "raw result must be a JSON object", exit_code=2)
        return result

    if method in ("item/commandExecution/requestApproval", "item/fileChange/requestApproval"):
        decision = {"approve": "accept", "approve_session": "acceptForSession", "deny": "decline"}.get(action)
        if not decision:
            raise BridgeError(
                "bad_action",
                f"use approve/approve_session/deny for {method}",
                exit_code=2,
            )
        return {"decision": decision}

    if method == "item/permissions/requestApproval":
        if action in ("approve", "approve_session"):
            return {
                "permissions": params.get("permissions") or {},
                "scope": "session" if action == "approve_session" else "turn",
            }
        if action == "deny":
            return {"permissions": {}, "scope": "turn"}
        raise BridgeError("bad_action", f"use approve/approve_session/deny for {method}", exit_code=2)

    if method == "item/tool/requestUserInput":
        if action != "answer":
            raise BridgeError("bad_action", f"use answer TEXT for {method}", exit_code=2)
        questions = params.get("questions") or []
        if questions:
            answers = {
                q.get("id", f"q{i}"): {"answers": [answer]}
                for i, q in enumerate(questions)
            }
        else:
            answers = {"default": {"answers": [answer]}}
        return {"answers": answers}

    if method == "mcpServer/elicitation/request":
        if action == "deny":
            return {"action": "decline"}
        return {"action": "accept", "content": {"answer": answer} if answer else {}}

    if method in ("applyPatchApproval", "execCommandApproval"):
        decision = {
            "approve": "approved",
            "approve_session": "approved_for_session",
            "deny": "abort",
        }.get(action)
        if not decision:
            raise BridgeError("bad_action", f"use approve/deny for {method}", exit_code=2)
        return {"decision": decision}

    if method == "session/request_permission" or cli == "grok":
        options = params.get("options") or []
        want_kinds = {
            "approve": ("allow_once", "allow_always"),
            "approve_session": ("allow_always", "allow_once"),
            "deny": ("reject_once", "reject_always"),
        }.get(action, ())
        chosen: Optional[str] = None
        for kind in want_kinds:
            for opt in options:
                if opt.get("kind") == kind:
                    chosen = opt.get("optionId")
                    break
            if chosen:
                break
        if chosen:
            return {"outcome": {"outcome": "selected", "optionId": chosen}}
        if action == "deny":
            return {"outcome": {"outcome": "cancelled"}}
        raise BridgeError("bad_action", f"no matching option in {method}", exit_code=2)

    raise BridgeError(
        "unsupported_method",
        f"use --json for unknown method {method}",
        exit_code=2,
    )


def write_reply_file(reply_path: str, pending: Dict[str, Any], result: Dict[str, Any]) -> None:
    import os

    payload = {
        "request_id": pending.get("request_id"),
        "method": pending.get("method"),
        "result": result,
    }
    tmp = reply_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)
    os.replace(tmp, reply_path)
