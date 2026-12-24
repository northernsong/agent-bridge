"""Per-bot webhook routing, public_config isolation, and bot CLI commands."""

from __future__ import annotations

import io
import json
import os
import stat
import subprocess
import sys
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from typing import Any, Dict, List, Optional
from unittest import mock

from agent_bridge import config, notify
from agent_bridge.cli import main
from tests.helpers import IsolatedEnv


class _FakeResp:
    status = 200

    def __enter__(self) -> "_FakeResp":
        return self

    def __exit__(self, *args: Any) -> bool:
        return False


def run_cli(argv: List[str], stdin: Optional[str] = None) -> tuple:
    out = io.StringIO()
    err = io.StringIO()
    stdin_cm = mock.patch("sys.stdin", io.StringIO(stdin)) if stdin is not None else mock.patch.dict(os.environ, {})
    with redirect_stdout(out), redirect_stderr(err), stdin_cm:
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class BotWebhookResolveTests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        os.environ.pop("AGENT_DISPATCH_WEBHOOK_URL", None)
        os.environ.pop("AGENT_DISPATCH_WEBHOOK_AUTH", None)
        os.environ.pop("AGENT_DISPATCH_NOTIFY", None)
        config.write_config(
            {
                "webhook_url": "https://global.example.test/hook",
                "webhook_auth": "global-secret",
                "bot_webhooks": {
                    "程序员bot": {
                        "url": "https://coder.example.test/hook",
                        "auth": "coder-secret",
                    },
                    "dazongguan": {
                        "url": "https://guan.example.test/hook",
                        "auth": "",
                    },
                    "no-url-bot": {"url": "", "auth": "unused-secret"},
                },
            }
        )

    def test_chinese_owner_bot_uses_per_bot_url_and_auth(self) -> None:
        url, auth = config.resolve_webhook("程序员bot")
        self.assertEqual(url, "https://coder.example.test/hook")
        self.assertEqual(auth, "coder-secret")

    def test_owner_bot_is_stripped_before_lookup(self) -> None:
        url, auth = config.resolve_webhook("  程序员bot  ")
        self.assertEqual(url, "https://coder.example.test/hook")
        self.assertEqual(auth, "coder-secret")

    def test_per_bot_auth_does_not_fall_back_to_global(self) -> None:
        url, auth = config.resolve_webhook("dazongguan")
        self.assertEqual(url, "https://guan.example.test/hook")
        self.assertIsNone(auth)

    def test_unknown_bot_falls_back_to_global(self) -> None:
        url, auth = config.resolve_webhook("other-bot")
        self.assertEqual(url, "https://global.example.test/hook")
        self.assertEqual(auth, "global-secret")

    def test_empty_per_bot_url_falls_back_to_global(self) -> None:
        url, auth = config.resolve_webhook("no-url-bot")
        self.assertEqual(url, "https://global.example.test/hook")
        self.assertEqual(auth, "global-secret")

    def test_none_owner_bot_falls_back_to_global(self) -> None:
        url, auth = config.resolve_webhook(None)
        self.assertEqual(url, "https://global.example.test/hook")
        self.assertEqual(auth, "global-secret")

    def test_env_webhook_url_overrides_per_bot_routing(self) -> None:
        os.environ["AGENT_DISPATCH_WEBHOOK_URL"] = "https://env.example.test/hook"
        os.environ["AGENT_DISPATCH_WEBHOOK_AUTH"] = "env-secret"
        url, auth = config.resolve_webhook("程序员bot")
        self.assertEqual(url, "https://env.example.test/hook")
        self.assertEqual(auth, "env-secret")
        self.assertEqual(config.webhook_url(), "https://env.example.test/hook")
        self.assertEqual(config.webhook_auth(), "env-secret")

    def test_public_config_lists_bot_names_without_urls_or_secrets(self) -> None:
        public = config.public_config()
        dumped = json.dumps(public, ensure_ascii=False)
        self.assertEqual(public["registered_bots"], ["dazongguan", "no-url-bot", "程序员bot"])
        self.assertNotIn("bot_webhooks", public)
        self.assertNotIn("webhook_url", public)
        self.assertNotIn("webhook_auth", public)
        self.assertNotIn("https://coder.example.test/hook", dumped)
        self.assertNotIn("https://guan.example.test/hook", dumped)
        self.assertNotIn("https://global.example.test/hook", dumped)
        self.assertNotIn("coder-secret", dumped)
        self.assertNotIn("global-secret", dumped)
        self.assertNotIn("unused-secret", dumped)

    def test_list_bot_webhooks_never_returns_secret(self) -> None:
        listed = config.list_bot_webhooks()
        dumped = json.dumps(listed, ensure_ascii=False)
        self.assertEqual(listed["程序员bot"], {"url": "https://coder.example.test/hook", "has_auth": True})
        self.assertEqual(listed["dazongguan"], {"url": "https://guan.example.test/hook", "has_auth": False})
        self.assertNotIn("coder-secret", dumped)
        self.assertNotIn("auth", listed["程序员bot"])


