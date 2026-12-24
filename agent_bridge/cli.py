"""Unified CLI for agent-bridge."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

from agent_bridge import config, core, migrate_feishu, projects, reports, repos, roster, work_tasks
from agent_bridge.doctor import run_doctor
from agent_bridge.errors import BridgeError
from agent_bridge.init import run_init
from agent_bridge.server import serve


def _print(payload: Any) -> None:
    json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")


def _service_url(path: str) -> str:
    return f"http://{config.host()}:{config.port()}{path}"


def service_available() -> bool:
    try:
        with urllib.request.urlopen(_service_url("/health"), timeout=0.6) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def service_request(method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Any:
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(_service_url(path), data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"ok": False, "error": "http", "message": raw or str(exc)}
        code = {
            400: 2,
            404: 5,
            409: 6,
            503: 3,
        }.get(exc.code, 1)
        if payload.get("error") == "not_waiting":
            code = 8
        if payload.get("error") == "still_running":
            code = 6
        if payload.get("error") == "window_missing":
            code = 7
        if payload.get("error") == "not_found":
            code = 5
        if payload.get("error") == "bad_args":
            code = 2
        raise BridgeError(
            payload.get("error") or "http",
            payload.get("message") or str(exc),
            exit_code=code,
            http_status=exc.code,
            extra={k: v for k, v in payload.items() if k not in ("ok", "error", "message")},
        )


def _use_service() -> bool:
    if os.environ.get("AGENT_BRIDGE_DIRECT") == "1":
        return False
    return service_available()


def cmd_init(args: argparse.Namespace) -> int:
    result = run_init(
        source=args.source,
        skip_daemon=args.skip_daemon,
        webhook_url=args.webhook_url or "",
        webhook_auth=args.webhook_auth or "",
        host=args.host or "",
        port=args.port,
    )
    _print(result)
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    serve(host=args.host, port=args.port)
    return 0


def cmd_dispatch(args: argparse.Namespace) -> int:
    body = {
        "owner_bot": args.owner_bot,
        "repo": args.repo,
        "prompt": args.prompt,
        "prompt_file": args.prompt_file,
        "cli": args.cli,
        "model": args.model or "",
        "scenario": args.scenario,
        "worktree": args.worktree,
        "branch": args.branch or "",
        "worktree_name": args.worktree_name or "",
        "permission": args.permission,
        "approval_policy": args.approval_policy or "",
        "purpose": args.purpose or "",
        "dry_run": args.dry_run,
        "work_task_id": getattr(args, "task", "") or "",
        "notify_enabled": not bool(getattr(args, "no_webhook", False)),
    }
    if _use_service() and not args.dry_run:
        _print(service_request("POST", "/tasks", body))
    else:
        _print(
            core.dispatch(
                owner_bot=args.owner_bot,
                repo=args.repo,
                prompt=args.prompt,
                prompt_file=args.prompt_file,
                cli=args.cli,
                model=args.model or "",
                scenario=args.scenario,
                worktree=args.worktree,
                branch=args.branch or "",
                worktree_name=args.worktree_name or "",
                permission=args.permission,
                approval_policy=args.approval_policy or "",
                purpose=args.purpose or "",
                dry_run=args.dry_run,
                work_task_id=getattr(args, "task", "") or "",
                notify_enabled=not bool(getattr(args, "no_webhook", False)),
            )
        )
    return 0


def cmd_resume(args: argparse.Namespace) -> int:
    task_id = args.task_id
    body = {
        "prompt": args.prompt,
        "prompt_file": args.prompt_file,
        "model": args.model or "",
        "approval_policy": args.approval_policy or "",
    }
    if _use_service():
        _print(service_request("POST", f"/tasks/{task_id}/resume", body))
    else:
        _print(
            core.resume(
                task_id=task_id,
                session_id=args.session or "",
                prompt=args.prompt,
                prompt_file=args.prompt_file,
                model=args.model or "",
                approval_policy=args.approval_policy or "",
            )
        )
    return 0


def cmd_reply(args: argparse.Namespace) -> int:
    action = ""
    if args.approve:
        action = "approve"
    elif args.approve_session:
        action = "approve_session"
    elif args.deny:
        action = "deny"
    elif args.answer is not None:
        action = "answer"
    elif args.json:
        action = "raw"
    if not action:
        raise BridgeError("bad_args", "one of --approve, --approve-session, --deny, --answer, --json is required", exit_code=2)
    body = {"action": action, "answer": args.answer or "", "json": args.json or ""}
    if _use_service():
        _print(service_request("POST", f"/tasks/{args.task_id}/reply", body))
    else:
        _print(core.reply(args.task_id, action=action, answer=args.answer or "", raw_json=args.json or ""))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    if _use_service():
        if args.task_id:
            path = f"/tasks/{args.task_id}"
            if args.tail:
                path += f"?tail={int(args.tail)}"
            _print(service_request("GET", path))
        else:
            qs = []
            if args.owner_bot:
                qs.append("owner_bot=" + args.owner_bot)
            if args.running:
                qs.append("running=1")
            if args.tail:
                qs.append("tail=" + str(int(args.tail)))
            path = "/tasks" + (("?" + "&".join(qs)) if qs else "")
            payload = service_request("GET", path)
            _print(payload.get("tasks", payload))
    else:
        _print(
            core.status(
                task_id=args.task_id or "",
                owner_bot=args.owner_bot or "",
                running_only=args.running,
                tail=int(args.tail or 0),
            )
        )
    return 0


def cmd_stop(args: argparse.Namespace) -> int:
    if _use_service():
        _print(service_request("POST", f"/tasks/{args.task_id}/stop", {"force": args.force}))
    else:
        _print(core.stop(args.task_id, force=args.force))
    return 0


def cmd_logs(args: argparse.Namespace) -> int:
    task = core.status(task_id=args.task_id, tail=0 if args.follow else int(args.tail or 50))
    log_path = task.get("log_path")
    if not args.follow:
        for line in task.get("log_tail") or []:
            print(line)
        return 0
    offset = 0
    try:
        while True:
            if log_path and os.path.isfile(log_path):
                with open(log_path, "r", encoding="utf-8", errors="replace") as fh:
                    fh.seek(offset)
                    chunk = fh.read()
                    offset = fh.tell()
                if chunk:
                    sys.stdout.write(chunk)
                    sys.stdout.flush()
            fresh = core.status(task_id=args.task_id)
            if fresh.get("status") in config.TERMINAL_STATUSES:
                time.sleep(0.3)
                if log_path and os.path.isfile(log_path):
                    with open(log_path, "r", encoding="utf-8", errors="replace") as fh:
                        fh.seek(offset)
                        chunk = fh.read()
                    if chunk:
                        sys.stdout.write(chunk)
                break
            time.sleep(0.4)
    except KeyboardInterrupt:
        return 0
    return 0


def cmd_repos(args: argparse.Namespace) -> int:
    query = args.q or ""
    refresh = bool(args.refresh)
    if _use_service():
        qs = []
        if refresh:
            qs.append("refresh=1")
        if query:
            qs.append("q=" + urllib.parse.quote(query))
        path = "/repos" + (("?" + "&".join(qs)) if qs else "")
        payload = service_request("GET", path)
    else:
        payload = repos.list_repos(refresh=refresh, query=query)
    if args.json:
        _print(payload)
    else:
        sys.stdout.write(repos.format_repos_text(payload))
    return 0


def cmd_health(_: argparse.Namespace) -> int:
    if _use_service():
        _print(service_request("GET", "/health"))
    else:
        _print(core.health())
    return 0


def cmd_doctor(_: argparse.Namespace) -> int:
    result = run_doctor()
    _print(result)
    return 0 if result.get("ok") else 3


def _qs(params: Dict[str, Any]) -> str:
    parts = []
    for key, value in params.items():
        if value in (None, "", False):
            continue
        if value is True:
            parts.append(f"{key}=1")
        else:
            parts.append(f"{key}={urllib.parse.quote(str(value))}")
    return ("?" + "&".join(parts)) if parts else ""


def cmd_project(args: argparse.Namespace) -> int:
    action = args.project_command
    if action == "list":
        if _use_service():
            _print(service_request("GET", "/projects" + _qs({"status": args.status, "owner": args.owner, "q": args.q})))
        else:
            _print({"ok": True, "projects": projects.list_projects(status=args.status, owner=args.owner, q=args.q)})
        return 0
    if action == "show":
        if _use_service():
            _print(service_request("GET", f"/projects/{args.project_id}"))
        else:
            _print(projects.get_project(args.project_id))
        return 0
    if action == "create":
        body: Dict[str, Any] = {"name": args.name}
        if args.status:
            body["status"] = args.status
        if args.owner:
            body["owner"] = args.owner
        if args.description:
            body["description"] = args.description
        if args.repos:
            body["repos"] = [p.strip() for p in args.repos.split(",") if p.strip()]
        if _use_service():
            _print(service_request("POST", "/projects", body))
        else:
            _print(projects.create_project(body))
        return 0
    if action == "update":
        body = {}
        for key in ("name", "status", "owner", "description", "start_at", "due_at"):
            value = getattr(args, key, None)
            if value not in (None, ""):
                body[key] = value
        if args.sort_order is not None:
            body["sort_order"] = args.sort_order
        if args.repos:
            body["repos"] = [p.strip() for p in args.repos.split(",") if p.strip()]
        if _use_service():
            _print(service_request("PATCH", f"/projects/{args.project_id}", body))
        else:
            _print(projects.update_project(args.project_id, body))
        return 0
    if action == "archive":
        if _use_service():
            _print(service_request("PATCH", f"/projects/{args.project_id}", {"status": "archived"}))
        else:
            _print(projects.archive_project(args.project_id))
        return 0
    raise BridgeError("bad_args", f"unknown project command: {action}", exit_code=2)


def cmd_task(args: argparse.Namespace) -> int:
    action = args.task_command
    if action == "list":
        params = {
            "project_id": args.project_id,
            "status": args.status,
            "priority": args.priority,
            "label": args.label,
            "assignee": args.assignee,
            "parent_task_id": args.parent_task_id,
            "q": args.q,
            "source_kind": args.source_kind,
            "unassigned_project": args.unassigned_project,
            "group_by": args.group_by,
        }
        if _use_service():
            _print(service_request("GET", "/work-tasks" + _qs(params)))
        else:
            _print(
                work_tasks.list_work_tasks(
                    project_id=args.project_id or "",
                    status=args.status or "",
                    priority=args.priority or "",
                    label=args.label or "",
                    assignee=args.assignee or "",
                    parent_task_id=args.parent_task_id if args.parent_task_id else None,
                    q=args.q or "",
                    source_kind=args.source_kind or "",
                    unassigned_project=bool(args.unassigned_project),
                    group_by=args.group_by or "",
                )
            )
        return 0
    if action == "show":
        if _use_service():
            _print(service_request("GET", f"/work-tasks/{args.task_id}"))
        else:
            _print(work_tasks.get_work_task(args.task_id))
        return 0
    if action == "create":
        body = {"title": args.title}
        for key in ("project_id", "parent_task_id", "status", "priority", "assignee", "description", "due_at"):
            value = getattr(args, key, None)
            if value not in (None, ""):
                body[key] = value
        if args.labels:
            body["labels"] = [p.strip() for p in args.labels.split(",") if p.strip()]
        if _use_service():
            _print(service_request("POST", "/work-tasks", body))
        else:
            _print(work_tasks.create_work_task(body))
        return 0
    if action == "update":
        body = {}
        for key in (
            "title",
            "project_id",
            "parent_task_id",
            "status",
            "priority",
            "assignee",
            "description",
            "due_at",
            "blocked_reason",
        ):
            value = getattr(args, key, None)
            if value not in (None, ""):
                body[key] = value
        if args.labels:
            body["labels"] = [p.strip() for p in args.labels.split(",") if p.strip()]
        if args.sort_order is not None:
            body["sort_order"] = args.sort_order
        if _use_service():
            _print(service_request("PATCH", f"/work-tasks/{args.task_id}", body))
        else:
            _print(work_tasks.update_work_task(args.task_id, body))
        return 0
    if action == "move":
        body = {}
        if args.status:
            body["status"] = args.status
        if args.sort_order is not None:
            body["sort_order"] = args.sort_order
        if _use_service():
            _print(service_request("PATCH", f"/work-tasks/{args.task_id}", body))
        else:
            _print(work_tasks.move_work_task(args.task_id, status=args.status or "", sort_order=args.sort_order))
        return 0
    if action == "note":
        body = {"note": args.note, "actor": args.actor or ""}
        if _use_service():
            _print(service_request("POST", f"/work-tasks/{args.task_id}/activity", body))
        else:
            _print(work_tasks.add_note(args.task_id, args.note, actor=args.actor or None))
        return 0
    if action == "link":
        if args.agent_task:
            if _use_service():
                _print(service_request("POST", f"/work-tasks/{args.task_id}/agent-tasks/{args.agent_task}", {}))
            else:
                _print(work_tasks.link_agent_task(args.task_id, args.agent_task))
            return 0
        if args.related:
            if _use_service():
                current = service_request("GET", f"/work-tasks/{args.task_id}")
                relations = list(current.get("relations") or [])
                relations.append({"related_task_id": args.related, "kind": args.kind or "related"})
                _print(service_request("PATCH", f"/work-tasks/{args.task_id}", {"relations": relations}))
            else:
                work_tasks.add_relation(args.task_id, args.related, kind=args.kind or "related")
                _print(work_tasks.get_work_task(args.task_id))
            return 0
        if args.url:
            body = {"links": [{"kind": args.kind or "other", "title": args.title or "", "url": args.url}]}
            if _use_service():
                current = service_request("GET", f"/work-tasks/{args.task_id}")
                links = list(current.get("links") or [])
                links.append(body["links"][0])
                _print(service_request("PATCH", f"/work-tasks/{args.task_id}", {"links": links}))
            else:
                current = work_tasks.get_work_task(args.task_id)
                links = list(current.get("links") or [])
                links.append(body["links"][0])
                _print(work_tasks.update_work_task(args.task_id, {"links": links}))
            return 0
        raise BridgeError("bad_args", "task link requires --url, --related, or --agent-task", exit_code=2)
    if action == "dispatch":
        body = {
            "owner_bot": args.owner_bot,
            "repo": args.repo,
            "prompt": args.prompt,
            "prompt_file": args.prompt_file,
            "cli": args.cli,
            "model": args.model or "",
            "scenario": args.scenario,
            "worktree": args.worktree,
            "branch": args.branch or "",
            "worktree_name": args.worktree_name or "",
            "permission": args.permission,
            "approval_policy": args.approval_policy or "",
            "purpose": args.purpose or "",
            "dry_run": args.dry_run,
            "notify_enabled": not bool(getattr(args, "no_webhook", False)),
        }
        if _use_service() and not args.dry_run:
            _print(service_request("POST", f"/work-tasks/{args.task_id}/dispatch", body))
        else:
            _print(work_tasks.dispatch_for_work_task(args.task_id, body))
        return 0
    raise BridgeError("bad_args", f"unknown task command: {action}", exit_code=2)


def cmd_report(args: argparse.Namespace) -> int:
    period = args.period or "week"
    fmt = args.format or "table"
    if fmt == "markdown" or args.export:
        if _use_service():
            payload = service_request("GET", "/reports/export" + _qs({"format": "markdown", "period": period}))
        else:
            payload = reports.export_markdown(period=period)
        if fmt == "json":
            _print(payload)
        else:
            sys.stdout.write(payload.get("markdown") or "")
        return 0
    if _use_service():
        overview = service_request("GET", "/reports/overview")
        task_rep = service_request("GET", "/reports/tasks")
        agent_rep = service_request("GET", "/reports/agent-tasks")
    else:
        overview = reports.overview()
        task_rep = reports.tasks_report()
        agent_rep = reports.agent_tasks_report()
    payload = {"ok": True, "overview": overview, "tasks": task_rep, "agent_tasks": agent_rep}
    if fmt == "json":
        _print(payload)
    else:
        sys.stdout.write(reports.render_table(overview))
        sys.stdout.write(reports.render_table(task_rep))
        sys.stdout.write(reports.render_table(agent_rep))
    return 0


def cmd_roster(args: argparse.Namespace) -> int:
    action = args.roster_command
    if action == "path":
        _print({"ok": True, "path": roster.roster_path()})
        return 0
    if action == "show":
        include_archived = bool(getattr(args, "include_archived", False))
        if _use_service():
            qs = "?include_archived=1" if include_archived else ""
            payload = service_request("GET", f"/roster{qs}")
        else:
            payload = roster.get_roster(include_archived=include_archived)
        if getattr(args, "json", False):
            _print(payload)
            return 0
        bots = payload.get("bots") or []
        counts = payload.get("counts") or {}
        sys.stdout.write(f"roster: {payload.get('path') or roster.roster_path()}\n")
        if payload.get("warning") or payload.get("error"):
            sys.stdout.write(f"warning: {payload.get('warning') or payload.get('error')}\n")
        sys.stdout.write(
            "counts: total={total} active={active} waiting={waiting_input} idle={idle} archived={archived}\n".format(
                total=counts.get("total", len(bots)),
                active=counts.get("active", 0),
                waiting_input=counts.get("waiting_input", 0),
                idle=counts.get("idle", 0),
                archived=counts.get("archived", 0),
            )
        )
        for bot in bots:
            latest = bot.get("latest_task") or {}
            latest_id = latest.get("task_id") or "-"
            sys.stdout.write(
                f"  [{bot.get('code')}] {bot.get('name')}  status={bot.get('status')}  "
                f"effective={bot.get('effective_state')}  project={bot.get('project') or '-'}  "
                f"latest={latest_id}\n"
            )
        return 0
    if action == "sync":
        file_path = str(getattr(args, "file", "") or "").strip()
        if not file_path:
            raise BridgeError("bad_args", "--file is required", exit_code=2)
        path = config.expand(file_path)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            raise BridgeError("bad_args", f"unable to read roster file: {exc}", exit_code=2) from exc
        if _use_service():
            payload = service_request("PUT", "/roster", data if isinstance(data, dict) else {"bots": data})
        else:
            payload = roster.write_roster(data)
            enriched = roster.get_roster(include_archived=True)
            payload["bots"] = enriched.get("bots")
            payload["counts"] = enriched.get("counts")
        _print(payload)
        return 0
    raise BridgeError("bad_args", f"unknown roster command: {action}", exit_code=2)


def _read_bot_webhook_auth(args: argparse.Namespace) -> Optional[str]:
    sources = [
        bool(getattr(args, "webhook_auth_env", "") or ""),
        bool(getattr(args, "webhook_auth_file", "") or ""),
        bool(getattr(args, "webhook_auth_stdin", False)),
    ]
    if sum(1 for flag in sources if flag) > 1:
        raise BridgeError(
            "bad_args",
            "use only one of --webhook-auth-env, --webhook-auth-file, --webhook-auth-stdin",
            exit_code=2,
        )
    secret: Optional[str] = None
    env_name = str(getattr(args, "webhook_auth_env", "") or "").strip()
    file_path = str(getattr(args, "webhook_auth_file", "") or "").strip()
    if env_name:
        if env_name not in os.environ:
            raise BridgeError("bad_args", f"environment variable not set: {env_name}", exit_code=2)
        secret = os.environ.get(env_name, "")
    elif file_path:
        path = os.path.abspath(os.path.expanduser(file_path))
        try:
            with open(path, "r", encoding="utf-8") as fh:
                secret = fh.read()
        except OSError as exc:
            raise BridgeError("bad_args", f"unable to read webhook auth file: {exc}", exit_code=2)
    elif getattr(args, "webhook_auth_stdin", False):
        secret = sys.stdin.read()
    if secret is None:
        return None
    token = secret.strip()
    return token or None


def cmd_bot(args: argparse.Namespace) -> int:
    action = args.bot_command
    auth_file = str(getattr(args, "webhook_auth_file", "") or "").strip()
    delete_auth_file = bool(getattr(args, "delete_auth_file", False))
    if delete_auth_file and not auth_file:
        raise BridgeError("bad_args", "--delete-auth-file requires --webhook-auth-file", exit_code=2)
    try:
        if action == "register":
            owner_bot = str(args.owner_bot or "").strip()
            webhook_url = str(args.webhook_url or "").strip()
            if not owner_bot:
                raise BridgeError("bad_args", "owner_bot is required", exit_code=2)
            if not webhook_url:
                raise BridgeError("bad_args", "--webhook-url is required", exit_code=2)
            auth = _read_bot_webhook_auth(args)
            saved = config.register_bot_webhook(owner_bot, webhook_url, auth)
            _print(
                {
                    "ok": True,
                    "owner_bot": saved["owner_bot"],
                    "webhook_url": saved["webhook_url"],
                    "has_auth": saved["has_auth"],
                }
            )
            return 0
        if action == "list":
            registered = config.list_bot_webhooks()
            bots = []
            for name in sorted(registered.keys()):
                entry = registered[name]
                bots.append(
                    {
                        "owner_bot": name,
                        "webhook_url": entry.get("url") or "",
                        "has_auth": bool(entry.get("has_auth")),
                    }
                )
            _print(
                {
                    "ok": True,
                    "bots": bots,
                    "global_webhook_configured": bool(config.webhook_url()),
                }
            )
            return 0
        if action == "remove":
            owner_bot = str(args.owner_bot or "").strip()
            if not owner_bot:
                raise BridgeError("bad_args", "owner_bot is required", exit_code=2)
            removed = config.remove_bot_webhook(owner_bot)
            _print({"ok": True, "owner_bot": owner_bot, "removed": removed})
            return 0
        raise BridgeError("bad_args", f"unknown bot command: {action}", exit_code=2)
    finally:
        if delete_auth_file and auth_file:
            path = os.path.abspath(os.path.expanduser(auth_file))
            try:
                os.remove(path)
            except FileNotFoundError:
                pass


def cmd_migrate(args: argparse.Namespace) -> int:
    if args.migrate_command != "feishu":
        raise BridgeError("bad_args", "unknown migrate command", exit_code=2)
    result = migrate_feishu.migrate(
        from_dir=args.from_dir or "",
        base=args.base or migrate_feishu.DEFAULT_BASE,
        dry_run=bool(args.dry_run),
        include_inquiries=bool(args.include_inquiries),
    )
    if args.json:
        _print(result)
    else:
        sys.stdout.write(result.get("report") or "")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agent-bridge", description="Local multi-agent bridge")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Install or upgrade the local service")
    p_init.add_argument("--source", default="")
    p_init.add_argument("--skip-daemon", action="store_true")
    p_init.add_argument("--webhook-url", default="")
    p_init.add_argument("--webhook-auth", default="")
    p_init.add_argument("--host", default="")
    p_init.add_argument("--port", type=int, default=None)
    p_init.set_defaults(func=cmd_init)

    p_serve = sub.add_parser("serve", help="Start HTTP + SSE server")
    p_serve.add_argument("--host", default=None)
    p_serve.add_argument("--port", type=int, default=None)
    p_serve.set_defaults(func=cmd_serve)

    p_dispatch = sub.add_parser("dispatch", help="Register and start a local agent")
    p_dispatch.add_argument("--owner-bot", required=True)
    p_dispatch.add_argument("--repo", required=True)
    p_dispatch.add_argument("--prompt")
    p_dispatch.add_argument("--prompt-file")
    p_dispatch.add_argument("--cli", default="codex", choices=["codex", "claude", "grok"])
    p_dispatch.add_argument("--model", default="")
    p_dispatch.add_argument("--scenario", default="dev")
    p_dispatch.add_argument("--worktree", default="new", choices=["new", "none"])
    p_dispatch.add_argument("--worktree-name", default="")
    p_dispatch.add_argument("--branch", default="")
    p_dispatch.add_argument("--permission", default="default", choices=["default", "bypass"])
    p_dispatch.add_argument("--approval-policy", default="")
    p_dispatch.add_argument("--purpose", default="")
    p_dispatch.add_argument("--task", default="", help="Bind dispatch to work task ID (T-n)")
    p_dispatch.add_argument("--dry-run", action="store_true")
    p_dispatch.add_argument("--no-webhook", action="store_true", help="Skip webhook and notify_script callbacks")
    p_dispatch.set_defaults(func=cmd_dispatch)

    p_resume = sub.add_parser("resume", help="Continue a task in a new turn")
    p_resume.add_argument("task_id")
    p_resume.add_argument("--session", default="")
    p_resume.add_argument("--prompt")
    p_resume.add_argument("--prompt-file")
    p_resume.add_argument("--model", default="")
    p_resume.add_argument("--approval-policy", default="")
    p_resume.set_defaults(func=cmd_resume)

    p_reply = sub.add_parser("reply", help="Approve, deny, or answer a waiting_input task")
    p_reply.add_argument("task_id")
    p_reply.add_argument("--approve", action="store_true")
    p_reply.add_argument("--approve-session", action="store_true")
    p_reply.add_argument("--deny", action="store_true")
    p_reply.add_argument("--answer")
    p_reply.add_argument("--json")
    p_reply.set_defaults(func=cmd_reply)

    p_status = sub.add_parser("status", help="Show task status")
    p_status.add_argument("task_id", nargs="?")
    p_status.add_argument("--owner-bot", default="")
    p_status.add_argument("--running", action="store_true")
    p_status.add_argument("--tail", type=int, default=0)
    p_status.set_defaults(func=cmd_status)

    p_stop = sub.add_parser("stop", help="Stop a running task")
    p_stop.add_argument("task_id")
    p_stop.add_argument("--force", action="store_true")
    p_stop.set_defaults(func=cmd_stop)

    p_logs = sub.add_parser("logs", help="Print or follow task logs")
    p_logs.add_argument("task_id")
    p_logs.add_argument("--follow", action="store_true")
    p_logs.add_argument("--tail", type=int, default=50)
    p_logs.set_defaults(func=cmd_logs)

    p_repos = sub.add_parser("repos", help="List local Git repositories and worktrees")
    p_repos.add_argument("--json", action="store_true", help="Print structured JSON")
    p_repos.add_argument("--refresh", action="store_true", help="Bypass the short scan cache")
    p_repos.add_argument("--q", default="", help="Filter by repo, branch, or worktree name")
    p_repos.set_defaults(func=cmd_repos)

    p_health = sub.add_parser("health", help="Health check")
    p_health.set_defaults(func=cmd_health)

    p_doctor = sub.add_parser("doctor", help="Diagnose local prerequisites")
    p_doctor.set_defaults(func=cmd_doctor)

    p_project = sub.add_parser("project", help="Manage projects")
    project_sub = p_project.add_subparsers(dest="project_command", required=True)
    p_project_list = project_sub.add_parser("list", help="List projects")
    p_project_list.add_argument("--status", default="")
    p_project_list.add_argument("--owner", default="")
    p_project_list.add_argument("--q", default="")
    p_project_show = project_sub.add_parser("show", help="Show a project")
    p_project_show.add_argument("project_id")
    p_project_create = project_sub.add_parser("create", help="Create a project")
    p_project_create.add_argument("--name", required=True)
    p_project_create.add_argument("--status", default="")
    p_project_create.add_argument("--owner", default="")
    p_project_create.add_argument("--description", default="")
    p_project_create.add_argument("--repos", default="")
    p_project_update = project_sub.add_parser("update", help="Update a project")
    p_project_update.add_argument("project_id")
    p_project_update.add_argument("--name", default="")
    p_project_update.add_argument("--status", default="")
    p_project_update.add_argument("--owner", default="")
    p_project_update.add_argument("--description", default="")
    p_project_update.add_argument("--start-at", dest="start_at", default="")
    p_project_update.add_argument("--due-at", dest="due_at", default="")
    p_project_update.add_argument("--sort-order", dest="sort_order", type=int, default=None)
    p_project_update.add_argument("--repos", default="")
    p_project_archive = project_sub.add_parser("archive", help="Archive a project")
    p_project_archive.add_argument("project_id")
    p_project.set_defaults(func=cmd_project)

    p_task = sub.add_parser("task", help="Manage work tasks")
    task_sub = p_task.add_subparsers(dest="task_command", required=True)
    p_task_list = task_sub.add_parser("list", help="List work tasks")
    p_task_list.add_argument("--project-id", dest="project_id", default="")
    p_task_list.add_argument("--status", default="")
    p_task_list.add_argument("--priority", default="")
    p_task_list.add_argument("--label", default="")
    p_task_list.add_argument("--assignee", default="")
    p_task_list.add_argument("--parent-task-id", dest="parent_task_id", default="")
    p_task_list.add_argument("--q", default="")
    p_task_list.add_argument("--source-kind", dest="source_kind", default="")
    p_task_list.add_argument("--unassigned-project", dest="unassigned_project", action="store_true")
    p_task_list.add_argument("--group-by", dest="group_by", default="")
    p_task_show = task_sub.add_parser("show", help="Show a work task")
    p_task_show.add_argument("task_id")
    p_task_create = task_sub.add_parser("create", help="Create a work task")
    p_task_create.add_argument("--title", required=True)
    p_task_create.add_argument("--project-id", dest="project_id", default="")
    p_task_create.add_argument("--parent-task-id", dest="parent_task_id", default="")
    p_task_create.add_argument("--status", default="")
    p_task_create.add_argument("--priority", default="")
    p_task_create.add_argument("--assignee", default="")
    p_task_create.add_argument("--description", default="")
    p_task_create.add_argument("--due-at", dest="due_at", default="")
    p_task_create.add_argument("--labels", default="")
    p_task_update = task_sub.add_parser("update", help="Update a work task")
    p_task_update.add_argument("task_id")
    p_task_update.add_argument("--title", default="")
    p_task_update.add_argument("--project-id", dest="project_id", default="")
    p_task_update.add_argument("--parent-task-id", dest="parent_task_id", default="")
    p_task_update.add_argument("--status", default="")
    p_task_update.add_argument("--priority", default="")
    p_task_update.add_argument("--assignee", default="")
    p_task_update.add_argument("--description", default="")
    p_task_update.add_argument("--due-at", dest="due_at", default="")
    p_task_update.add_argument("--blocked-reason", dest="blocked_reason", default="")
    p_task_update.add_argument("--labels", default="")
    p_task_update.add_argument("--sort-order", dest="sort_order", type=int, default=None)
    p_task_move = task_sub.add_parser("move", help="Move a work task status or sort order")
    p_task_move.add_argument("task_id")
    p_task_move.add_argument("--status", default="")
    p_task_move.add_argument("--sort-order", dest="sort_order", type=int, default=None)
    p_task_note = task_sub.add_parser("note", help="Add a note to a work task")
    p_task_note.add_argument("task_id")
    p_task_note.add_argument("--note", required=True)
    p_task_note.add_argument("--actor", default="")
    p_task_link = task_sub.add_parser("link", help="Link a URL, related task, or agent task")
    p_task_link.add_argument("task_id")
    p_task_link.add_argument("--url", default="")
    p_task_link.add_argument("--title", default="")
    p_task_link.add_argument("--kind", default="related")
    p_task_link.add_argument("--related", default="")
    p_task_link.add_argument("--agent-task", dest="agent_task", default="")
    p_task_dispatch = task_sub.add_parser("dispatch", help="Dispatch an agent task bound to a work task")
    p_task_dispatch.add_argument("task_id")
    p_task_dispatch.add_argument("--owner-bot", required=True)
    p_task_dispatch.add_argument("--repo", required=True)
    p_task_dispatch.add_argument("--prompt")
    p_task_dispatch.add_argument("--prompt-file")
    p_task_dispatch.add_argument("--cli", default="codex", choices=["codex", "claude", "grok"])
    p_task_dispatch.add_argument("--model", default="")
    p_task_dispatch.add_argument("--scenario", default="dev")
    p_task_dispatch.add_argument("--worktree", default="new", choices=["new", "none"])
    p_task_dispatch.add_argument("--worktree-name", default="")
    p_task_dispatch.add_argument("--branch", default="")
    p_task_dispatch.add_argument("--permission", default="default", choices=["default", "bypass"])
    p_task_dispatch.add_argument("--approval-policy", default="")
    p_task_dispatch.add_argument("--purpose", default="")
    p_task_dispatch.add_argument("--dry-run", action="store_true")
    p_task_dispatch.add_argument("--no-webhook", action="store_true", help="Skip webhook and notify_script callbacks")
    p_task.set_defaults(func=cmd_task)

    p_agent = sub.add_parser("agent-task", help="Alias for agent dispatch commands")
    agent_sub = p_agent.add_subparsers(dest="agent_task_command", required=True)
    p_agent_dispatch = agent_sub.add_parser("dispatch", help="Register and start a local agent")
    p_agent_dispatch.add_argument("--owner-bot", required=True)
    p_agent_dispatch.add_argument("--repo", required=True)
    p_agent_dispatch.add_argument("--prompt")
    p_agent_dispatch.add_argument("--prompt-file")
    p_agent_dispatch.add_argument("--cli", default="codex", choices=["codex", "claude", "grok"])
    p_agent_dispatch.add_argument("--model", default="")
    p_agent_dispatch.add_argument("--scenario", default="dev")
    p_agent_dispatch.add_argument("--worktree", default="new", choices=["new", "none"])
    p_agent_dispatch.add_argument("--worktree-name", default="")
    p_agent_dispatch.add_argument("--branch", default="")
    p_agent_dispatch.add_argument("--permission", default="default", choices=["default", "bypass"])
    p_agent_dispatch.add_argument("--approval-policy", default="")
    p_agent_dispatch.add_argument("--purpose", default="")
    p_agent_dispatch.add_argument("--task", default="", help="Bind dispatch to work task ID (T-n)")
    p_agent_dispatch.add_argument("--dry-run", action="store_true")
    p_agent_dispatch.add_argument("--no-webhook", action="store_true", help="Skip webhook and notify_script callbacks")
    p_agent_dispatch.set_defaults(func=cmd_dispatch)
    p_agent_status = agent_sub.add_parser("status", help="Show agent task status")
    p_agent_status.add_argument("task_id", nargs="?")
    p_agent_status.add_argument("--owner-bot", default="")
    p_agent_status.add_argument("--running", action="store_true")
    p_agent_status.add_argument("--tail", type=int, default=0)
    p_agent_status.set_defaults(func=cmd_status)
    p_agent_resume = agent_sub.add_parser("resume", help="Continue an agent task in a new turn")
    p_agent_resume.add_argument("task_id")
    p_agent_resume.add_argument("--session", default="")
    p_agent_resume.add_argument("--prompt")
    p_agent_resume.add_argument("--prompt-file")
    p_agent_resume.add_argument("--model", default="")
    p_agent_resume.add_argument("--approval-policy", default="")
    p_agent_resume.set_defaults(func=cmd_resume)
    p_agent_reply = agent_sub.add_parser("reply", help="Approve, deny, or answer a waiting_input agent task")
    p_agent_reply.add_argument("task_id")
    p_agent_reply.add_argument("--approve", action="store_true")
    p_agent_reply.add_argument("--approve-session", action="store_true")
    p_agent_reply.add_argument("--deny", action="store_true")
    p_agent_reply.add_argument("--answer")
    p_agent_reply.add_argument("--json")
    p_agent_reply.set_defaults(func=cmd_reply)
    p_agent_stop = agent_sub.add_parser("stop", help="Stop a running agent task")
    p_agent_stop.add_argument("task_id")
    p_agent_stop.add_argument("--force", action="store_true")
    p_agent_stop.set_defaults(func=cmd_stop)
    p_agent_logs = agent_sub.add_parser("logs", help="Print or follow agent task logs")
    p_agent_logs.add_argument("task_id")
    p_agent_logs.add_argument("--follow", action="store_true")
    p_agent_logs.add_argument("--tail", type=int, default=50)
    p_agent_logs.set_defaults(func=cmd_logs)

    p_roster = sub.add_parser("roster", help="Inspect or sync bot roster.json")
    roster_sub = p_roster.add_subparsers(dest="roster_command", required=True)
    roster_sub.add_parser("path", help="Print roster.json path")
    p_roster_show = roster_sub.add_parser("show", help="Show enriched roster")
    p_roster_show.add_argument("--json", action="store_true", help="Print structured JSON")
    p_roster_show.add_argument(
        "--include-archived",
        action="store_true",
        help="Include archived bots",
    )
    p_roster_sync = roster_sub.add_parser("sync", help="Replace roster.json from a file")
    p_roster_sync.add_argument("--file", required=True, help="Source JSON file")
    p_roster.set_defaults(func=cmd_roster)

    p_bot = sub.add_parser("bot", help="Register per-bot webhook callbacks")
    bot_sub = p_bot.add_subparsers(dest="bot_command", required=True)
    p_bot_register = bot_sub.add_parser("register", help="Register or update a bot webhook")
    p_bot_register.add_argument("owner_bot")
    p_bot_register.add_argument("--webhook-url", required=True)
    p_bot_register.add_argument("--webhook-auth-env", default="", help="Read webhook auth from this environment variable")
    p_bot_register.add_argument("--webhook-auth-file", default="", help="Read webhook auth from this file")
    p_bot_register.add_argument("--webhook-auth-stdin", action="store_true", help="Read webhook auth from stdin")
    p_bot_register.add_argument(
        "--delete-auth-file",
        action="store_true",
        help="Delete --webhook-auth-file after reading (ignored FileNotFoundError)",
    )
    p_bot_list = bot_sub.add_parser("list", help="List registered bot webhooks")
    p_bot_remove = bot_sub.add_parser("remove", help="Remove a registered bot webhook")
    p_bot_remove.add_argument("owner_bot")
    p_bot.set_defaults(func=cmd_bot)

    p_report = sub.add_parser("report", help="Show project / task / agent-task reports")
    p_report.add_argument("--period", default="week", choices=["day", "week"])
    p_report.add_argument("--format", default="table", choices=["table", "json", "markdown"])
    p_report.add_argument("--export", action="store_true")
    p_report.set_defaults(func=cmd_report)

    p_migrate = sub.add_parser("migrate", help="Import external task sources")
    migrate_sub = p_migrate.add_subparsers(dest="migrate_command", required=True)
    p_feishu = migrate_sub.add_parser("feishu", help="Import Feishu Base work tables")
    p_feishu.add_argument("--base", default=migrate_feishu.DEFAULT_BASE)
    p_feishu.add_argument("--from-dir", dest="from_dir", default="")
    p_feishu.add_argument("--dry-run", action="store_true")
    p_feishu.add_argument("--include-inquiries", dest="include_inquiries", action="store_true", default=True)
    p_feishu.add_argument("--no-inquiries", dest="include_inquiries", action="store_false")
    p_feishu.add_argument("--json", action="store_true")
    p_migrate.set_defaults(func=cmd_migrate)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except BridgeError as exc:
        _print(exc.to_dict())
        return exc.exit_code
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
