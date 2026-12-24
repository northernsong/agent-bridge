"""Shared test isolation helpers."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
from typing import Dict, Optional

from agent_bridge import config, db

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MOCKS = os.path.join(os.path.dirname(__file__), "mocks")


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class IsolatedEnv(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.home = self._tmpdir.name
        self.dispatch_home = os.path.join(self.home, "dispatch")
        self.install_home = os.path.join(self.home, "install")
        self.repo = os.path.join(self.home, "repo")
        self.mock_bin = os.path.join(self.home, "bin")
        os.makedirs(self.mock_bin)
        os.makedirs(self.repo)
        self._git_init(self.repo)
        for name in ("codex", "claude", "grok"):
            src = os.path.join(MOCKS, f"mock_{name}.py")
            dest = os.path.join(self.mock_bin, name)
            shutil.copyfile(src, dest)
            os.chmod(dest, 0o755)
        self.socket = "abt" + os.path.basename(self.home).replace("_", "")[-8:]
        self._old_env = dict(os.environ)
        os.environ["AGENT_DISPATCH_HOME"] = self.dispatch_home
        os.environ.pop("AGENT_DISPATCH_WORKTREES_DIR", None)
        self.repo_scan_root = os.path.join(self.home, "scan-roots")
        os.makedirs(self.repo_scan_root, exist_ok=True)
        os.environ["AGENT_DISPATCH_REPO_ROOTS"] = self.repo_scan_root
        os.environ["AGENT_BRIDGE_HOME"] = self.install_home
        os.environ["AGENT_DISPATCH_TMUX_SOCKET"] = self.socket
        os.environ["AGENT_DISPATCH_TMUX_SESSION"] = "agents"
        os.environ["AGENT_DISPATCH_DISABLE_NATIVE_HOOKS"] = "1"
        os.environ["AGENT_BRIDGE_DIRECT"] = "1"
        os.environ["AGENT_BRIDGE_SKIP_DAEMON"] = "1"
        os.environ["PATH"] = self.mock_bin + os.pathsep + self._old_env.get("PATH", "")
        os.environ["PYTHONPATH"] = ROOT + os.pathsep + self._old_env.get("PYTHONPATH", "")
        os.environ["AGENT_BRIDGE_PORT"] = str(free_port())
        config.ensure_runtime_dirs()
        db.init_db()

    def tearDown(self) -> None:
        subprocess.run(
            ["tmux", "-L", self.socket, "kill-server"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        os.environ.clear()
        os.environ.update(self._old_env)
        self._tmpdir.cleanup()

    def _git_init(self, path: str) -> None:
        subprocess.run(["git", "init"], cwd=path, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=path, check=True)
        subprocess.run(["git", "config", "user.name", "dev"], cwd=path, check=True)
        readme = os.path.join(path, "README.md")
        with open(readme, "w", encoding="utf-8") as fh:
            fh.write("demo\n")
        subprocess.run(["git", "add", "README.md"], cwd=path, check=True, stdout=subprocess.DEVNULL)
        subprocess.run(
            ["git", "commit", "-m", "init"],
            cwd=path,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def wait_status(self, task_id: str, wanted, timeout: float = 20.0) -> Dict:
        if isinstance(wanted, str):
            wanted = {wanted}
        else:
            wanted = set(wanted)
        deadline = time.time() + timeout
        last: Optional[Dict] = None
        while time.time() < deadline:
            last = db.get_task(task_id)
            if last and last.get("status") in wanted:
                return last
            time.sleep(0.15)
        raise AssertionError(f"task {task_id} status {None if not last else last.get('status')} not in {wanted}")
