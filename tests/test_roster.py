"""Roster hot-reload, enrichment, performance fields, HTTP API, office page, and CLI."""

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
from agent_bridge.errors import BridgeError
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


SAMPLE_PERFORMANCE_META = {
    "updated_at": "2026-12-24T15:22:30+08:00",
    "cycle": "2026-12-24 初评",
    "philosophy": "以提升能力、沉淀最佳实践为目的，而非惩罚",
}

SAMPLE_ROSTER = {
    "version": 1,
    "section_id": "demo-office",
    "next_index": 7,
    "bots": [
        {
            "code": "01",
            "agent_id": None,
            "name": "01 · Frontend Bot",
            "status": "active",
            "project": "demo-webapp UI",
            "bridge_project": "P-1",
            "bridge_task": "T-1",
            "repo": "demo-webapp",
            "feishu_url": None,
            "created_at": "2026-12-24T14:10:22+08:00",
            "archived_at": None,
        },
        {
            "code": "02",
            "agent_id": None,
            "name": "02 · Backend Bot",
            "status": "active",
            "project": "demo-webapp API",
            "bridge_project": "P-1",
            "bridge_task": None,
            "repo": "demo-webapp",
            "feishu_url": "https://example.com/webhooks/backend-bot",
            "created_at": "2026-12-24T14:11:00+08:00",
            "archived_at": None,
        },
        {
            "code": "03",
            "agent_id": None,
            "name": "03 · Review Bot",
            "status": "idle",
            "project": "code review queue",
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
            "name": "04 · QA Bot",
            "status": "idle",
            "project": "regression suite",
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
            "name": "05 · Docs Bot",
            "status": "idle",
            "project": "docs refresh",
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
            "name": "99 · Legacy Bot",
            "status": "archived",
            "project": "archived demo",
            "bridge_project": None,
            "bridge_task": None,
            "repo": None,
            "feishu_url": None,
            "created_at": "2026-01-01T00:00:00+08:00",
            "archived_at": "2026-12-01T00:00:00+08:00",
        },
    ],
}

