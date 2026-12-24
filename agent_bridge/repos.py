"""Read-only local Git repository and worktree inventory."""

from __future__ import annotations

import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from agent_bridge import config, db
from agent_bridge.errors import BridgeError

SKIP_DIR_NAMES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "node_modules",
        "target",
        "build",
        "dist",
        ".tox",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "__pycache__",
        ".idea",
        ".vscode",
        ".gradle",
        ".next",
        ".turbo",
        "Pods",
        "DerivedData",
        "vendor",
        "Carthage",
        ".build",
        "xcuserdata",
    }
)

CACHE_TTL_SECONDS = 8.0
GIT_TIMEOUT = 8.0

_cache_lock = threading.Lock()
_cache: Dict[str, Any] = {"key": None, "expires": 0.0, "payload": None}


def invalidate_cache() -> None:
    with _cache_lock:
        _cache["key"] = None
        _cache["expires"] = 0.0
        _cache["payload"] = None


def _realpath(path: str) -> str:
    return os.path.realpath(os.path.abspath(os.path.expanduser(path)))


def _git(cwd: str, *args: str, timeout: float = GIT_TIMEOUT) -> Tuple[int, str, str]:
    try:
        proc = subprocess.run(
            ["git", "-C", cwd, *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as exc:
        return 1, "", str(exc)


def _git_out(cwd: str, *args: str) -> str:
    code, stdout, _stderr = _git(cwd, *args)
    if code != 0:
        return ""
    return stdout.strip()


def _is_git_dir(path: str) -> bool:
    git_path = os.path.join(path, ".git")
    return os.path.isdir(git_path)


def _is_git_file(path: str) -> bool:
    git_path = os.path.join(path, ".git")
    return os.path.isfile(git_path)


def _should_skip_dir(name: str) -> bool:
    if name in SKIP_DIR_NAMES:
        return True
    if name.startswith(".") and name not in (".", ".."):
        return True
    return False


def discover_primary_repos(
    roots: Optional[Sequence[str]] = None,
    depth: Optional[int] = None,
) -> List[Dict[str, str]]:
    """Walk repo roots and return primary Git working trees.

    A primary repo has a `.git` directory. Linked worktrees (`.git` file) are
    skipped here and attached later via `git worktree list`.
    """
    scan_roots = list(roots if roots is not None else config.repo_roots())
    max_depth = int(depth if depth is not None else config.repo_scan_depth())
    found: List[Dict[str, str]] = []
    seen: Set[str] = set()

    for root in scan_roots:
        root_path = _realpath(root)
        if not os.path.isdir(root_path):
            continue
        root_name = os.path.basename(root_path.rstrip(os.sep)) or root_path
        _walk_root(root_path, root_path, root_name, max_depth, 0, found, seen)
    found.sort(key=lambda item: (item["group"].lower(), item["name"].lower(), item["path"]))
    return found


def _walk_root(
    scan_root: str,
    current: str,
    root_name: str,
    max_depth: int,
    depth: int,
    found: List[Dict[str, str]],
    seen: Set[str],
) -> None:
    if _is_git_dir(current):
        real = _realpath(current)
        if real not in seen:
            seen.add(real)
            found.append(
                {
                    "path": real,
                    "name": os.path.basename(real) or real,
                    "group": _group_for(scan_root, real, root_name),
                    "scan_root": scan_root,
                }
            )
        return
    if _is_git_file(current):
        return
    if depth >= max_depth:
        return
    try:
        entries = list(os.scandir(current))
    except OSError:
        return
    for entry in entries:
        try:
            if not entry.is_dir(follow_symlinks=False):
                continue
        except OSError:
            continue
        if _should_skip_dir(entry.name):
            continue
        _walk_root(scan_root, entry.path, root_name, max_depth, depth + 1, found, seen)


def _group_for(scan_root: str, repo_path: str, root_name: str) -> str:
    try:
        rel = os.path.relpath(repo_path, scan_root)
    except ValueError:
        return root_name
    if rel in (".", ""):
        return root_name
    parent = os.path.dirname(rel)
    if not parent or parent == ".":
        return root_name
    return parent.replace(os.sep, "/")


def parse_worktree_porcelain(text: str) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    current: Dict[str, Any] = {}

    def flush() -> None:
        if current.get("path"):
            records.append(dict(current))
        current.clear()

    for raw in (text or "").splitlines():
        line = raw.rstrip("\n")
        if not line:
            flush()
            continue
        if line.startswith("worktree "):
            if current:
                flush()
            current["path"] = line[len("worktree ") :]
            current["locked"] = False
            current["prunable"] = False
            current["bare"] = False
            current["detached"] = False
            continue
        if line.startswith("HEAD "):
            current["head_sha"] = line[len("HEAD ") :].strip()
            continue
        if line.startswith("branch "):
            ref = line[len("branch ") :].strip()
            if ref.startswith("refs/heads/"):
                current["branch"] = ref[len("refs/heads/") :]
            else:
                current["branch"] = ref
            continue
        if line == "detached":
            current["detached"] = True
            current.setdefault("branch", "HEAD")
            continue
        if line == "bare":
            current["bare"] = True
            continue
        if line.startswith("locked"):
            current["locked"] = True
            current["locked_reason"] = line[len("locked") :].strip()
            continue
        if line.startswith("prunable"):
            current["prunable"] = True
            current["prunable_reason"] = line[len("prunable") :].strip()
            continue
    flush()
    return records


def _status_counts(path: str) -> Dict[str, int]:
    counts = {"staged": 0, "unstaged": 0, "untracked": 0, "dirty_count": 0}
    if not os.path.isdir(path):
        return counts
    code, stdout, _stderr = _git(path, "status", "--porcelain")
    if code != 0:
        return counts
    for line in stdout.splitlines():
        if not line:
            continue
        counts["dirty_count"] += 1
        if line.startswith("??"):
            counts["untracked"] += 1
            continue
        xy = line[:2] if len(line) >= 2 else line
        if xy[0] not in (" ", "?"):
            counts["staged"] += 1
        if len(xy) > 1 and xy[1] not in (" ", "?"):
            counts["unstaged"] += 1
    return counts


def _ahead_behind(path: str) -> Tuple[int, int]:
    code, stdout, _stderr = _git(path, "rev-list", "--left-right", "--count", "@{upstream}...HEAD")
    if code != 0:
        return 0, 0
    parts = stdout.strip().split()
    if len(parts) != 2:
        return 0, 0
    try:
        behind = int(parts[0])
        ahead = int(parts[1])
    except ValueError:
        return 0, 0
    return ahead, behind


def _last_commit(path: str) -> Tuple[str, str]:
    text = _git_out(path, "log", "-1", "--format=%cI%n%s")
    if not text:
        return "", ""
    lines = text.splitlines()
    when = lines[0].strip() if lines else ""
    subject = lines[1].strip() if len(lines) > 1 else ""
    return when, subject


def _remote_url(path: str) -> str:
    url = _git_out(path, "remote", "get-url", "origin")
    if url:
        return url
    remotes = _git_out(path, "remote")
    first = remotes.splitlines()[0].strip() if remotes else ""
    if not first:
        return ""
    return _git_out(path, "remote", "get-url", first)


def _branch_name(path: str) -> str:
    name = _git_out(path, "rev-parse", "--abbrev-ref", "HEAD")
    return name or ""


def _head_sha(path: str) -> str:
    return _git_out(path, "rev-parse", "HEAD")


def _task_index() -> Dict[str, List[Dict[str, Any]]]:
    index: Dict[str, List[Dict[str, Any]]] = {}
    try:
        db.init_db()
        tasks = db.list_tasks()
    except Exception:
        return index
    for task in tasks:
        summary = {
            "task_id": task.get("task_id"),
            "status": task.get("status"),
            "cli": task.get("cli"),
            "model": task.get("model"),
            "purpose": task.get("purpose"),
            "owner_bot": task.get("owner_bot"),
            "branch": task.get("branch"),
            "repo_path": task.get("repo_path"),
            "worktree_path": task.get("worktree_path"),
            "updated_at": task.get("updated_at"),
        }
        for key in (task.get("worktree_path"), task.get("repo_path")):
            if not key:
                continue
            real = _realpath(str(key))
            index.setdefault(real, []).append(summary)
    return index


def _tasks_for_path(index: Dict[str, List[Dict[str, Any]]], path: str) -> List[Dict[str, Any]]:
    real = _realpath(path)
    seen: Set[str] = set()
    out: List[Dict[str, Any]] = []
    for item in index.get(real, []):
        task_id = str(item.get("task_id") or "")
        if task_id in seen:
            continue
        seen.add(task_id)
        out.append(item)
    return out


def _inspect_worktree(
    record: Dict[str, Any],
    main_path: str,
    task_index: Dict[str, List[Dict[str, Any]]],
) -> Dict[str, Any]:
    path = str(record.get("path") or "")
    exists = os.path.isdir(path)
    is_main = _realpath(path) == _realpath(main_path) if path else False
    counts = _status_counts(path) if exists else {
        "staged": 0,
        "unstaged": 0,
        "untracked": 0,
        "dirty_count": 0,
    }
    branch = str(record.get("branch") or "")
    if exists and not branch:
        branch = _branch_name(path)
    head = str(record.get("head_sha") or "")
    if exists and not head:
        head = _head_sha(path)
    tasks = _tasks_for_path(task_index, path) if path else []
    return {
        "path": path,
        "branch": branch,
        "head_sha": head,
        "is_main": is_main,
        "is_dirty": counts["dirty_count"] > 0,
        "dirty_count": counts["dirty_count"],
        "staged": counts["staged"],
        "unstaged": counts["unstaged"],
        "untracked": counts["untracked"],
        "exists": exists,
        "prunable": bool(record.get("prunable")) or (not exists),
        "locked": bool(record.get("locked")),
        "detached": bool(record.get("detached")),
        "tasks": tasks,
        "active_task_count": sum(
            1 for t in tasks if t.get("status") in config.ACTIVE_STATUSES
        ),
    }


def inspect_repo(discovered: Dict[str, str], task_index: Optional[Dict[str, List[Dict[str, Any]]]] = None) -> Dict[str, Any]:
    path = discovered["path"]
    index = task_index if task_index is not None else _task_index()
    counts = _status_counts(path)
    ahead, behind = _ahead_behind(path)
    last_at, last_subject = _last_commit(path)
    porcelain = _git_out(path, "worktree", "list", "--porcelain")
    records = parse_worktree_porcelain(porcelain)
    if not records:
        records = [{"path": path, "head_sha": _head_sha(path), "branch": _branch_name(path)}]
    worktrees = [_inspect_worktree(record, path, index) for record in records]
    worktrees.sort(key=lambda item: (not item["is_main"], item["path"]))
    repo_tasks = _tasks_for_path(index, path)
    active = 0
    seen_ids: Set[str] = set()
    for wt in worktrees:
        for task in wt.get("tasks") or []:
            task_id = str(task.get("task_id") or "")
            if task_id in seen_ids:
                continue
            seen_ids.add(task_id)
            if task.get("status") in config.ACTIVE_STATUSES:
                active += 1
    for task in repo_tasks:
        task_id = str(task.get("task_id") or "")
        if task_id in seen_ids:
            continue
        seen_ids.add(task_id)
        if task.get("status") in config.ACTIVE_STATUSES:
            active += 1
    return {
        "name": discovered["name"],
        "group": discovered["group"],
        "path": path,
        "scan_root": discovered.get("scan_root") or "",
        "branch": _branch_name(path),
        "head_sha": _head_sha(path),
        "remote_url": _remote_url(path),
        "dirty_count": counts["dirty_count"],
        "staged": counts["staged"],
        "unstaged": counts["unstaged"],
        "untracked": counts["untracked"],
        "ahead": ahead,
        "behind": behind,
        "last_commit_at": last_at,
        "last_commit_subject": last_subject,
        "worktree_count": len(worktrees),
        "active_task_count": active,
        "worktrees": worktrees,
        "tasks": repo_tasks,
    }


def _matches_query(repo: Dict[str, Any], query: str) -> bool:
    if not query:
        return True
    needle = query.lower()
    haystacks = [
        repo.get("name"),
        repo.get("group"),
        repo.get("path"),
        repo.get("branch"),
        repo.get("remote_url"),
        repo.get("last_commit_subject"),
    ]
    for wt in repo.get("worktrees") or []:
        haystacks.extend([wt.get("path"), wt.get("branch")])
        for task in wt.get("tasks") or []:
            haystacks.extend([task.get("task_id"), task.get("purpose"), task.get("status")])
    blob = " ".join(str(item or "") for item in haystacks).lower()
    return needle in blob


def _scan_payload() -> Dict[str, Any]:
    discovered = discover_primary_repos()
    task_index = _task_index()
    repos: List[Dict[str, Any]] = []
    if discovered:
        workers = min(8, max(1, len(discovered)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(inspect_repo, item, task_index): item for item in discovered}
            for fut in as_completed(futures):
                try:
                    repos.append(fut.result())
                except Exception:
                    item = futures[fut]
                    repos.append(
                        {
                            "name": item["name"],
                            "group": item["group"],
                            "path": item["path"],
                            "scan_root": item.get("scan_root") or "",
                            "branch": "",
                            "head_sha": "",
                            "remote_url": "",
                            "dirty_count": 0,
                            "staged": 0,
                            "unstaged": 0,
                            "untracked": 0,
                            "ahead": 0,
                            "behind": 0,
                            "last_commit_at": "",
                            "last_commit_subject": "",
                            "worktree_count": 0,
                            "active_task_count": 0,
                            "worktrees": [],
                            "tasks": [],
                            "error": "inspect_failed",
                        }
                    )
    repos.sort(key=lambda item: (str(item.get("group") or "").lower(), str(item.get("name") or "").lower(), str(item.get("path") or "")))
    return {
        "ok": True,
        "repo_roots": config.repo_roots(),
        "repo_scan_depth": config.repo_scan_depth(),
        "scanned_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "repo_count": len(repos),
        "repos": repos,
    }


def list_repos(refresh: bool = False, query: str = "") -> Dict[str, Any]:
    key = (tuple(config.repo_roots()), config.repo_scan_depth(), config.db_path())
    now = time.time()
    payload: Optional[Dict[str, Any]] = None
    cached = False
    with _cache_lock:
        if (
            not refresh
            and _cache.get("payload") is not None
            and _cache.get("key") == key
            and float(_cache.get("expires") or 0) > now
        ):
            payload = _cache["payload"]
            cached = True
    if payload is None:
        payload = _scan_payload()
        with _cache_lock:
            _cache["key"] = key
            _cache["payload"] = payload
            _cache["expires"] = time.time() + CACHE_TTL_SECONDS
        cached = False
    repos = list(payload.get("repos") or [])
    q = (query or "").strip()
    if q:
        repos = [repo for repo in repos if _matches_query(repo, q)]
    result = dict(payload)
    result["cached"] = cached
    result["query"] = q
    result["repos"] = repos
    result["repo_count"] = len(repos)
    return result


def _require_repo_path(repo_path: str) -> str:
    path = _realpath(repo_path)
    if not repo_path or not os.path.isdir(path):
        raise BridgeError("bad_args", "repo_path is required and must exist", exit_code=2, http_status=400)
    if not (_is_git_dir(path) or _is_git_file(path)):
        raise BridgeError("bad_args", f"not a git repository: {path}", exit_code=2, http_status=400)
    return path


def _worktree_records(repo_path: str) -> List[Dict[str, Any]]:
    porcelain = _git_out(repo_path, "worktree", "list", "--porcelain")
    return parse_worktree_porcelain(porcelain)


def _find_worktree(repo_path: str, worktree_path: str) -> Dict[str, Any]:
    wanted = _realpath(worktree_path)
    for record in _worktree_records(repo_path):
        if _realpath(str(record.get("path") or "")) == wanted:
            return record
    raise BridgeError(
        "not_found",
        f"worktree not attached to repo: {worktree_path}",
        exit_code=5,
        http_status=404,
    )


def _active_tasks_at(path: str) -> List[Dict[str, Any]]:
    real = _realpath(path)
    active: List[Dict[str, Any]] = []
    db.init_db()
    for task in db.list_tasks():
        if task.get("status") not in ("running", "waiting_input"):
            continue
        candidates = [task.get("worktree_path"), task.get("repo_path")]
        for candidate in candidates:
            if candidate and _realpath(str(candidate)) == real:
                active.append(task)
                break
    return active


def remove_worktree(repo_path: str, worktree_path: str, force: bool = False) -> Dict[str, Any]:
    repo = _require_repo_path(repo_path)
    if not worktree_path:
        raise BridgeError("bad_args", "worktree_path is required", exit_code=2, http_status=400)
    record = _find_worktree(repo, worktree_path)
    target = str(record.get("path") or worktree_path)
    main_records = _worktree_records(repo)
    main_path = str(main_records[0]["path"]) if main_records else repo
    if _realpath(target) == _realpath(main_path) or _realpath(target) == repo:
        raise BridgeError("bad_args", "refusing to remove the main worktree", exit_code=2, http_status=400)
    if not os.path.isdir(target) or record.get("prunable"):
        raise BridgeError(
            "bad_args",
            "worktree is missing or prunable; use prune instead",
            exit_code=2,
            http_status=400,
        )
    active = _active_tasks_at(target)
    if active:
        ids = ", ".join(str(t.get("task_id")) for t in active)
        raise BridgeError(
            "still_running",
            f"refusing to remove worktree with active task(s): {ids}",
            exit_code=6,
            http_status=409,
            extra={"task_ids": [t.get("task_id") for t in active]},
        )
    if record.get("locked") and not force:
        raise BridgeError("bad_args", "worktree is locked; pass force: true to override", exit_code=2, http_status=409)
    counts = _status_counts(target)
    if counts["dirty_count"] > 0 and not force:
        raise BridgeError(
            "dirty",
            "worktree has uncommitted changes; pass force: true to remove",
            exit_code=2,
            http_status=409,
            extra={"dirty_count": counts["dirty_count"]},
        )
    args = ["worktree", "remove"]
    if force:
        args.append("--force")
    args.append(target)
    code, stdout, stderr = _git(repo, *args, timeout=20)
    if code != 0:
        raise BridgeError(
            "git",
            (stderr or stdout or "git worktree remove failed").strip(),
            exit_code=1,
            http_status=500,
        )
    invalidate_cache()
    return {
        "ok": True,
        "repo_path": repo,
        "worktree_path": target,
        "removed": True,
        "force": bool(force),
    }


def prune_worktrees(repo_path: str = "") -> Dict[str, Any]:
    targets: List[str] = []
    if repo_path:
        targets.append(_require_repo_path(repo_path))
    else:
        targets.extend(item["path"] for item in discover_primary_repos())
    pruned: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    for repo in targets:
        before = [
            rec for rec in _worktree_records(repo)
            if rec.get("prunable") or not os.path.isdir(str(rec.get("path") or ""))
        ]
        code, stdout, stderr = _git(repo, "worktree", "prune", timeout=20)
        if code != 0:
            errors.append({"repo_path": repo, "message": (stderr or stdout).strip()})
            continue
        pruned.append(
            {
                "repo_path": repo,
                "pruned": [
                    {"path": rec.get("path"), "branch": rec.get("branch") or ""}
                    for rec in before
                ],
            }
        )
    invalidate_cache()
    if errors and not pruned:
        raise BridgeError("git", errors[0]["message"] or "git worktree prune failed", exit_code=1, http_status=500)
    return {
        "ok": True,
        "repos": pruned,
        "errors": errors,
        "pruned_count": sum(len(item.get("pruned") or []) for item in pruned),
    }


def format_repos_text(payload: Dict[str, Any]) -> str:
    lines: List[str] = []
    roots = payload.get("repo_roots") or []
    lines.append(
        "Scanned {count} repositories (depth {depth}) under {roots}".format(
            count=payload.get("repo_count") or 0,
            depth=payload.get("repo_scan_depth"),
            roots=", ".join(roots) if roots else "(none)",
        )
    )
    if payload.get("cached"):
        lines.append("(cached)")
    repos = payload.get("repos") or []
    if not repos:
        lines.append("No repositories found.")
        return "\n".join(lines) + "\n"
    current_group = None
    for repo in repos:
        group = repo.get("group") or ""
        if group != current_group:
            current_group = group
            lines.append("")
            lines.append(f"[{group}]")
        dirty = int(repo.get("dirty_count") or 0)
        dirty_label = "clean" if dirty == 0 else f"dirty:{dirty}"
        lines.append(
            "  {name}  {branch}  {dirty}  ahead:{ahead} behind:{behind}  worktrees:{wt}  {path}".format(
                name=repo.get("name"),
                branch=repo.get("branch") or "-",
                dirty=dirty_label,
                ahead=repo.get("ahead") or 0,
                behind=repo.get("behind") or 0,
                wt=repo.get("worktree_count") or 0,
                path=repo.get("path"),
            )
        )
        subject = repo.get("last_commit_subject") or ""
        if subject:
            lines.append(f"    last: {subject}")
        for wt in repo.get("worktrees") or []:
            flags = []
            if wt.get("is_main"):
                flags.append("main")
            if not wt.get("exists"):
                flags.append("missing")
            elif wt.get("is_dirty"):
                flags.append(f"dirty:{wt.get('dirty_count')}")
            else:
                flags.append("clean")
            if wt.get("prunable"):
                flags.append("prunable")
            task_ids = [str(t.get("task_id")) for t in (wt.get("tasks") or []) if t.get("task_id")]
            task_bit = f"  tasks:{','.join(task_ids)}" if task_ids else ""
            lines.append(
                "    - {branch}  {path}  ({flags}){tasks}".format(
                    branch=wt.get("branch") or "-",
                    path=wt.get("path"),
                    flags=",".join(flags),
                    tasks=task_bit,
                )
            )
    return "\n".join(lines) + "\n"
