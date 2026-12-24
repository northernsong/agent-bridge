"""Webhook auth, symlink CLI entrypoint, and local /health identity checks."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional
from unittest import mock

from agent_bridge import config, notify
from agent_bridge.cli import build_parser
from agent_bridge.doctor import run_doctor
from agent_bridge.errors import BridgeError
from agent_bridge.init import run_init, wait_health
from tests.helpers import IsolatedEnv, ROOT, free_port


class _FakeResp:
    status = 200

    def __enter__(self) -> "_FakeResp":
        return self

    def __exit__(self, *args: Any) -> bool:
        return False


class _HealthHandler(BaseHTTPRequestHandler):
    payload: Dict[str, Any] = {}

    def do_GET(self) -> None:  # noqa: N802
        body = json.dumps(self.payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: Any) -> None:
        return


def _serve_health(payload: Dict[str, Any], port: int) -> ThreadingHTTPServer:
    handler = type("HealthHandler", (_HealthHandler,), {"payload": payload})
    httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    httpd.thread = thread  # type: ignore[attr-defined]
    return httpd


class WebhookAuthConfigTests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        os.environ.pop("AGENT_DISPATCH_WEBHOOK_AUTH", None)
        os.environ.pop("AGENT_DISPATCH_WEBHOOK_URL", None)
        os.environ.pop("AGENT_DISPATCH_NOTIFY", None)

    def test_webhook_auth_from_config_json(self) -> None:
        config.write_config({"webhook_auth": "file-token", "webhook_url": "https://example.test/hook"})
        self.assertEqual(config.webhook_auth(), "file-token")
        public = config.public_config()
        dumped = json.dumps(public)
        self.assertNotIn("webhook_auth", public)
        self.assertNotIn("webhook_url", public)
        self.assertNotIn("file-token", dumped)
        self.assertNotIn("https://example.test/hook", dumped)
        self.assertTrue(public["callback_configured"])

    def test_webhook_auth_env_overrides_config(self) -> None:
        config.write_config({"webhook_auth": "file-token"})
        os.environ["AGENT_DISPATCH_WEBHOOK_AUTH"] = "env-token"
        self.assertEqual(config.webhook_auth(), "env-token")
        public = config.public_config()
        dumped = json.dumps(public)
        self.assertNotIn("webhook_auth", public)
        self.assertNotIn("env-token", dumped)
        self.assertNotIn("file-token", dumped)

    def test_write_config_defaults_include_empty_webhook_auth(self) -> None:
        written = config.write_config()
        self.assertEqual(written.get("webhook_auth"), "")
        mode = stat.S_IMODE(os.stat(config.config_path()).st_mode)
        self.assertEqual(mode, 0o600)


class WebhookAuthPostTests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        os.environ.pop("AGENT_DISPATCH_WEBHOOK_AUTH", None)

    def _capture_post(self, token: Optional[str]) -> Dict[str, Any]:
        if token is None:
            os.environ.pop("AGENT_DISPATCH_WEBHOOK_AUTH", None)
            config.write_config({"webhook_auth": ""})
        else:
            os.environ["AGENT_DISPATCH_WEBHOOK_AUTH"] = token
        captured: Dict[str, Any] = {}

        def fake_urlopen(req: Any, timeout: float = 10) -> _FakeResp:
            captured["authorization"] = req.get_header("Authorization")
            captured["user_agent"] = req.get_header("User-agent") or req.get_header("User-Agent")
            captured["accept"] = req.get_header("Accept")
            captured["content_type"] = req.get_header("Content-type") or req.get_header("Content-Type")
            captured["headers"] = dict(req.headers)
            return _FakeResp()

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            result = notify._post_json("https://example.test/hook", {"event": "stop"}, token)
        captured["result"] = result
        return captured

    def test_raw_token_gets_bearer_prefix(self) -> None:
        captured = self._capture_post("secret-token")
        self.assertEqual(captured["authorization"], "Bearer secret-token")
        self.assertNotIn("secret-token", captured["result"])

    def test_prefixed_bearer_token_kept_as_is(self) -> None:
        captured = self._capture_post("Bearer already-set")
        self.assertEqual(captured["authorization"], "Bearer already-set")

    def test_prefixed_bearer_token_case_insensitive(self) -> None:
        captured = self._capture_post("bearer mixed-case")
        self.assertEqual(captured["authorization"], "bearer mixed-case")

    def test_empty_auth_sends_no_authorization_header(self) -> None:
        captured = self._capture_post(None)
        self.assertIsNone(captured["authorization"])

    def test_post_json_sends_explicit_user_agent_and_accept(self) -> None:
        captured = self._capture_post("secret-token")
        self.assertEqual(captured["user_agent"], "agent-bridge/0.1")
        self.assertEqual(captured["accept"], "application/json")
        self.assertEqual(captured["content_type"], "application/json")
        self.assertNotIn("Python-urllib", captured["user_agent"] or "")
        self.assertNotIn("secret-token", captured["result"])

    def test_403_falls_back_to_curl_without_exposing_token(self) -> None:
        secret = "curl-secret-token"
        os.environ["AGENT_DISPATCH_WEBHOOK_AUTH"] = secret
        captured: Dict[str, Any] = {}

        def fake_urlopen(req: Any, timeout: float = 10) -> Any:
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
            result = notify._post_json("https://example.test/hook", {"event": "stop"}, secret)

        self.assertEqual(result, "webhook http=200")
        self.assertEqual(captured["cmd"], ["/usr/bin/curl", "-K", "-"])
        joined = " ".join(captured["cmd"])
        self.assertNotIn(secret, joined)
        config_text = captured["input"].decode("utf-8")
        self.assertIn("Authorization: Bearer curl-secret-token", config_text)
        self.assertIn("User-Agent: agent-bridge/0.1", config_text)
        self.assertIn("Accept: application/json", config_text)
        self.assertNotIn(secret, result)

    def test_403_without_curl_reraises(self) -> None:
        def fake_urlopen(req: Any, timeout: float = 10) -> Any:
            raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", hdrs=None, fp=None)

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), mock.patch(
            "agent_bridge.notify.shutil.which", return_value=None
        ):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                notify._post_json("https://example.test/hook", {"event": "stop"}, None)
        self.assertEqual(ctx.exception.code, 403)


class InitWebhookAuthTests(IsolatedEnv):
    def test_init_writes_webhook_auth_without_printing_secret(self) -> None:
        secret = "init-secret-token"
        args = build_parser().parse_args(
            ["init", "--skip-daemon", "--webhook-url", "https://example.test/hook", "--webhook-auth", secret]
        )
        self.assertEqual(args.webhook_auth, secret)
        result = run_init(
            source=ROOT,
            skip_daemon=True,
            webhook_url="https://example.test/hook",
            webhook_auth=secret,
        )
        dumped = json.dumps(result)
        self.assertTrue(result["ok"])
        self.assertNotIn(secret, dumped)
        self.assertNotIn("webhook_auth", result)
        self.assertNotIn("webhook_url", result)
        saved = config.load_file_config()
        self.assertEqual(saved.get("webhook_auth"), secret)
        mode = stat.S_IMODE(os.stat(config.config_path()).st_mode)
        self.assertEqual(mode, 0o600)
        self.assertEqual(config.webhook_auth(), secret)


class HealthIdentityTests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        self.port = free_port()
        os.environ["AGENT_BRIDGE_PORT"] = str(self.port)
        os.environ["AGENT_BRIDGE_HOST"] = "127.0.0.1"
        self.httpd: Optional[ThreadingHTTPServer] = None

    def tearDown(self) -> None:
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
        super().tearDown()

    def _service_check(self) -> Dict[str, Any]:
        result = run_doctor()
        for check in result["checks"]:
            if check["name"] == "service":
                return check
        raise AssertionError("doctor did not report a service check")

    def test_doctor_accepts_matching_db_path(self) -> None:
        self.httpd = _serve_health({"ok": True, "db_path": config.db_path()}, self.port)
        check = self._service_check()
        self.assertTrue(check["ok"])
        self.assertIn("http 200", check["detail"])

    def test_doctor_flags_db_path_mismatch_as_port_conflict(self) -> None:
        foreign = os.path.join(self.home, "other-dispatch", "tasks.db")
        self.httpd = _serve_health({"ok": True, "db_path": foreign}, self.port)
        check = self._service_check()
        self.assertFalse(check["ok"])
        self.assertIn("port conflict", check["detail"])
        self.assertIn(foreign, check["detail"])
        self.assertIn(config.db_path(), check["detail"])

    def test_wait_health_rejects_foreign_db_path(self) -> None:
        foreign = os.path.join(self.home, "remote-demo", "tasks.db")
        self.httpd = _serve_health({"ok": True, "db_path": foreign}, self.port)
        with self.assertRaises(BridgeError) as ctx:
            wait_health(timeout=1.2)
        self.assertIn("port conflict", ctx.exception.message)
        self.assertIn(foreign, ctx.exception.message)


class SymlinkCliTests(unittest.TestCase):
    def test_symlinked_bin_resolves_package_root(self) -> None:
        real_bin = os.path.join(ROOT, "bin", "agent-bridge")
        self.assertTrue(os.path.isfile(real_bin))
        with tempfile.TemporaryDirectory() as link_dir:
            link = os.path.join(link_dir, "agent-bridge")
            os.symlink(real_bin, link)
            env = os.environ.copy()
            env.pop("PYTHONPATH", None)
            proc = subprocess.run(
                [sys.executable, link, "--help"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
                cwd=link_dir,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("agent-bridge", proc.stdout)
        self.assertIn("init", proc.stdout)
