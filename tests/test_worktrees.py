"""Worktree root precedence, repo-grouped paths, and readable naming."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest

from agent_bridge import config, core
from agent_bridge.cli import build_parser
from agent_bridge.worktree import (
    main_repo_name,
    resolve_worktree_slug,
    sanitize_slug,
    slug_from_purpose,
)
from tests.helpers import IsolatedEnv
from tests.test_server import http_json
from agent_bridge.server import serve_in_thread
from tests.helpers import free_port


class WorktreesDirPrecedenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.home = self._tmpdir.name
        self.dispatch_home = os.path.join(self.home, "dispatch")
        os.makedirs(self.dispatch_home)
        self._old_env = dict(os.environ)
        os.environ["HOME"] = self.home
        os.environ.pop("AGENT_DISPATCH_WORKTREES_DIR", None)
        os.environ.pop("AGENT_DISPATCH_HOME", None)
        os.environ.pop("AGENT_BRIDGE_CONFIG", None)

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._old_env)
        self._tmpdir.cleanup()

    def test_default_is_home_worktrees(self) -> None:
        self.assertEqual(config.worktrees_dir(), os.path.abspath(os.path.join(self.home, "worktrees")))

    def test_dispatch_home_isolation_when_explicit(self) -> None:
        os.environ["AGENT_DISPATCH_HOME"] = self.dispatch_home
        self.assertEqual(
            config.worktrees_dir(),
            os.path.join(os.path.abspath(self.dispatch_home), "worktrees"),
        )

    def test_config_json_overrides_dispatch_home_isolation(self) -> None:
        custom = os.path.join(self.home, "from-config")
        os.environ["AGENT_DISPATCH_HOME"] = self.dispatch_home
        with open(config.config_path(), "w", encoding="utf-8") as fh:
            json.dump({"worktrees_dir": custom}, fh)
        self.assertEqual(config.worktrees_dir(), os.path.abspath(custom))

    def test_env_overrides_config_and_dispatch_home(self) -> None:
        custom_cfg = os.path.join(self.home, "from-config")
        custom_env = os.path.join(self.home, "from-env")
        os.environ["AGENT_DISPATCH_HOME"] = self.dispatch_home
        with open(config.config_path(), "w", encoding="utf-8") as fh:
            json.dump({"worktrees_dir": custom_cfg}, fh)
        os.environ["AGENT_DISPATCH_WORKTREES_DIR"] = custom_env
        self.assertEqual(config.worktrees_dir(), os.path.abspath(custom_env))

    def test_empty_env_and_config_are_ignored(self) -> None:
        os.environ["AGENT_DISPATCH_WORKTREES_DIR"] = "   "
        os.environ["AGENT_DISPATCH_HOME"] = self.dispatch_home
        with open(config.config_path(), "w", encoding="utf-8") as fh:
            json.dump({"worktrees_dir": ""}, fh)
        self.assertEqual(
            config.worktrees_dir(),
            os.path.join(os.path.abspath(self.dispatch_home), "worktrees"),
        )

    def test_write_config_default_and_public_config(self) -> None:
        os.environ["AGENT_DISPATCH_HOME"] = self.dispatch_home
        written = config.write_config()
        self.assertEqual(written.get("worktrees_dir"), "~/worktrees")
        public = config.public_config()
        self.assertEqual(public.get("worktrees_dir"), config.worktrees_dir())
        # After write_config, config.json worktrees_dir wins over dispatch-home isolation.
        self.assertEqual(config.worktrees_dir(), os.path.abspath(os.path.join(self.home, "worktrees")))


class SlugHelperTests(unittest.TestCase):
    def test_sanitize_replaces_slash_and_spaces(self) -> None:
        self.assertEqual(sanitize_slug("Demo User/42 Impl"), "demo-user-42-impl")
        self.assertEqual(sanitize_slug("  Foo__Bar  "), "foo__bar")
        self.assertEqual(sanitize_slug("a---b"), "a-b")

    def test_purpose_extracts_ticket_and_ascii_words(self) -> None:
        self.assertEqual(
            slug_from_purpose("实现 PROJ-42 cart checkout"),
            "proj-42-cart-checkout",
        )
        self.assertEqual(slug_from_purpose("仅中文说明"), "")

    def test_slug_priority(self) -> None:
        self.assertEqual(
            resolve_worktree_slug("t-1", worktree_name="42 Impl", branch="feat/other", purpose="ZZ-1 foo"),
            "42-impl",
        )
        self.assertEqual(
            resolve_worktree_slug("t-1", branch="user/feature/Cart-Fix", purpose="ZZ-1 foo"),
            "cart-fix",
        )
        self.assertEqual(
            resolve_worktree_slug("t-20261222-001", purpose="实现 PROJ-42 cart"),
            "proj-42-cart",
        )
        self.assertEqual(resolve_worktree_slug("t-20261222-001", purpose="仅中文"), "t-20261222-001")


class WorktreeLayoutTests(IsolatedEnv):
    def _dispatch(self, **kwargs):
        os.environ["MOCK_CODEX_MODE"] = "ok"
        payload = {
            "owner_bot": "owner-a",
            "repo": self.repo,
            "prompt": "worktree layout",
            "cli": "codex",
            "worktree": "new",
        }
        payload.update(kwargs)
        result = core.dispatch(**payload)
        self.wait_status(result["task_id"], {"done", "failed", "stopped"})
        return result

    def test_worktree_name_creates_repo_grouped_path(self) -> None:
        result = self._dispatch(worktree_name="42-impl")
        expected = os.path.join(config.worktrees_dir(), os.path.basename(self.repo), "42-impl")
        self.assertEqual(result["worktree_path"], expected)
        self.assertTrue(os.path.isdir(expected))
        task = core.status(result["task_id"])
        self.assertEqual(task["branch"], "agent/42-impl")
        self.assertEqual(task["worktree_path"], expected)

    def test_purpose_ticket_slug(self) -> None:
        result = self._dispatch(purpose="Implement PROJ-42 cart checkout")
        slug = "implement-proj-42-cart-checkout"
        expected = os.path.join(config.worktrees_dir(), os.path.basename(self.repo), slug)
        self.assertEqual(result["worktree_path"], expected)
        self.assertEqual(core.status(result["task_id"])["branch"], f"agent/{slug}")

    def test_sanitizes_worktree_name_slash_and_spaces(self) -> None:
        result = self._dispatch(worktree_name="Demo User/42 Impl")
        expected = os.path.join(config.worktrees_dir(), os.path.basename(self.repo), "demo-user-42-impl")
        self.assertEqual(result["worktree_path"], expected)
        self.assertTrue(os.path.isdir(expected))

    def test_collision_appends_numeric_suffix(self) -> None:
        first = self._dispatch(worktree_name="same-slug")
        second = self._dispatch(worktree_name="same-slug")
        repo_name = os.path.basename(self.repo)
        self.assertEqual(
            first["worktree_path"],
            os.path.join(config.worktrees_dir(), repo_name, "same-slug"),
        )
        self.assertEqual(
            second["worktree_path"],
            os.path.join(config.worktrees_dir(), repo_name, "same-slug-2"),
        )
        self.assertEqual(core.status(second["task_id"])["branch"], "agent/same-slug-2")

    def test_repo_name_from_main_repo_when_repo_is_worktree(self) -> None:
        named_root = os.path.join(self.home, "demo-webapp")
        os.makedirs(named_root)
        self._git_init(named_root)
        existing = os.path.join(self.home, "existing-wt")
        subprocess.run(
            ["git", "-C", named_root, "worktree", "add", "-b", "reuse-me", existing, "HEAD"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.assertEqual(main_repo_name(existing), "demo-webapp")
        result = self._dispatch(repo=existing, worktree_name="42-impl")
        expected = os.path.join(config.worktrees_dir(), "demo-webapp", "42-impl")
        self.assertEqual(result["worktree_path"], expected)
        self.assertNotIn("existing-wt", result["worktree_path"])

    def test_worktree_none_reuses_existing_directory(self) -> None:
        existing = os.path.join(self.home, "reuse-wt")
        subprocess.run(
            ["git", "-C", self.repo, "worktree", "add", "-b", "reuse-branch", existing, "HEAD"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        os.environ["MOCK_CODEX_MODE"] = "ok"
        result = core.dispatch(
            owner_bot="owner-a",
            repo=existing,
            prompt="reuse",
            cli="codex",
            worktree="none",
        )
        self.wait_status(result["task_id"], {"done", "failed", "stopped"})
        self.assertEqual(os.path.realpath(result["worktree_path"]), os.path.realpath(existing))
        grouped = os.path.join(config.worktrees_dir(), os.path.basename(self.repo))
        self.assertFalse(os.path.isdir(os.path.join(grouped, result["task_id"])))

    def test_cli_accepts_worktree_name(self) -> None:
        args = build_parser().parse_args(
            [
                "dispatch",
                "--owner-bot",
                "owner-a",
                "--repo",
                self.repo,
                "--prompt",
                "x",
                "--worktree-name",
                "42-impl",
                "--branch",
                "feat/custom",
            ]
        )
        self.assertEqual(args.worktree_name, "42-impl")
        self.assertEqual(args.branch, "feat/custom")


class WorktreeHttpTests(IsolatedEnv):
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

    def test_post_tasks_accepts_worktree_name(self) -> None:
        os.environ["MOCK_CODEX_MODE"] = "ok"
        created = http_json(
            "POST",
            self.base + "/tasks",
            {
                "owner_bot": "owner-a",
                "repo": self.repo,
                "prompt": "named worktree",
                "cli": "codex",
                "worktree": "new",
                "worktree_name": "http-slug",
            },
        )
        self.wait_status(created["task_id"], {"done", "failed", "stopped"})
        expected = os.path.join(config.worktrees_dir(), os.path.basename(self.repo), "http-slug")
        self.assertEqual(created["worktree_path"], expected)
        self.assertTrue(os.path.isdir(expected))
