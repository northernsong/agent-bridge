"""Readable, repo-grouped git worktree paths and branch names."""

from __future__ import annotations

import os
import re
import subprocess
from typing import Optional, Tuple

from agent_bridge import config

SLUG_MAX_LEN = 48
BRANCH_PREFIXES = (
    "user/",
    "feature/",
    "feat/",
    "fix/",
    "bugfix/",
    "agent/",
)
_NON_SLUG = re.compile(r"[^a-z0-9_-]+")
_MULTI_DASH = re.compile(r"-{2,}")
_ASCII_TOKEN = re.compile(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*")


def sanitize_slug(value: str, max_len: int = SLUG_MAX_LEN) -> str:
    text = (value or "").strip().lower()
    text = text.replace("/", "-")
    text = re.sub(r"\s+", "-", text)
    text = _NON_SLUG.sub("-", text)
    text = _MULTI_DASH.sub("-", text)
    text = text.strip("-_")
    if max_len > 0 and len(text) > max_len:
        text = text[:max_len].rstrip("-_")
    return text


def strip_branch_prefixes(branch: str) -> str:
    name = (branch or "").strip()
    changed = True
    while name and changed:
        changed = False
        lowered = name.lower()
        for prefix in BRANCH_PREFIXES:
            if lowered.startswith(prefix):
                name = name[len(prefix) :]
                changed = True
                break
    return name


def slug_from_purpose(purpose: str) -> str:
    tokens = _ASCII_TOKEN.findall(purpose or "")
    if not tokens:
        return ""
    return sanitize_slug("-".join(tokens))


def resolve_worktree_slug(
    task_id: str,
    worktree_name: str = "",
    branch: str = "",
    purpose: str = "",
) -> str:
    explicit = sanitize_slug(worktree_name)
    if explicit:
        return explicit
    if (branch or "").strip():
        from_branch = sanitize_slug(strip_branch_prefixes(branch))
        if from_branch:
            return from_branch
    from_purpose = slug_from_purpose(purpose)
    if from_purpose:
        return from_purpose
    fallback = sanitize_slug(task_id) or "task"
    return fallback


def _git_output(repo: str, *args: str) -> Optional[str]:
    proc = subprocess.run(
        ["git", "-C", repo, *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def main_repo_name(repo: str) -> str:
    """Return the main repository directory name, even if repo is a worktree."""
    path = os.path.abspath(os.path.expanduser(repo))
    common = _git_output(path, "rev-parse", "--git-common-dir")
    if common:
        if not os.path.isabs(common):
            common = os.path.join(path, common)
        common = os.path.abspath(common)
        if os.path.basename(common) == ".git":
            name = os.path.basename(os.path.dirname(common))
        else:
            name = os.path.basename(common.rstrip(os.sep))
            if name.endswith(".git"):
                name = name[: -len(".git")]
        if name:
            return name
    return os.path.basename(path) or "repo"


def branch_exists(repo: str, branch: str) -> bool:
    if not branch:
        return False
    proc = subprocess.run(
        ["git", "-C", repo, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return proc.returncode == 0


def _task_id_short(task_id: str) -> str:
    compact = sanitize_slug(task_id) or "task"
    return compact[-8:] if len(compact) > 8 else compact


def allocate_worktree_target(
    repo: str,
    task_id: str,
    worktree_name: str = "",
    branch: str = "",
    purpose: str = "",
) -> Tuple[str, str, str]:
    """Return (worktree_path, branch_name, slug) with collision suffixes."""
    repo_name = main_repo_name(repo)
    base_slug = resolve_worktree_slug(
        task_id,
        worktree_name=worktree_name,
        branch=branch,
        purpose=purpose,
    )
    explicit_branch = (branch or "").strip()
    root = config.worktrees_dir()
    short = _task_id_short(task_id)

    n = 1
    while n < 1000:
        if n == 1:
            slug = base_slug
            candidate_branch = explicit_branch or f"agent/{base_slug}"
        elif n < 100:
            slug = f"{base_slug}-{n}"
            candidate_branch = f"{explicit_branch}-{n}" if explicit_branch else f"agent/{slug}"
        else:
            extra = short or str(n)
            slug = f"{base_slug}-{extra}" if n == 100 else f"{base_slug}-{extra}-{n}"
            candidate_branch = (
                f"{explicit_branch}-{extra}" if explicit_branch and n == 100 else (
                    f"{explicit_branch}-{extra}-{n}" if explicit_branch else f"agent/{slug}"
                )
            )
        path = os.path.join(root, repo_name, slug)
        if not os.path.exists(path) and not branch_exists(repo, candidate_branch):
            return path, candidate_branch, slug
        n += 1
    slug = f"{base_slug}-{short}-{n}"
    path = os.path.join(root, repo_name, slug)
    candidate_branch = f"{explicit_branch}-{short}-{n}" if explicit_branch else f"agent/{slug}"
    return path, candidate_branch, slug
