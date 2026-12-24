"""Local repository scanning, grouping, worktree aggregation, and safe removal."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
import urllib.error
import urllib.request

from agent_bridge import config, db, repos
from agent_bridge.cli import build_parser, main
from agent_bridge.errors import BridgeError
from agent_bridge.server import serve_in_thread
from tests.helpers import IsolatedEnv, free_port
from tests.test_server import http_json


def _git(cwd: str, *args: str) -> None:
    subprocess.run(
        ["git", "-C", cwd, *args],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _init_repo(path: str, message: str = "init") -> None:
    os.makedirs(path, exist_ok=True)
    subprocess.run(["git", "init"], cwd=path, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _git(path, "config", "user.email", "dev@example.com")
    _git(path, "config", "user.name", "dev")
    readme = os.path.join(path, "README.md")
    with open(readme, "w", encoding="utf-8") as fh:
        fh.write(message + "\n")
    _git(path, "add", "README.md")
    _git(path, "commit", "-m", message)


class RepoRootsConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.home = self._tmpdir.name
        self.dispatch_home = os.path.join(self.home, "dispatch")
        os.makedirs(self.dispatch_home)
        self._old_env = dict(os.environ)
        os.environ["HOME"] = self.home
        os.environ["AGENT_DISPATCH_HOME"] = self.dispatch_home
        os.environ.pop("AGENT_DISPATCH_REPO_ROOTS", None)
        os.environ.pop("AGENT_BRIDGE_CONFIG", None)

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._old_env)
        self._tmpdir.cleanup()

    def test_default_repo_roots_and_depth(self) -> None:
        self.assertEqual(
            config.repo_roots(),
            [
                os.path.abspath(os.path.join(self.home, "project")),
                os.path.abspath(os.path.join(self.home, "dev")),
            ],
        )
        self.assertEqual(config.repo_scan_depth(), 3)
        public = config.public_config()
        self.assertEqual(public["repo_roots"], config.repo_roots())
        self.assertEqual(public["repo_scan_depth"], 3)

    def test_config_json_overrides_defaults(self) -> None:
        custom = os.path.join(self.home, "src")
        with open(config.config_path(), "w", encoding="utf-8") as fh:
            json.dump({"repo_roots": [custom], "repo_scan_depth": 2}, fh)
        self.assertEqual(config.repo_roots(), [os.path.abspath(custom)])
        self.assertEqual(config.repo_scan_depth(), 2)

    def test_env_colon_separated_overrides_config(self) -> None:
        cfg_root = os.path.join(self.home, "from-config")
        env_a = os.path.join(self.home, "from-env-a")
        env_b = os.path.join(self.home, "from-env-b")
        with open(config.config_path(), "w", encoding="utf-8") as fh:
            json.dump({"repo_roots": [cfg_root]}, fh)
        os.environ["AGENT_DISPATCH_REPO_ROOTS"] = env_a + ":" + env_b
        self.assertEqual(config.repo_roots(), [os.path.abspath(env_a), os.path.abspath(env_b)])

    def test_write_config_includes_repo_scan_defaults(self) -> None:
        written = config.write_config()
        self.assertEqual(written.get("repo_roots"), ["~/project", "~/dev"])
        self.assertEqual(written.get("repo_scan_depth"), 3)


class RepoScanTests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        repos.invalidate_cache()
        self.engine = os.path.join(self.repo_scan_root, "engine")
        self.person = os.path.join(self.repo_scan_root, "person")
        os.makedirs(self.engine)
        os.makedirs(self.person)
        self.alpha = os.path.join(self.engine, "alpha")
        self.beta = os.path.join(self.engine, "beta")
        self.solo = os.path.join(self.repo_scan_root, "solo")
        _init_repo(self.alpha, "alpha init")
        _init_repo(self.beta, "beta init")
        _init_repo(self.solo, "solo init")
        nested = os.path.join(self.alpha, "vendor", "nested")
        os.makedirs(os.path.join(self.alpha, "node_modules", "pkg"), exist_ok=True)
        _init_repo(nested, "nested")
        skipped = os.path.join(self.engine, "node_modules", "hidden")
        _init_repo(skipped, "hidden")

    def test_discovers_primary_repos_and_groups(self) -> None:
        found = repos.discover_primary_repos()
        paths = {item["path"] for item in found}
        self.assertIn(os.path.realpath(self.alpha), paths)
        self.assertIn(os.path.realpath(self.beta), paths)
        self.assertIn(os.path.realpath(self.solo), paths)
        self.assertNotIn(os.path.realpath(os.path.join(self.alpha, "vendor", "nested")), paths)
        self.assertNotIn(
            os.path.realpath(os.path.join(self.engine, "node_modules", "hidden")),
            paths,
        )
        by_name = {item["name"]: item for item in found}
        self.assertEqual(by_name["alpha"]["group"], "engine")
        self.assertEqual(by_name["beta"]["group"], "engine")
        self.assertEqual(by_name["solo"]["group"], os.path.basename(self.repo_scan_root))

    def test_scan_depth_limits_discovery(self) -> None:
        deep = os.path.join(self.repo_scan_root, "a", "b", "c", "deep-repo")
        _init_repo(deep, "deep")
        shallow = repos.discover_primary_repos(depth=2)
        deep_paths = {item["path"] for item in shallow}
        self.assertNotIn(os.path.realpath(deep), deep_paths)
        full = repos.discover_primary_repos(depth=4)
        self.assertIn(os.path.realpath(deep), {item["path"] for item in full})

    def test_list_repos_includes_git_metadata_and_dirty_counts(self) -> None:
        dirty_file = os.path.join(self.alpha, "scratch.txt")
        with open(dirty_file, "w", encoding="utf-8") as fh:
            fh.write("dirty\n")
        payload = repos.list_repos(refresh=True)
        self.assertTrue(payload["ok"])
        alpha = next(item for item in payload["repos"] if item["name"] == "alpha")
        self.assertEqual(alpha["group"], "engine")
        self.assertTrue(alpha["branch"])
        self.assertTrue(alpha["head_sha"])
        self.assertEqual(alpha["last_commit_subject"], "alpha init")
        self.assertGreaterEqual(alpha["dirty_count"], 1)
        self.assertGreaterEqual(alpha["untracked"], 1)
        self.assertEqual(alpha["ahead"], 0)
        self.assertEqual(alpha["behind"], 0)
        self.assertGreaterEqual(alpha["worktree_count"], 1)
        main_wt = next(wt for wt in alpha["worktrees"] if wt["is_main"])
        self.assertTrue(main_wt["exists"])
        self.assertEqual(os.path.realpath(main_wt["path"]), os.path.realpath(self.alpha))

    def test_worktrees_grouped_under_parent_including_external_paths(self) -> None:
        external = os.path.join(self.home, "orca", "workspaces", "alpha", "feature-one")
        os.makedirs(os.path.dirname(external), exist_ok=True)
        subprocess.run(
            ["git", "-C", self.alpha, "worktree", "add", "-b", "feature-one", external, "HEAD"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        payload = repos.list_repos(refresh=True)
        alpha = next(item for item in payload["repos"] if item["name"] == "alpha")
        wt_paths = {os.path.realpath(wt["path"]) for wt in alpha["worktrees"]}
        self.assertIn(os.path.realpath(external), wt_paths)
        linked = next(wt for wt in alpha["worktrees"] if os.path.realpath(wt["path"]) == os.path.realpath(external))
        self.assertFalse(linked["is_main"])
        self.assertEqual(linked["branch"], "feature-one")
        self.assertTrue(linked["exists"])
        names = {item["name"] for item in payload["repos"]}
        self.assertNotIn("feature-one", names)

    def test_missing_worktree_marked_prunable(self) -> None:
        missing = os.path.join(self.home, "missing-wt")
        subprocess.run(
            ["git", "-C", self.beta, "worktree", "add", "-b", "gone", missing, "HEAD"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        subprocess.run(["rm", "-rf", missing], check=True)
        payload = repos.list_repos(refresh=True)
        beta = next(item for item in payload["repos"] if item["name"] == "beta")
        gone = next(wt for wt in beta["worktrees"] if wt.get("branch") == "gone" or not wt["exists"])
        self.assertFalse(gone["exists"])
        self.assertTrue(gone["prunable"])

    def test_task_linkage_by_repo_and_worktree_path(self) -> None:
        linked = os.path.join(self.home, "worktrees", "alpha", "task-wt")
        os.makedirs(os.path.dirname(linked), exist_ok=True)
        subprocess.run(
            ["git", "-C", self.alpha, "worktree", "add", "-b", "agent/task-wt", linked, "HEAD"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        db.insert_task(
            {
                "task_id": "t-20261222-101",
                "owner_bot": "owner-a",
                "cli": "codex",
                "repo_path": os.path.realpath(self.alpha),
                "worktree_path": os.path.realpath(linked),
                "status": "running",
                "purpose": "scan linkage",
            }
        )
        payload = repos.list_repos(refresh=True)
        alpha = next(item for item in payload["repos"] if item["name"] == "alpha")
        wt = next(item for item in alpha["worktrees"] if os.path.realpath(item["path"]) == os.path.realpath(linked))
        task_ids = [t["task_id"] for t in wt["tasks"]]
        self.assertIn("t-20261222-101", task_ids)
        self.assertGreaterEqual(alpha["active_task_count"], 1)

    def test_query_filter_and_cache(self) -> None:
        first = repos.list_repos(refresh=True)
        self.assertFalse(first["cached"])
        second = repos.list_repos(refresh=False)
        self.assertTrue(second["cached"])
        filtered = repos.list_repos(refresh=False, query="alpha")
        names = {item["name"] for item in filtered["repos"]}
        self.assertEqual(names, {"alpha"})
        refreshed = repos.list_repos(refresh=True, query="solo")
        self.assertFalse(refreshed["cached"])
        self.assertEqual({item["name"] for item in refreshed["repos"]}, {"solo"})

    def test_remove_refuses_main_dirty_and_active_then_allows_clean(self) -> None:
        clean = os.path.join(self.home, "clean-wt")
        dirty = os.path.join(self.home, "dirty-wt")
        busy = os.path.join(self.home, "busy-wt")
        for path, branch in ((clean, "clean-br"), (dirty, "dirty-br"), (busy, "busy-br")):
            subprocess.run(
                ["git", "-C", self.alpha, "worktree", "add", "-b", branch, path, "HEAD"],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        with open(os.path.join(dirty, "change.txt"), "w", encoding="utf-8") as fh:
            fh.write("nope\n")
        db.insert_task(
            {
                "task_id": "t-20261222-202",
                "owner_bot": "owner-a",
                "cli": "grok",
                "repo_path": os.path.realpath(self.alpha),
                "worktree_path": os.path.realpath(busy),
                "status": "waiting_input",
            }
        )
        with self.assertRaises(BridgeError) as ctx:
            repos.remove_worktree(self.alpha, self.alpha)
        self.assertIn("main worktree", ctx.exception.message)
        with self.assertRaises(BridgeError) as ctx:
            repos.remove_worktree(self.alpha, dirty)
        self.assertEqual(ctx.exception.error, "dirty")
        with self.assertRaises(BridgeError) as ctx:
            repos.remove_worktree(self.alpha, busy)
        self.assertEqual(ctx.exception.error, "still_running")
        removed = repos.remove_worktree(self.alpha, clean)
        self.assertTrue(removed["ok"])
        self.assertFalse(os.path.isdir(clean))
        forced = repos.remove_worktree(self.alpha, dirty, force=True)
        self.assertTrue(forced["ok"])
        self.assertFalse(os.path.isdir(dirty))

    def test_prune_missing_worktrees(self) -> None:
        missing = os.path.join(self.home, "prune-me")
        subprocess.run(
            ["git", "-C", self.solo, "worktree", "add", "-b", "prune-br", missing, "HEAD"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        subprocess.run(["rm", "-rf", missing], check=True)
        result = repos.prune_worktrees(self.solo)
        self.assertTrue(result["ok"])
        self.assertGreaterEqual(result["pruned_count"], 1)
        payload = repos.list_repos(refresh=True)
        solo = next(item for item in payload["repos"] if item["name"] == "solo")
        leftover = [wt for wt in solo["worktrees"] if not wt["exists"]]
        self.assertEqual(leftover, [])


class RepoHttpAndCliTests(IsolatedEnv):
    def setUp(self) -> None:
        super().setUp()
        repos.invalidate_cache()
        self.project = os.path.join(self.repo_scan_root, "commodity-admin")
        os.makedirs(self.project)
        self.shop = os.path.join(self.project, "shop")
        _init_repo(self.shop, "shop init")
        self.port = free_port()
        os.environ["AGENT_BRIDGE_PORT"] = str(self.port)
        self.httpd, self.thread = serve_in_thread("127.0.0.1", self.port)
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def test_get_repos_and_config(self) -> None:
        listing = http_json("GET", self.base + "/repos?refresh=1")
        self.assertTrue(listing["ok"])
        names = {item["name"] for item in listing["repos"]}
        self.assertIn("shop", names)
        shop = next(item for item in listing["repos"] if item["name"] == "shop")
        self.assertEqual(shop["group"], "commodity-admin")
        filtered = http_json("GET", self.base + "/repos?q=shop")
        self.assertEqual({item["name"] for item in filtered["repos"]}, {"shop"})
        public = http_json("GET", self.base + "/config")
        self.assertTrue(public["ok"])
        self.assertIn("repo_roots", public)
        self.assertEqual(public["repo_scan_depth"], config.repo_scan_depth())

    def test_http_remove_and_prune(self) -> None:
        extra = os.path.join(self.home, "http-wt")
        subprocess.run(
            ["git", "-C", self.shop, "worktree", "add", "-b", "http-br", extra, "HEAD"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        removed = http_json(
            "POST",
            self.base + "/repos/worktrees/remove",
            {"repo_path": self.shop, "worktree_path": extra},
        )
        self.assertTrue(removed["ok"])
        missing = os.path.join(self.home, "http-missing")
        subprocess.run(
            ["git", "-C", self.shop, "worktree", "add", "-b", "http-gone", missing, "HEAD"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        subprocess.run(["rm", "-rf", missing], check=True)
        pruned = http_json("POST", self.base + "/repos/worktrees/prune", {"repo_path": self.shop})
        self.assertTrue(pruned["ok"])
        self.assertGreaterEqual(pruned["pruned_count"], 1)

    def test_http_remove_main_rejected(self) -> None:
        req = urllib.request.Request(
            self.base + "/repos/worktrees/remove",
            data=json.dumps({"repo_path": self.shop, "worktree_path": self.shop}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(ctx.exception.code, 400)

    def test_cli_repos_json_and_parser(self) -> None:
        args = build_parser().parse_args(["repos", "--json", "--refresh", "--q", "shop"])
        self.assertTrue(args.json)
        self.assertTrue(args.refresh)
        self.assertEqual(args.q, "shop")
        os.environ["AGENT_BRIDGE_DIRECT"] = "1"
        from io import StringIO
        from unittest.mock import patch

        buf = StringIO()
        with patch("sys.stdout", buf):
            code = main(["repos", "--json", "--refresh"])
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])
        self.assertIn("shop", {item["name"] for item in payload["repos"]})
