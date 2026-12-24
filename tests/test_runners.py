"""Mock Codex / Grok / Claude dispatch, approval, resume, and stop."""

from __future__ import annotations

import io
import json
import os
import signal
import sys
import time
import unittest
from contextlib import redirect_stdout

from agent_bridge import config, core, db, tmux
from agent_bridge.cli import build_parser, main
from agent_bridge.errors import BridgeError
from agent_bridge.runners.common import JsonlProcess
from tests.helpers import IsolatedEnv


def _noop_log(msg: str) -> None:  # noqa: ARG001
    return None


class RunnerTests(IsolatedEnv):
    def test_codex_dispatch_and_resume(self):
        os.environ["MOCK_CODEX_MODE"] = "ok"
        result = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="hello codex",
            cli="codex",
            worktree="none",
        )
        task_id = result["task_id"]
        task = self.wait_status(task_id, "done")
        self.assertTrue(task["session_id"])
        self.assertEqual(task["cli"], "codex")
        self.assertEqual(task["model"], "gpt-6.3-astra")
        session_id = task["session_id"]
        resumed = core.resume(task_id=task_id, prompt="continue")
        self.assertEqual(resumed["turn_no"], 2)
        task = self.wait_status(task_id, "done")
        self.assertEqual(task["session_id"], session_id)
        self.assertEqual(task["turn_no"], 2)

    def test_codex_approval_round_trip(self):
        os.environ["MOCK_CODEX_MODE"] = "approval"
        result = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="need approval",
            cli="codex",
            worktree="none",
        )
        task_id = result["task_id"]
        self.wait_status(task_id, "waiting_input")
        pending = core.pending_summary(task_id)
        self.assertEqual(pending["method"], "item/commandExecution/requestApproval")
        reply = core.reply(task_id, "approve")
        self.assertTrue(reply["ok"])
        task = self.wait_status(task_id, "done")
        self.assertEqual(task["status"], "done")

    def test_codex_question_round_trip(self):
        os.environ["MOCK_CODEX_MODE"] = "question"
        result = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="need answer",
            cli="codex",
            worktree="none",
        )
        task_id = result["task_id"]
        self.wait_status(task_id, "waiting_input")
        core.reply(task_id, "answer", answer="yes")
        self.wait_status(task_id, "done")

    def test_grok_permission_and_resume(self):
        os.environ["MOCK_GROK_MODE"] = "permission"
        result = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="need permission",
            cli="grok",
            worktree="none",
        )
        task_id = result["task_id"]
        self.wait_status(task_id, "waiting_input")
        core.reply(task_id, "approve")
        task = self.wait_status(task_id, "done")
        session_id = task["session_id"]
        self.assertTrue(session_id)
        os.environ["MOCK_GROK_MODE"] = "ok"
        core.resume(task_id=task_id, prompt="continue grok")
        task = self.wait_status(task_id, "done")
        self.assertEqual(task["session_id"], session_id)
        self.assertEqual(task["turn_no"], 2)
        self.assertEqual(task["model"], "grok-4.7")

    def test_claude_dispatch_and_resume(self):
        result = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="hello claude",
            cli="claude",
            worktree="none",
        )
        task_id = result["task_id"]
        task = self.wait_status(task_id, "done")
        self.assertTrue(task["session_id"])
        session_id = task["session_id"]
        core.resume(task_id=task_id, prompt="continue claude")
        task = self.wait_status(task_id, "done")
        self.assertEqual(task["session_id"], session_id)
        self.assertEqual(task["turn_no"], 2)

    def test_stop_cleanup(self):
        os.environ["MOCK_CODEX_MODE"] = "hang"
        result = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="hang",
            cli="codex",
            worktree="none",
        )
        task_id = result["task_id"]
        self.wait_status(task_id, {"running", "registered"})
        time.sleep(0.4)
        stopped = core.stop(task_id)
        self.assertEqual(stopped["status"], "stopped")
        self.assertNotEqual(tmux.window_state(task_id), "alive")
        task = db.get_task(task_id)
        self.assertEqual(task["status"], "stopped")

    def test_reply_rejected_when_not_waiting(self):
        os.environ["MOCK_CODEX_MODE"] = "ok"
        result = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="hello",
            cli="codex",
            worktree="none",
        )
        self.wait_status(result["task_id"], "done")
        with self.assertRaises(BridgeError) as ctx:
            core.reply(result["task_id"], "approve")
        self.assertEqual(ctx.exception.exit_code, 8)

    def test_resume_rejected_while_running(self):
        os.environ["MOCK_CODEX_MODE"] = "hang"
        result = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="hang",
            cli="codex",
            worktree="none",
        )
        self.wait_status(result["task_id"], {"running", "registered"})
        time.sleep(0.3)
        with self.assertRaises(BridgeError) as ctx:
            core.resume(task_id=result["task_id"], prompt="nope")
        self.assertEqual(ctx.exception.exit_code, 6)
        core.stop(result["task_id"], force=True)

    def test_lost_when_window_disappears(self):
        os.environ["MOCK_CODEX_MODE"] = "hang"
        result = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="hang",
            cli="codex",
            worktree="none",
        )
        task_id = result["task_id"]
        self.wait_status(task_id, {"running", "registered"})
        tmux.kill_window(task_id)
        time.sleep(0.8)
        db.update_task(task_id, {"status": "running"})
        # Force updated_at into the past so the 5s grace window has elapsed.
        import sqlite3
        from agent_bridge import config

        con = sqlite3.connect(config.db_path())
        con.execute(
            "UPDATE tasks SET status='running', updated_at=datetime('now','localtime','-10 seconds') WHERE task_id=?",
            (task_id,),
        )
        con.commit()
        con.close()
        marked = core.reconcile_lost()
        self.assertIn(task_id, marked)
        self.assertEqual(db.get_task(task_id)["status"], "lost")

    def test_bypass_allowed_with_worktree_none(self):
        result = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="x",
            cli="codex",
            worktree="none",
            permission="bypass",
            dry_run=True,
        )
        self.assertTrue(result["ok"])
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["approval_policy"], "never")
        task = db.get_task(result["task_id"])
        self.assertEqual(task["permission"], "bypass")
        self.assertEqual(os.path.realpath(task["worktree_path"]), os.path.realpath(self.repo))

    def test_bypass_allowed_with_worktree_new(self):
        result = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="x",
            cli="codex",
            worktree="new",
            permission="bypass",
            dry_run=True,
        )
        self.assertTrue(result["ok"])
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["approval_policy"], "never")
        task = db.get_task(result["task_id"])
        self.assertEqual(task["permission"], "bypass")
        self.assertNotEqual(os.path.realpath(task["worktree_path"]), os.path.realpath(self.repo))

    def test_bypass_rejects_invalid_worktree_mode(self):
        with self.assertRaises(BridgeError) as ctx:
            core.dispatch(
                owner_bot="owner-a",
                repo=self.repo,
                prompt="x",
                cli="codex",
                worktree="reuse",
                permission="bypass",
                dry_run=True,
            )
        self.assertEqual(ctx.exception.error, "bad_args")
        self.assertIn("worktree must be new|none", ctx.exception.message)

    def test_invalid_permission_rejected(self):
        with self.assertRaises(BridgeError) as ctx:
            core.dispatch(
                owner_bot="owner-a",
                repo=self.repo,
                prompt="x",
                cli="codex",
                worktree="none",
                permission="full",
                dry_run=True,
            )
        self.assertEqual(ctx.exception.error, "bad_args")
        self.assertIn("permission must be default|bypass", ctx.exception.message)

    def _codex_rpc_argv(self, turn: int = 1, session_id: str = "") -> tuple:
        prompt = os.path.join(self.home, f"turn{turn}.prompt.txt")
        raw = os.path.join(self.home, f"turn{turn}.raw.jsonl")
        last = os.path.join(self.home, f"turn{turn}.last.txt")
        with open(prompt, "w", encoding="utf-8") as fh:
            fh.write("hello codex rpc")
        argv = [
            "--db",
            config.db_path(),
            "--home",
            self.dispatch_home,
            "--task",
            "t-codex-rpc",
            "--turn",
            str(turn),
            "--prompt-file",
            prompt,
            "--cwd",
            self.repo,
            "--raw",
            raw,
            "--last",
            last,
            "--session-id",
            session_id,
        ]
        return argv, raw

    def _run_codex_rpc(self, turn: int = 1, session_id: str = "") -> tuple:
        from agent_bridge.runners import codex_rpc

        argv, raw = self._codex_rpc_argv(turn=turn, session_id=session_id)
        previous = {
            sig: signal.getsignal(sig)
            for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
        }
        try:
            rc = codex_rpc.main(argv)
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
        return rc, raw

    def test_codex_rpc_unsubscribes_and_shuts_down_cleanly(self):
        log_path = os.path.join(self.home, "codex-methods.log")
        pidfile = os.path.join(self.home, "codex.pid")
        os.environ["MOCK_CODEX_MODE"] = "ok"
        os.environ["MOCK_CODEX_LOG"] = log_path
        os.environ["MOCK_CODEX_PIDFILE"] = pidfile
        rc, raw = self._run_codex_rpc()
        self.assertEqual(rc, 0)
        with open(log_path, "r", encoding="utf-8") as fh:
            events = [line.strip() for line in fh if line.strip()]
        self.assertIn("thread/unsubscribe", events)
        self.assertIn("shutdown:eof", events)
        with open(raw, "r", encoding="utf-8") as fh:
            raw_text = fh.read()
        self.assertIn("turn/completed", raw_text)
        with open(pidfile, encoding="utf-8") as fh:
            pid = int(fh.read().strip())
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        writers = os.path.join(self.dispatch_home, "mock-codex-writers")
        leftover = []
        if os.path.isdir(writers):
            leftover = [name for name in os.listdir(writers) if name.endswith(".lock")]
        self.assertEqual(leftover, [])

    def test_codex_rpc_unsubscribe_method_not_found_does_not_fail_turn(self):
        log_path = os.path.join(self.home, "codex-methods.log")
        os.environ["MOCK_CODEX_MODE"] = "unsubscribe_error"
        os.environ["MOCK_CODEX_LOG"] = log_path
        rc, raw = self._run_codex_rpc()
        self.assertEqual(rc, 0)
        with open(log_path, "r", encoding="utf-8") as fh:
            events = [line.strip() for line in fh if line.strip()]
        self.assertIn("thread/unsubscribe", events)
        self.assertIn("shutdown:eof", events)
        with open(raw, "r", encoding="utf-8") as fh:
            raw_text = fh.read()
        self.assertIn("turn/completed", raw_text)
        self.assertIn("Method not found", raw_text)
        self.assertTrue(os.path.isfile(os.path.join(self.home, "turn1.last.txt")))

    def test_codex_resume_after_graceful_shutdown_releases_writer(self):
        os.environ["MOCK_CODEX_MODE"] = "ok"
        result = core.dispatch(
            owner_bot="owner-a",
            repo=self.repo,
            prompt="hello codex",
            cli="codex",
            worktree="none",
        )
        task_id = result["task_id"]
        task = self.wait_status(task_id, "done")
        writers = os.path.join(self.dispatch_home, "mock-codex-writers")
        leftover = []
        if os.path.isdir(writers):
            leftover = [name for name in os.listdir(writers) if name.endswith(".lock")]
        self.assertEqual(leftover, [])
        core.resume(task_id=task_id, prompt="continue")
        task = self.wait_status(task_id, "done")
        self.assertEqual(task["turn_no"], 2)
        self.assertEqual(task["status"], "done")