SAMPLE_ROSTER_WITH_PERF = {
    "version": 1,
    "section_id": "demo-office",
    "next_index": 5,
    "performance_meta": dict(SAMPLE_PERFORMANCE_META),
    "bots": [
        {
            "code": "01",
            "agent_id": None,
            "name": "01 · Frontend Bot",
            "status": "active",
            "project": "demo-webapp UI",
            "bridge_project": "P-1",
            "bridge_task": "T-1",
            "repo": "demo-webapp",
            "feishu_url": None,
            "created_at": "2026-12-24T14:10:22+08:00",
            "archived_at": None,
            "performance": {
                "score": 93,
                "rank": 1,
                "grade": "S",
                "strengths": ["交付节奏稳定", "主动沉淀可复用组件"],
                "weaknesses": ["跨仓协作说明可再精简"],
                "growth_tip": "把本周 UI 复盘写成一份短 checklist，方便同伴复用。",
                "updated_at": "2026-12-24T15:22:30+08:00",
            },
        },
        {
            "code": "02",
            "agent_id": None,
            "name": "02 · Backend Bot",
            "status": "active",
            "project": "demo-webapp API",
            "bridge_project": "P-1",
            "bridge_task": None,
            "repo": "demo-webapp",
            "feishu_url": None,
            "created_at": "2026-12-24T14:11:00+08:00",
            "archived_at": None,
            "performance": {
                "score": 86,
                "rank": 2,
                "grade": "A",
                "strengths": ["接口边界清晰", "错误码可读"],
                "weaknesses": ["长任务可加更多进度心跳"],
                "growth_tip": "给慢查询补一条观测指标，下周一起复盘。",
                "updated_at": "2026-12-24T15:22:30+08:00",
            },
        },
        {
            "code": "03",
            "agent_id": None,
            "name": "03 · Review Bot",
            "status": "idle",
            "project": "code review queue",
            "bridge_project": None,
            "bridge_task": None,
            "repo": None,
            "feishu_url": None,
            "created_at": "2026-12-24T14:12:00+08:00",
            "archived_at": None,
            "performance": {
                "score": 78,
                "rank": 3,
                "grade": "B+",
                "strengths": ["评审反馈具体"],
                "weaknesses": ["可更早给出通过标准"],
                "growth_tip": "试着在开审前贴一份「完成定义」模板。",
                "updated_at": "2026-12-24T15:22:30+08:00",
            },
        },
        {
            "code": "04",
            "agent_id": None,
            "name": "04 · QA Bot",
            "status": "idle",
            "project": "regression suite",
            "bridge_project": None,
            "bridge_task": None,
            "repo": None,
            "feishu_url": None,
            "created_at": "2026-12-24T14:13:00+08:00",
            "archived_at": None,
            # intentionally unrated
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
        projects.create_project({"name": "Demo Webapp", "owner": "demo", "status": "active"})
        work_tasks.create_work_task({"title": "Polish pixel office", "project_id": "P-1", "status": "in_progress"})
        db.insert_task(
            {
                "task_id": "A-run-1",
                "owner_bot": "01 · Frontend Bot",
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
                "owner_bot": "03 · Review Bot",
                "cli": "codex",
                "repo_path": self.repo,
                "status": "waiting_input",
                "purpose": "need approve",
            }
        )
        db.insert_task(
            {
                "task_id": "A-done-1",
                "owner_bot": "04 · QA Bot",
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
        self.assertIsNone(payload["performance_meta"])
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
        self.assertIsNone(saved.get("performance_meta"))
        for bot in saved["bots"]:
            self.assertIsNone(bot.get("performance"))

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
        self.assertIsNone(by_code["01"]["performance"])

        default = roster.get_roster(include_archived=False)
        codes = {b["code"] for b in default["bots"]}
        self.assertNotIn("99", codes)
        self.assertIn("01", codes)
        self.assertIsNone(default["performance_meta"])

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

    def test_performance_meta_and_rated_bots_round_trip(self) -> None:
        result = roster.write_roster(SAMPLE_ROSTER_WITH_PERF)
        path = result["path"]
        mode = stat.S_IMODE(os.stat(path).st_mode)
        self.assertEqual(mode, 0o600)

        with open(path, "r", encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual(saved["performance_meta"]["cycle"], "2026-12-24 初评")
        self.assertEqual(
            saved["performance_meta"]["philosophy"],
            "以提升能力、沉淀最佳实践为目的，而非惩罚",
        )
        by_code = {b["code"]: b for b in saved["bots"]}
        self.assertEqual(by_code["01"]["performance"]["grade"], "S")
        self.assertEqual(by_code["01"]["performance"]["score"], 93)
        self.assertEqual(by_code["01"]["performance"]["rank"], 1)
        self.assertEqual(by_code["01"]["performance"]["strengths"][0], "交付节奏稳定")
        self.assertEqual(by_code["02"]["performance"]["grade"], "A")
        self.assertEqual(by_code["03"]["performance"]["grade"], "B+")
        self.assertIsNone(by_code["04"]["performance"])

        roster.reset_cache()
        payload = roster.get_roster()
        self.assertEqual(payload["performance_meta"]["cycle"], "2026-12-24 初评")
        got = {b["code"]: b for b in payload["bots"]}
        self.assertEqual(got["01"]["performance"]["rank"], 1)
        self.assertTrue(got["01"]["performance"]["growth_tip"].startswith("把本周"))
        self.assertEqual(got["02"]["performance"]["score"], 86)
        self.assertEqual(got["03"]["performance"]["weaknesses"][0], "可更早给出通过标准")
        self.assertIsNone(got["04"]["performance"])

    def test_legacy_roster_without_performance_stays_compatible(self) -> None:
        legacy = {
            "version": 1,
            "section_id": "legacy-demo",
            "next_index": 2,
            "bots": [
                {
                    "code": "01",
                    "name": "01 · Frontend Bot",
                    "status": "active",
                }
            ],
        }
        self._write_roster(legacy)
        payload = roster.get_roster()
        self.assertIsNone(payload["performance_meta"])
        self.assertEqual(len(payload["bots"]), 1)
        self.assertIsNone(payload["bots"][0]["performance"])

        # Re-save through API validator keeps nulls explicit.
        written = roster.write_roster(legacy)
        self.assertIsNone(written["roster"]["performance_meta"])
        self.assertIsNone(written["roster"]["bots"][0]["performance"])

    def test_performance_validation_rejects_bad_types(self) -> None:
        bad_meta = dict(SAMPLE_ROSTER)
        bad_meta["performance_meta"] = "not-an-object"
        with self.assertRaises(BridgeError):
            roster.validate_roster(bad_meta)

        bad_perf = dict(SAMPLE_ROSTER)
        bad_perf["bots"] = [
            {
                "code": "01",
                "name": "01 · Frontend Bot",
                "status": "active",
                "performance": {"score": "high", "rank": 1, "grade": "S"},
            }
        ]
        with self.assertRaises(BridgeError):
            roster.validate_roster(bad_perf)

        bad_list = dict(SAMPLE_ROSTER)
        bad_list["bots"] = [
            {
                "code": "01",
                "name": "01 · Frontend Bot",
                "status": "active",
                "performance": {"score": 90, "rank": 1, "grade": "S", "strengths": "ok"},
            }
        ]
        with self.assertRaises(BridgeError):
            roster.validate_roster(bad_list)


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
        self.assertIsNone(empty["performance_meta"])

        put = http_json("PUT", self.base + "/roster", SAMPLE_ROSTER)
        self.assertTrue(put["ok"])
        self.assertEqual(len(put["bots"]), 6)
        self.assertIsNone(put["performance_meta"])

        listed = http_json("GET", self.base + "/roster")
        codes = {b["code"] for b in listed["bots"]}
        self.assertNotIn("99", codes)
        self.assertEqual(len(listed["bots"]), 5)
        self.assertIsNone(listed["performance_meta"])
        for bot in listed["bots"]:
            self.assertIsNone(bot["performance"])

        with_arch = http_json("GET", self.base + "/roster?include_archived=1")
        self.assertEqual(len(with_arch["bots"]), 6)

        post = http_json("POST", self.base + "/roster", SAMPLE_ROSTER)
        self.assertTrue(post["ok"])

        status, html = http_text(self.base + "/office")
        self.assertEqual(status, 200)
        self.assertIn("像素办公室", html)
        self.assertIn("工位办公区", html)
        self.assertIn("休息区", html)
        self.assertIn("成长荣誉榜", html)
        self.assertIn("成长档案", html)
        self.assertIn("/roster", html)

        status, dash = http_text(self.base + "/")
        self.assertEqual(status, 200)
        self.assertIn("/office", dash)

    def test_put_get_preserves_performance_fields(self) -> None:
        put = http_json("PUT", self.base + "/roster", SAMPLE_ROSTER_WITH_PERF)
        self.assertTrue(put["ok"])
        self.assertEqual(put["performance_meta"]["cycle"], "2026-12-24 初评")
        by_code = {b["code"]: b for b in put["bots"]}
        self.assertEqual(by_code["01"]["performance"]["grade"], "S")
        self.assertIsNone(by_code["04"]["performance"])

        listed = http_json("GET", self.base + "/roster")
        self.assertEqual(listed["performance_meta"]["philosophy"], SAMPLE_PERFORMANCE_META["philosophy"])
        got = {b["code"]: b for b in listed["bots"]}
        self.assertEqual(got["01"]["performance"]["score"], 93)
        self.assertEqual(got["02"]["performance"]["rank"], 2)
        self.assertEqual(got["03"]["performance"]["grade"], "B+")
        self.assertIsNone(got["04"]["performance"])

        # POST alias also preserves.
        post = http_json("POST", self.base + "/roster", SAMPLE_ROSTER_WITH_PERF)
        self.assertEqual(post["performance_meta"]["updated_at"], SAMPLE_PERFORMANCE_META["updated_at"])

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
        self.assertIsNone(payload["performance_meta"])

        text = subprocess.check_output(
            [sys.executable, "-m", "agent_bridge", "roster", "show"],
            cwd=ROOT,
            env=os.environ.copy(),
            text=True,
        )
        self.assertIn("01 · Frontend Bot", text)
        self.assertIn("effective=", text)

    def test_cli_sync_performance_roster(self) -> None:
        src = os.path.join(self.home, "seed-perf-roster.json")
        with open(src, "w", encoding="utf-8") as fh:
            json.dump(SAMPLE_ROSTER_WITH_PERF, fh)
        self.assertEqual(cli_main(["roster", "sync", "--file", src]), 0)
        show = subprocess.check_output(
            [sys.executable, "-m", "agent_bridge", "roster", "show", "--json"],
            cwd=ROOT,
            env=os.environ.copy(),
            text=True,
        )
        payload = json.loads(show)
        self.assertEqual(payload["performance_meta"]["cycle"], "2026-12-24 初评")
        rated = next(b for b in payload["bots"] if b["code"] == "01")
        unrated = next(b for b in payload["bots"] if b["code"] == "04")
        self.assertEqual(rated["performance"]["grade"], "S")
        self.assertIsNone(unrated["performance"])
