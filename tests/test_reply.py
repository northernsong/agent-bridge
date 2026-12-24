"""Reply mapping for Codex and Grok pending requests."""

from __future__ import annotations

import unittest

from agent_bridge.errors import BridgeError
from agent_bridge.reply import build_reply_result


class ReplyMappingTests(unittest.TestCase):
    def test_codex_command_approval(self):
        pending = {"method": "item/commandExecution/requestApproval", "cli": "codex", "params": {}}
        self.assertEqual(build_reply_result(pending, "approve"), {"decision": "accept"})
        self.assertEqual(build_reply_result(pending, "deny"), {"decision": "decline"})
        self.assertEqual(build_reply_result(pending, "approve_session"), {"decision": "acceptForSession"})

    def test_codex_question(self):
        pending = {
            "method": "item/tool/requestUserInput",
            "cli": "codex",
            "params": {"questions": [{"id": "q1", "question": "Name?"}]},
        }
        result = build_reply_result(pending, "answer", answer="Ada")
        self.assertEqual(result["answers"]["q1"]["answers"], ["Ada"])

    def test_grok_permission(self):
        pending = {
            "method": "session/request_permission",
            "cli": "grok",
            "params": {
                "options": [
                    {"optionId": "allow-once", "kind": "allow_once"},
                    {"optionId": "reject-once", "kind": "reject_once"},
                ]
            },
        }
        approved = build_reply_result(pending, "approve")
        denied = build_reply_result(pending, "deny")
        self.assertEqual(approved["outcome"]["optionId"], "allow-once")
        self.assertEqual(denied["outcome"]["optionId"], "reject-once")

    def test_answer_required_for_question(self):
        pending = {"method": "item/tool/requestUserInput", "cli": "codex", "params": {}}
        with self.assertRaises(BridgeError):
            build_reply_result(pending, "approve")


if __name__ == "__main__":
    unittest.main()