class BypassPermissionCliTests(IsolatedEnv):
    def test_dispatch_cli_allows_bypass_with_worktree_none(self):
        args = build_parser().parse_args(
            [
                "dispatch",
                "--owner-bot",
                "owner-a",
                "--repo",
                self.repo,
                "--prompt",
                "cli bypass none",
                "--cli",
                "codex",
                "--worktree",
                "none",
                "--permission",
                "bypass",
                "--dry-run",
            ]
        )
        self.assertEqual(args.worktree, "none")
        self.assertEqual(args.permission, "bypass")

        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(
                [
                    "dispatch",
                    "--owner-bot",
                    "owner-a",
                    "--repo",
                    self.repo,
                    "--prompt",
                    "cli bypass none",
                    "--cli",
                    "codex",
                    "--worktree",
                    "none",
                    "--permission",
                    "bypass",
                    "--dry-run",
                ]
            )
        self.assertEqual(code, 0, buf.getvalue())
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["dry_run"])
        self.assertEqual(payload["approval_policy"], "never")
        task = db.get_task(payload["task_id"])
        self.assertEqual(task["permission"], "bypass")

    def test_task_dispatch_cli_allows_bypass_with_worktree_none(self):
        from agent_bridge import work_tasks

        created = work_tasks.create_work_task({"title": "bypass reuse"})
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(
                [
                    "task",
                    "dispatch",
                    created["task_id"],
                    "--owner-bot",
                    "owner-a",
                    "--repo",
                    self.repo,
                    "--prompt",
                    "task bypass none",
                    "--cli",
                    "codex",
                    "--worktree",
                    "none",
                    "--permission",
                    "bypass",
                    "--dry-run",
                ]
            )
        self.assertEqual(code, 0, buf.getvalue())
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["dry_run"])
        self.assertEqual(payload["approval_policy"], "never")