class BotWebhookDeliverTests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        os.environ.pop("AGENT_DISPATCH_WEBHOOK_URL", None)
        os.environ.pop("AGENT_DISPATCH_WEBHOOK_AUTH", None)
        config.write_config(
            {
                "webhook_url": "https://global.example.test/hook",
                "webhook_auth": "global-secret",
                "bot_webhooks": {
                    "程序员bot": {
                        "url": "https://coder.example.test/hook",
                        "auth": "coder-secret",
                    },
                    "dazongguan": {"url": "https://guan.example.test/hook"},
                },
            }
        )

    def _capture_deliver(self, owner_bot: Optional[str]) -> Dict[str, Any]:
        captured: Dict[str, Any] = {}

        def fake_urlopen(req: Any, timeout: float = 10) -> _FakeResp:
            captured["url"] = req.full_url
            captured["authorization"] = req.get_header("Authorization")
            return _FakeResp()

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            captured["result"] = notify.deliver({"event": "stop", "owner_bot": owner_bot})
        return captured

    def test_deliver_routes_chinese_bot_to_per_bot_webhook(self) -> None:
        captured = self._capture_deliver("程序员bot")
        self.assertEqual(captured["url"], "https://coder.example.test/hook")
        self.assertEqual(captured["authorization"], "Bearer coder-secret")
        self.assertEqual(captured["result"], "webhook http=200")
        self.assertNotIn("coder-secret", captured["result"])

    def test_deliver_per_bot_without_auth_sends_no_global_token(self) -> None:
        captured = self._capture_deliver("dazongguan")
        self.assertEqual(captured["url"], "https://guan.example.test/hook")
        self.assertIsNone(captured["authorization"])

    def test_deliver_unknown_bot_uses_global_webhook(self) -> None:
        captured = self._capture_deliver("unknown")
        self.assertEqual(captured["url"], "https://global.example.test/hook")
        self.assertEqual(captured["authorization"], "Bearer global-secret")

    def test_curl_403_fallback_uses_per_bot_auth_without_argv_exposure(self) -> None:
        secret = "coder-secret"
        captured: Dict[str, Any] = {}

        def fake_urlopen(req: Any, timeout: float = 10) -> Any:
            captured["url"] = req.full_url
            raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", hdrs=None, fp=None)

        def fake_which(name: str) -> Optional[str]:
            return "/usr/bin/curl" if name == "curl" else None

        def fake_run(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess:
            captured["cmd"] = list(cmd)
            captured["input"] = kwargs.get("input")
            return subprocess.CompletedProcess(cmd, 0, stdout=b"200", stderr=b"")

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), mock.patch(
            "agent_bridge.notify.shutil.which", side_effect=fake_which
        ), mock.patch("agent_bridge.notify.subprocess.run", side_effect=fake_run):
            result = notify.deliver({"event": "stop", "owner_bot": "程序员bot"})

        self.assertEqual(result, "webhook http=200")
        self.assertEqual(captured["url"], "https://coder.example.test/hook")
        self.assertEqual(captured["cmd"], ["/usr/bin/curl", "-K", "-"])
        joined = " ".join(captured["cmd"])
        self.assertNotIn(secret, joined)
        self.assertNotIn("global-secret", joined)
        config_text = captured["input"].decode("utf-8")
        self.assertIn("Authorization: Bearer coder-secret", config_text)
        self.assertNotIn("global-secret", config_text)
        self.assertNotIn(secret, result)


