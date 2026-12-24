"""REST API, SSE streaming, and dashboard HTML."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict, Tuple

from agent_bridge import config, core, db
from agent_bridge.server import serve_in_thread
from tests.helpers import IsolatedEnv, free_port


def http_json(method: str, url: str, body: Dict[str, Any] | None = None) -> Dict[str, Any]:
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_json_status(
    method: str, url: str, body: Dict[str, Any] | None = None
) -> Tuple[int, Dict[str, Any]]:
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            payload = {"raw": raw}
        return exc.code, payload


class ServerTests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        self.port = free_port()
        os.environ["AGENT_BRIDGE_PORT"] = str(self.port)
        self.httpd, self.thread = serve_in_thread("127.0.0.1", self.port)
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def test_dashboard_and_health(self):
        with urllib.request.urlopen(self.base + "/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
            self.assertEqual(resp.status, 200)
            self.assertIn("agent-bridge", html)
            self.assertIn("waiting_input", html)
            self.assertIn("Approve", html)
            self.assertIn("prefers-color-scheme: dark", html)
            self.assertIn("color-scheme: light dark", html)
            self.assertIn("已复制", html)
            self.assertIn("copy-btn", html)
        health = http_json("GET", self.base + "/health")
        self.assertTrue(health["ok"])
        self.assertEqual(health["service"], "agent-bridge")
        listing = http_json("GET", self.base + "/tasks")
        self.assertTrue(listing["ok"])
        self.assertEqual(listing["tasks"], [])

    def test_dispatch_status_logs_sse_and_stop(self):
        os.environ["MOCK_CODEX_MODE"] = "hang"
        created = http_json(
            "POST",
            self.base + "/tasks",
            {
                "owner_bot": "owner-a",
                "repo": self.repo,
                "prompt": "hang for sse",
                "cli": "codex",
                "worktree": "none",
            },
        )
        task_id = created["task_id"]
        self.wait_status(task_id, {"running", "registered", "waiting_input"})
        detail = http_json("GET", self.base + f"/tasks/{task_id}")
        self.assertEqual(detail["task_id"], task_id)
        self.assertIn("attach_cmd", detail)

        req = urllib.request.Request(
            self.base + f"/tasks/{task_id}/logs",
            headers={"Accept": "text/event-stream"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            self.assertIn("text/event-stream", resp.headers.get("Content-Type", ""))
            buf = b""
            saw_log = False
            while True:
                chunk = resp.read(256)
                if not chunk:
                    break
                buf += chunk
                if b"event: log" in buf or b"event: hello" in buf:
                    saw_log = True
                if saw_log and (b"event: log" in buf or b"[codex-rpc]" in buf or b"[wrapper]" in buf):
                    break
                if len(buf) > 8000:
                    break
            self.assertTrue(saw_log or b"hello" in buf)

        stopped = http_json("POST", self.base + f"/tasks/{task_id}/stop", {})
        self.assertEqual(stopped["status"], "stopped")

    def test_reply_via_rest(self):
        os.environ["MOCK_CODEX_MODE"] = "approval"
        created = http_json(
            "POST",
            self.base + "/tasks",
            {
                "owner_bot": "owner-a",
                "repo": self.repo,
                "prompt": "approve me",
                "cli": "codex",
                "worktree": "none",
            },
        )
        task_id = created["task_id"]
        self.wait_status(task_id, "waiting_input")
        replied = http_json("POST", self.base + f"/tasks/{task_id}/reply", {"action": "approve"})
        self.assertTrue(replied["ok"])
        self.wait_status(task_id, "done")
        events = http_json("GET", self.base + f"/tasks/{task_id}/events")
        names = [e["event"] for e in events["events"]]
        self.assertIn("waiting_input", names)
        self.assertIn("reply", names)

    def test_post_tasks_allows_bypass_with_worktree_none(self):
        status, created = http_json_status(
            "POST",
            self.base + "/tasks",
            {
                "owner_bot": "owner-a",
                "repo": self.repo,
                "prompt": "bypass reuse",
                "cli": "codex",
                "worktree": "none",
                "permission": "bypass",
                "dry_run": True,
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(created["ok"])
        self.assertTrue(created["dry_run"])
        self.assertEqual(created["approval_policy"], "never")
        task = db.get_task(created["task_id"])
        self.assertEqual(task["permission"], "bypass")
        self.assertEqual(os.path.realpath(task["worktree_path"]), os.path.realpath(self.repo))

    def test_post_tasks_rejects_invalid_permission(self):
        status, payload = http_json_status(
            "POST",
            self.base + "/tasks",
            {
                "owner_bot": "owner-a",
                "repo": self.repo,
                "prompt": "bad permission",
                "cli": "codex",
                "worktree": "none",
                "permission": "full",
                "dry_run": True,
            },
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"], "bad_args")
        self.assertIn("permission must be default|bypass", payload["message"])


class InitSmokeTests(IsolatedEnv):
    def test_init_skip_daemon(self):
        from agent_bridge.init import run_init

        result = run_init(source=os.path.abspath(os.path.join(os.path.dirname(__file__), "..")), skip_daemon=True)
        self.assertTrue(result["ok"])
        self.assertTrue(os.path.isdir(self.install_home))
        self.assertTrue(os.path.isfile(os.path.join(self.dispatch_home, "config.json")))
        self.assertTrue(os.path.isfile(config.db_path()))