class JsonlProcessCloseTests(unittest.TestCase):
    def test_close_lets_eof_child_exit_without_sigterm(self):
        child = JsonlProcess(
            [sys.executable, "-c", "import sys; sys.stdin.read()"],
            os.getcwd(),
            _noop_log,
        )
        terminate_calls = {"n": 0}
        original = child.proc.terminate

        def wrapped_terminate():
            terminate_calls["n"] += 1
            return original()

        child.proc.terminate = wrapped_terminate  # type: ignore[method-assign]
        child.close()
        self.assertEqual(terminate_calls["n"], 0)
        self.assertEqual(child.proc.returncode, 0)
        child.close()
        self.assertEqual(child.proc.returncode, 0)

    def test_close_terminates_unresponsive_child(self):
        child = JsonlProcess(
            [sys.executable, "-c", "import time\nwhile True:\n    time.sleep(0.2)\n"],
            os.getcwd(),
            _noop_log,
        )
        started = time.time()
        child.close()
        self.assertIsNotNone(child.poll())
        self.assertEqual(child.proc.returncode, -signal.SIGTERM)
        self.assertGreaterEqual(time.time() - started, 1.5)

    def test_close_kills_sigterm_ignoring_child(self):
        script = (
            "import signal, time\n"
            "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
            "while True:\n"
            "    time.sleep(0.2)\n"
        )
        child = JsonlProcess(
            [sys.executable, "-c", script],
            os.getcwd(),
            _noop_log,
        )
        child.close()
        self.assertIsNotNone(child.poll())
        self.assertEqual(child.proc.returncode, -signal.SIGKILL)

    def test_close_safe_when_already_exited(self):
        child = JsonlProcess(
            [sys.executable, "-c", "pass"],
            os.getcwd(),
            _noop_log,
        )
        deadline = time.time() + 2
        while child.poll() is None and time.time() < deadline:
            time.sleep(0.05)
        self.assertIsNotNone(child.poll())
        child.close()
        child.close()
        self.assertEqual(child.proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