class BotCliTests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        os.environ.pop("AGENT_DISPATCH_WEBHOOK_URL", None)
        os.environ.pop("AGENT_DISPATCH_WEBHOOK_AUTH", None)
        config.write_config(
            {
                "webhook_url": "https://global.example.test/hook",
                "webhook_auth": "global-secret",
                "host": "127.0.0.1",
            }
        )

    def _assert_secret_hidden(self, secret: str, stdout: str, stderr: str) -> None:
        self.assertNotIn(secret, stdout)
        self.assertNotIn(secret, stderr)

    def test_register_from_env_keeps_mode_and_hides_secret(self) -> None:
        secret = "env-bot-secret"
        os.environ["CODER_WEBHOOK_AUTH"] = f"  {secret}\n"
        code, out, err = run_cli(
            [
                "bot",
                "register",
                "程序员bot",
                "--webhook-url",
                "https://coder.example.test/hook",
                "--webhook-auth-env",
                "CODER_WEBHOOK_AUTH",
            ]
        )
        self.assertEqual(code, 0, out + err)
        payload = json.loads(out)
        self.assertEqual(payload["owner_bot"], "程序员bot")
        self.assertEqual(payload["webhook_url"], "https://coder.example.test/hook")
        self.assertTrue(payload["has_auth"])
        self._assert_secret_hidden(secret, out, err)
        saved = config.load_file_config()
        self.assertEqual(saved["bot_webhooks"]["程序员bot"]["auth"], secret)
        self.assertEqual(saved.get("webhook_auth"), "global-secret")
        self.assertEqual(saved.get("host"), "127.0.0.1")
        mode = stat.S_IMODE(os.stat(config.config_path()).st_mode)
        self.assertEqual(mode, 0o600)
        url, auth = config.resolve_webhook("程序员bot")
        self.assertEqual(url, "https://coder.example.test/hook")
        self.assertEqual(auth, secret)

    def test_register_from_file_and_delete_auth_file(self) -> None:
        secret = "file-bot-secret"
        auth_path = os.path.join(self.home, "bot-auth.txt")
        with open(auth_path, "w", encoding="utf-8") as fh:
            fh.write(f"\n{secret}\n")
        code, out, err = run_cli(
            [
                "bot",
                "register",
                "dazongguan",
                "--webhook-url",
                "https://guan.example.test/hook",
                "--webhook-auth-file",
                auth_path,
                "--delete-auth-file",
            ]
        )
        self.assertEqual(code, 0, out + err)
        payload = json.loads(out)
        self.assertTrue(payload["has_auth"])
        self._assert_secret_hidden(secret, out, err)
        self.assertFalse(os.path.exists(auth_path))
        saved = config.load_file_config()
        self.assertEqual(saved["bot_webhooks"]["dazongguan"]["auth"], secret)
        mode = stat.S_IMODE(os.stat(config.config_path()).st_mode)
        self.assertEqual(mode, 0o600)

    def test_register_from_stdin(self) -> None:
        secret = "stdin-bot-secret"
        code, out, err = run_cli(
            [
                "bot",
                "register",
                "stdin-bot",
                "--webhook-url",
                "https://stdin.example.test/hook",
                "--webhook-auth-stdin",
            ],
            stdin=f" {secret} \n",
        )
        self.assertEqual(code, 0, out + err)
        payload = json.loads(out)
        self.assertEqual(payload["owner_bot"], "stdin-bot")
        self.assertTrue(payload["has_auth"])
        self._assert_secret_hidden(secret, out, err)
        self.assertEqual(config.load_file_config()["bot_webhooks"]["stdin-bot"]["auth"], secret)

    def test_register_without_auth_sets_has_auth_false(self) -> None:
        code, out, err = run_cli(
            ["bot", "register", "plain-bot", "--webhook-url", "https://plain.example.test/hook"]
        )
        self.assertEqual(code, 0, out + err)
        payload = json.loads(out)
        self.assertFalse(payload["has_auth"])
        url, auth = config.resolve_webhook("plain-bot")
        self.assertEqual(url, "https://plain.example.test/hook")
        self.assertIsNone(auth)

    def test_list_and_remove(self) -> None:
        config.register_bot_webhook("程序员bot", "https://coder.example.test/hook", "coder-secret")
        config.register_bot_webhook("dazongguan", "https://guan.example.test/hook", None)
        code, out, err = run_cli(["bot", "list"])
        self.assertEqual(code, 0, out + err)
        payload = json.loads(out)
        names = [item["owner_bot"] for item in payload["bots"]]
        self.assertEqual(names, ["dazongguan", "程序员bot"])
        self.assertTrue(payload["global_webhook_configured"])
        dumped = json.dumps(payload, ensure_ascii=False)
        self.assertNotIn("coder-secret", dumped)
        self.assertNotIn("global-secret", dumped)
        self.assertNotIn("coder-secret", err)
        coder = [item for item in payload["bots"] if item["owner_bot"] == "程序员bot"][0]
        self.assertEqual(coder["webhook_url"], "https://coder.example.test/hook")
        self.assertTrue(coder["has_auth"])
        guan = [item for item in payload["bots"] if item["owner_bot"] == "dazongguan"][0]
        self.assertFalse(guan["has_auth"])

        code, out, err = run_cli(["bot", "remove", "程序员bot"])
        self.assertEqual(code, 0, out + err)
        removed = json.loads(out)
        self.assertTrue(removed["removed"])
        self.assertNotIn("程序员bot", config.list_bot_webhooks())
        self.assertIn("dazongguan", config.list_bot_webhooks())
        saved = config.load_file_config()
        self.assertEqual(saved.get("webhook_url"), "https://global.example.test/hook")
        mode = stat.S_IMODE(os.stat(config.config_path()).st_mode)
        self.assertEqual(mode, 0o600)

    def test_delete_auth_file_runs_even_when_register_fails(self) -> None:
        auth_path = os.path.join(self.home, "fail-auth.txt")
        with open(auth_path, "w", encoding="utf-8") as fh:
            fh.write("should-not-leak\n")
        code, out, err = run_cli(
            [
                "bot",
                "register",
                "程序员bot",
                "--webhook-url",
                "",
                "--webhook-auth-file",
                auth_path,
                "--delete-auth-file",
            ]
        )
        self.assertNotEqual(code, 0)
        self.assertFalse(os.path.exists(auth_path))
        self.assertNotIn("should-not-leak", out)
        self.assertNotIn("should-not-leak", err)

    def test_parser_rejects_raw_webhook_auth_flag(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "agent_bridge",
                "bot",
                "register",
                "程序员bot",
                "--webhook-url",
                "https://coder.example.test/hook",
                "--webhook-auth",
                "raw-secret",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=os.path.abspath(os.path.join(os.path.dirname(__file__), "..")),
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertNotIn("raw-secret", proc.stdout)


if __name__ == "__main__":
    unittest.main()
