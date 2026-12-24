"""HTTP API for viewing and editing fallback and per-bot webhooks."""

from __future__ import annotations

import json
import os
import stat
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional, Tuple

from agent_bridge import config
from agent_bridge.server import serve_in_thread
from tests.helpers import IsolatedEnv, free_port

CODER_SECRET = "coder-secret-token"
GLOBAL_SECRET = "global-secret-token"
GUAN_SECRET = "guan-secret-token"


def http_exchange(
    method: str,
    url: str,
    body: Optional[Dict[str, Any]] = None,
) -> Tuple[int, Dict[str, Any], str]:
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            payload = json.loads(raw) if raw else {}
            return resp.status, payload, raw
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            payload = {"raw": raw}
        return exc.code, payload, raw


class BotWebhookAPITests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        os.environ.pop("AGENT_DISPATCH_WEBHOOK_URL", None)
        os.environ.pop("AGENT_DISPATCH_WEBHOOK_AUTH", None)
        config.write_config(
            {
                "webhook_url": "https://global.example.test/hook",
                "webhook_auth": GLOBAL_SECRET,
                "bot_webhooks": {
                    "程序员bot": {
                        "url": "https://coder.example.test/hook",
                        "auth": CODER_SECRET,
                    },
                    "dazongguan": {
                        "url": "https://guan.example.test/hook",
                        "auth": "",
                    },
                },
            }
        )
        self.port = free_port()
        os.environ["AGENT_BRIDGE_PORT"] = str(self.port)
        self.httpd, self.thread = serve_in_thread("127.0.0.1", self.port)
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def _assert_no_secrets(self, raw: str) -> None:
        for secret in (CODER_SECRET, GLOBAL_SECRET, GUAN_SECRET, "brand-new-secret"):
            self.assertNotIn(secret, raw)
        self.assertNotIn('"auth":', raw)
        self.assertNotIn('"webhook_auth"', raw)

    def test_get_bot_webhooks_is_sorted_and_sanitized(self) -> None:
        status, payload, raw = http_exchange("GET", self.base + "/bot-webhooks")
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(
            payload["fallback"],
            {
                "configured": True,
                "url": "https://global.example.test/hook",
                "has_auth": True,
            },
        )
        names = [item["owner_bot"] for item in payload["bots"]]
        self.assertEqual(names, ["dazongguan", "程序员bot"])
        coder = payload["bots"][1]
        self.assertEqual(coder["url"], "https://coder.example.test/hook")
        self.assertTrue(coder["has_auth"])
        guan = payload["bots"][0]
        self.assertFalse(guan["has_auth"])
        self._assert_no_secrets(raw)

    def test_put_upsert_chinese_bot_and_keep_existing_auth(self) -> None:
        status, payload, raw = http_exchange(
            "PUT",
            self.base + "/bot-webhooks",
            {
                "owner_bot": "  程序员bot  ",
                "url": "https://coder.example.test/v2",
                "keep_existing_auth": True,
            },
        )
        self.assertEqual(status, 200, raw)
        self.assertEqual(payload["owner_bot"], "程序员bot")
        self.assertEqual(payload["url"], "https://coder.example.test/v2")
        self.assertTrue(payload["has_auth"])
        self._assert_no_secrets(raw)
        saved = config.load_file_config()
        self.assertEqual(saved["bot_webhooks"]["程序员bot"]["auth"], CODER_SECRET)
        self.assertEqual(saved["bot_webhooks"]["程序员bot"]["url"], "https://coder.example.test/v2")
        mode = stat.S_IMODE(os.stat(config.config_path()).st_mode)
        self.assertEqual(mode, 0o600)

    def test_post_upsert_replaces_auth_when_provided(self) -> None:
        status, payload, raw = http_exchange(
            "POST",
            self.base + "/bot-webhooks",
            {
                "owner_bot": "dazongguan",
                "url": "https://guan.example.test/hook",
                "auth": "  brand-new-secret  ",
            },
        )
        self.assertEqual(status, 200, raw)
        self.assertTrue(payload["has_auth"])
        self._assert_no_secrets(raw)
        self.assertEqual(config.load_file_config()["bot_webhooks"]["dazongguan"]["auth"], "brand-new-secret")

    def test_clear_auth_removes_stored_secret(self) -> None:
        status, payload, raw = http_exchange(
            "PUT",
            self.base + "/bot-webhooks",
            {
                "owner_bot": "程序员bot",
                "url": "https://coder.example.test/hook",
                "clear_auth": True,
            },
        )
        self.assertEqual(status, 200, raw)
        self.assertFalse(payload["has_auth"])
        self._assert_no_secrets(raw)
        self.assertEqual(config.load_file_config()["bot_webhooks"]["程序员bot"]["auth"], "")
        url, auth = config.resolve_webhook("程序员bot")
        self.assertEqual(url, "https://coder.example.test/hook")
        self.assertIsNone(auth)

    def test_put_rejects_blank_bot_and_non_http_url(self) -> None:
        status, payload, raw = http_exchange(
            "PUT",
            self.base + "/bot-webhooks",
            {"owner_bot": "   ", "url": "https://ok.example.test/hook"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"], "bad_args")
        self._assert_no_secrets(raw)

        status, payload, raw = http_exchange(
            "PUT",
            self.base + "/bot-webhooks",
            {"owner_bot": "new-bot", "url": "ftp://bad.example.test/hook"},
        )
        self.assertEqual(status, 400)
        self.assertIn("http://", payload["message"])
        self._assert_no_secrets(raw)

    def test_put_fallback_keep_and_clear_auth(self) -> None:
        status, payload, raw = http_exchange(
            "PUT",
            self.base + "/bot-webhooks/fallback",
            {"url": "https://global.example.test/v2", "keep_existing_auth": True},
        )
        self.assertEqual(status, 200, raw)
        self.assertEqual(payload["url"], "https://global.example.test/v2")
        self.assertTrue(payload["has_auth"])
        self.assertTrue(payload["configured"])
        self._assert_no_secrets(raw)
        self.assertEqual(config.stored_webhook_auth(), GLOBAL_SECRET)

        status, payload, raw = http_exchange(
            "PUT",
            self.base + "/bot-webhooks/fallback",
            {
                "url": "https://global.example.test/v2",
                "auth": "brand-new-secret",
            },
        )
        self.assertEqual(status, 200, raw)
        self.assertTrue(payload["has_auth"])
        self._assert_no_secrets(raw)
        self.assertEqual(config.stored_webhook_auth(), "brand-new-secret")

        status, payload, raw = http_exchange(
            "PUT",
            self.base + "/bot-webhooks/fallback",
            {"url": "https://global.example.test/v2", "clear_auth": True},
        )
        self.assertEqual(status, 200, raw)
        self.assertFalse(payload["has_auth"])
        self._assert_no_secrets(raw)
        self.assertEqual(config.stored_webhook_auth(), "")

        status, payload, raw = http_exchange("GET", self.base + "/bot-webhooks")
        self.assertEqual(status, 200)
        self.assertEqual(payload["fallback"]["url"], "https://global.example.test/v2")
        self.assertFalse(payload["fallback"]["has_auth"])
        self._assert_no_secrets(raw)

    def test_delete_chinese_owner_bot_via_urlencoded_path(self) -> None:
        encoded = urllib.parse.quote("程序员bot", safe="")
        status, payload, raw = http_exchange("DELETE", self.base + f"/bot-webhooks/{encoded}")
        self.assertEqual(status, 200, raw)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["removed"], "程序员bot")
        self._assert_no_secrets(raw)
        self.assertNotIn("程序员bot", config.list_bot_webhooks())
        self.assertIn("dazongguan", config.list_bot_webhooks())
        mode = stat.S_IMODE(os.stat(config.config_path()).st_mode)
        self.assertEqual(mode, 0o600)

        status, payload, raw = http_exchange("DELETE", self.base + f"/bot-webhooks/{encoded}")
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"], "not_found")
        self._assert_no_secrets(raw)

    def test_get_after_mutations_never_leaks_secrets(self) -> None:
        http_exchange(
            "PUT",
            self.base + "/bot-webhooks",
            {
                "owner_bot": "new-bot",
                "url": "http://plain.example.test/hook",
                "auth": "brand-new-secret",
            },
        )
        status, payload, raw = http_exchange("GET", self.base + "/bot-webhooks")
        self.assertEqual(status, 200)
        names = [item["owner_bot"] for item in payload["bots"]]
        self.assertEqual(names, ["dazongguan", "new-bot", "程序员bot"])
        self._assert_no_secrets(raw)
        dumped = json.dumps(payload, ensure_ascii=False)
        self._assert_no_secrets(dumped)
