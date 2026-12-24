"""Roster hot-reload, enrichment, HTTP API, office page, and CLI."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

from agent_bridge import config, db, projects, roster, work_tasks
from agent_bridge.cli import main as cli_main
from agent_bridge.server import serve_in_thread
from tests.helpers import IsolatedEnv, ROOT, free_port


def http_json(method: str, url: str, body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_text(url: str) -> tuple[int, str]:
    with urllib.request.urlopen(url, timeout=10) as resp:
        return resp.status, resp.read().decode("utf-8")


SAMPLE_ROSTER = {
    "version": 1,
    "section_id": "section-test",
    "next_index": 7,
    "bots": [
        {
            "code": "01",
            "agent_id": "11111111-2222-3333-4444-555555555555",
            "name": "开发 · agent-bridge",
            "status": "active",
            "project": "agent-bridge 长期维护 & 办公室可视化",
            "bridge_project": "P-1",
            "bridge_task": "T-1",
            "repo": "~/.agent-bridge",
            "feishu_url": None,
            "created_at": "2026-12-24T14:10:22+08:00",
            "archived_at": None,
        },
        {
            "code": "02",
            "agent_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            "name": "开发 · 二号",
            "status": "active",
            "project": "第二活跃工位",
            "bridge_project": "P-1",
            "bridge_task": None,
            "repo": "~/project/demo",
            "feishu_url": "https://example.com/feishu",
            "created_at": "2026-12-24T14:11:00+08:00",
            "archived_at": None,
        },
        {
            "code": "03",
            "agent_id": None,
            "name": "等待 · 输入",
            "status": "idle",
            "project": "卡在审批",
            "bridge_project": None,
            "bridge_task": None,
            "repo": None,
            "feishu_url": None,
            "created_at": "2026-12-24T14:12:00+08:00",
            "archived_at": None,
        },
        {
            "code": "04",
            "agent_id": None,
            "name": "休息 · 甲",
            "status": "idle",
            "project": "摸鱼中",
            "bridge_project": None,
            "bridge_task": None,
            "repo": None,
            "feishu_url": None,
            "created_at": "2026-12-24T14:13:00+08:00",
            "archived_at": None,
        },
        {
            "code": "05",
            "agent_id": None,
            "name": "休息 · 乙",
            "status": "idle",
            "project": "咖啡时间",
            "bridge_project": None,
            "bridge_task": None,
            "repo": None,
            "feishu_url": None,
            "created_at": "2026-12-24T14:14:00+08:00",
            "archived_at": None,
        },
        {
            "code": "99",
            "agent_id": None,
            "name": "归档 · 旧 bot",
            "status": "archived",
            "project": "legacy",
            "bridge_project": None,
            "bridge_task": None,
            "repo": None,
            "feishu_url": None,
            "created_at": "2026-01-01T00:00:00+08:00",
            "archived_at": "2026-12-01T00:00:00+08:00",
        },
    ],
}


class RosterUnitTests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        roster.reset_cache()

    def _write_roster(self, payload: Dict[str, Any], path: Optional[str] = None) -> str:
        target = path or config.roster_path()
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        return target

    def _seed_sqlite(self) -> None:
        projects.create_project({"name": "Bridge", "owner": "demo", "status": "active"})
        work_tasks.create_work_task({"title": "办公室可视化", "project_id": "P-1", "status": "in_progress"})
        db.insert_task(
            {
                "task_id": "A-run-1",
                "owner_bot": "开发 · agent-bridge",
                "cli": "codex",
                "repo_path": self.repo,
                "status": "running",
                "purpose": "office viz",
                "work_task_id": "T-1",
            }
        )
        db.insert_task(
            {
                "task_id": "A-wait-1",
                "owner_bot": "等待 · 输入",
                "cli": "codex",
                "repo_path": self.repo,
                "status": "waiting_input",
                "purpose": "need approve",
            }
        )
        db.insert_task(
            {
                "task_id": "A-done-1",
                "owner_bot": "休息 · 甲",
                "cli": "codex",
                "repo_path": self.repo,
                "status": "done",
                "purpose": "finished",
            }
        )

    def test_missing_file_returns_empty_roster(self) -> None:
        path = config.roster_path()
        self.assertFalse(os.path.isfile(path))
        payload = roster.get_roster()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["bots"], [])
        self.assertNotIn("error", payload)

    def test_atomic_write_mode_600(self) -> None:
        result = roster.write_roster(SAMPLE_ROSTER)
        path = result["path"]
        self.assertTrue(os.path.isfile(path))
        mode = stat.S_IMODE(os.stat(path).st_mode)
        self.assertEqual(mode, 0o600)
        with open(path, "r", encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual(saved["version"], 1)
        self.assertEqual(len(saved["bots"]), 6)

    def test_hot_reload_on_mtime_change(self) -> None:
        self._write_roster(SAMPLE_ROSTER)
        first = roster.get_roster(include_archived=True)
        self.assertEqual(len(first["bots"]), 6)
        time.sleep(0.05)
        updated = dict(SAMPLE_ROSTER)
        updated["bots"] = SAMPLE_ROSTER["bots"][:2]
        self._write_roster(updated)
        # Ensure mtime advances on coarse filesystems
        os.utime(config.roster_path(), None)
        second = roster.get_roster(include_archived=True)
        self.assertEqual(len(second["bots"]), 2)

    def test_invalid_json_keeps_last_valid_cache(self) -> None:
        self._write_roster(SAMPLE_ROSTER)
        ok = roster.get_roster(include_archived=True)
        self.assertEqual(len(ok["bots"]), 6)
        path = config.roster_path()
        time.sleep(0.05)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{not-json")
        os.utime(path, None)
        broken = roster.get_roster(include_archived=True)
        self.assertEqual(len(broken["bots"]), 6)
        self.assertIn("error", broken)
        self.assertIn("warning", broken)
        self.assertIn("invalid roster JSON", broken["error"])

    def test_effective_state_and_enrichment(self) -> None:
        self._seed_sqlite()
        self._write_roster(SAMPLE_ROSTER)
        payload = roster.get_roster(include_archived=True)
        by_code = {b["code"]: b for b in payload["bots"]}
        self.assertEqual(by_code["01"]["effective_state"], "active")
        self.assertEqual(by_code["01"]["bridge_project_ref"]["project_id"], "P-1")
        self.assertEqual(by_code["01"]["bridge_task_ref"]["task_id"], "T-1")
        self.assertTrue(by_code["01"]["active_tasks"])
        self.assertEqual(by_code["03"]["effective_state"], "waiting_input")
        self.assertEqual(by_code["04"]["effective_state"], "idle")
        self.assertEqual(by_code["05"]["effective_state"], "idle")
        self.assertEqual(by_code["99"]["effective_state"], "archived")

        default = roster.get_roster(include_archived=False)
        codes = {b["code"] for b in default["bots"]}
        self.assertNotIn("99", codes)
        self.assertIn("01", codes)

    def test_compute_effective_state_rules(self) -> None:
        self.assertEqual(
            roster.compute_effective_state({"status": "active", "archived_at": "x"}, []),
            "archived",
        )
        self.assertEqual(
            roster.compute_effective_state({"status": "archived"}, []),
            "archived",
        )
        self.assertEqual(
            roster.compute_effective_state(
                {"status": "idle"},
                [{"status": "waiting_input"}],
            ),
            "waiting_input",
        )
        self.assertEqual(
            roster.compute_effective_state(
                {"status": "idle"},
                [{"status": "running"}],
            ),
            "active",
        )
        self.assertEqual(
            roster.compute_effective_state({"status": "active"}, []),
            "active",
        )
        self.assertEqual(
            roster.compute_effective_state({"status": "idle"}, []),
            "idle",
        )


class RosterAPITests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        roster.reset_cache()
        self.port = free_port()
        os.environ["AGENT_BRIDGE_PORT"] = str(self.port)
        self.httpd, self.thread = serve_in_thread("127.0.0.1", self.port)
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def test_get_put_office_and_exclude_archived(self) -> None:
        empty = http_json("GET", self.base + "/roster")
        self.assertTrue(empty["ok"])
        self.assertEqual(empty["bots"], [])

        put = http_json("PUT", self.base + "/roster", SAMPLE_ROSTER)
        self.assertTrue(put["ok"])
        self.assertEqual(len(put["bots"]), 6)

        listed = http_json("GET", self.base + "/roster")
        codes = {b["code"] for b in listed["bots"]}
        self.assertNotIn("99", codes)
        self.assertEqual(len(listed["bots"]), 5)

        with_arch = http_json("GET", self.base + "/roster?include_archived=1")
        self.assertEqual(len(with_arch["bots"]), 6)

        post = http_json("POST", self.base + "/roster", SAMPLE_ROSTER)
        self.assertTrue(post["ok"])

        status, html = http_text(self.base + "/office")
        self.assertEqual(status, 200)
        self.assertIn("像素办公室", html)
        self.assertIn("工位办公区", html)
        self.assertIn("休息区", html)
        self.assertIn("/roster", html)

        status, dash = http_text(self.base + "/")
        self.assertEqual(status, 200)
        self.assertIn("/office", dash)

    def test_put_rejects_bad_payload(self) -> None:
        req = urllib.request.Request(
            self.base + "/roster",
            data=json.dumps({"version": 1, "bots": [{"code": "01"}]}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="PUT",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(ctx.exception.code, 400)


class RosterCLITests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        roster.reset_cache()
        os.environ["AGENT_BRIDGE_DIRECT"] = "1"

    def test_cli_path_show_sync(self) -> None:
        path_out = subprocess.check_output(
            [sys.executable, "-m", "agent_bridge", "roster", "path"],
            cwd=ROOT,
            env=os.environ.copy(),
            text=True,
        )
        path_payload = json.loads(path_out)
        self.assertEqual(path_payload["path"], config.roster_path())

        src = os.path.join(self.home, "seed-roster.json")
        with open(src, "w", encoding="utf-8") as fh:
            json.dump(SAMPLE_ROSTER, fh)

        sync_code = cli_main(["roster", "sync", "--file", src])
        self.assertEqual(sync_code, 0)
        self.assertTrue(os.path.isfile(config.roster_path()))

        show = subprocess.check_output(
            [sys.executable, "-m", "agent_bridge", "roster", "show", "--json", "--include-archived"],
            cwd=ROOT,
            env=os.environ.copy(),
            text=True,
        )
        payload = json.loads(show)
        self.assertEqual(len(payload["bots"]), 6)

        text = subprocess.check_output(
            [sys.executable, "-m", "agent_bridge", "roster", "show"],
            cwd=ROOT,
            env=os.environ.copy(),
            text=True,
        )
        self.assertIn("开发 · agent-bridge", text)
        self.assertIn("effective=", text)
