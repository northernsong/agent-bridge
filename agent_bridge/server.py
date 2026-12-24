"""Local HTTP + SSE server. Loopback only in v1."""

from __future__ import annotations

import json
import mimetypes
import os
import posixpath
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

from agent_bridge import config, core, db, projects, reports, repos, roster, work_tasks
from agent_bridge.errors import BridgeError

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


def _json_bytes(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def _alias_agent_tasks(path: str) -> str:
    if path == "/agent-tasks":
        return "/tasks"
    if path.startswith("/agent-tasks/"):
        return "/tasks/" + path[len("/agent-tasks/") :]
    return path


def _body_notify_enabled(body: Dict[str, Any]) -> bool:
    if "notify_enabled" in body:
        value = body.get("notify_enabled")
        if value in (0, False, "0", "false", "False", "no", "off", None, ""):
            return False
        return bool(value)
    if body.get("no_webhook") in (True, 1, "1", "true", "True", "yes", "on"):
        return False
    return True


def _body_work_task_id(body: Dict[str, Any]) -> str:
    wid = str(body.get("work_task_id") or "").strip()
    if wid:
        return wid
    tid = str(body.get("task_id") or "").strip()
    if tid.startswith("T-"):
        return tid
    return ""


class BridgeHandler(BaseHTTPRequestHandler):
    server_version = "agent-bridge/0.1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        sys_stderr = __import__("sys").stderr
        sys_stderr.write("%s - %s\n" % (self.log_date_time_string(), fmt % args))

    def _send(self, status: int, body: bytes, content_type: str, extra: Optional[Dict[str, str]] = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        if extra:
            for key, value in extra.items():
                self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status: int, payload: Any) -> None:
        self._send(status, _json_bytes(payload), "application/json; charset=utf-8")

    def _read_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise BridgeError("bad_json", str(exc), exit_code=2, http_status=400)
        if data is None:
            return {}
        if not isinstance(data, dict):
            raise BridgeError("bad_json", "JSON body must be an object", exit_code=2, http_status=400)
        return data

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,PUT,PATCH,DELETE,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_GET(self) -> None:  # noqa: N802
        try:
            self._dispatch_get()
        except BridgeError as exc:
            self._send_json(exc.http_status, exc.to_dict())
        except Exception as exc:
            traceback.print_exc()
            self._send_json(500, {"ok": False, "error": "internal", "message": str(exc)})

    def do_POST(self) -> None:  # noqa: N802
        try:
            self._dispatch_post()
        except BridgeError as exc:
            self._send_json(exc.http_status, exc.to_dict())
        except Exception as exc:
            traceback.print_exc()
            self._send_json(500, {"ok": False, "error": "internal", "message": str(exc)})

    def do_PUT(self) -> None:  # noqa: N802
        try:
            self._dispatch_put()
        except BridgeError as exc:
            self._send_json(exc.http_status, exc.to_dict())
        except Exception as exc:
            traceback.print_exc()
            self._send_json(500, {"ok": False, "error": "internal", "message": str(exc)})

    def do_PATCH(self) -> None:  # noqa: N802
        try:
            self._dispatch_patch()
        except BridgeError as exc:
            self._send_json(exc.http_status, exc.to_dict())
        except Exception as exc:
            traceback.print_exc()
            self._send_json(500, {"ok": False, "error": "internal", "message": str(exc)})

    def do_DELETE(self) -> None:  # noqa: N802
        try:
            self._dispatch_delete()
        except BridgeError as exc:
            self._send_json(exc.http_status, exc.to_dict())
        except Exception as exc:
            traceback.print_exc()
            self._send_json(500, {"ok": False, "error": "internal", "message": str(exc)})

    def _dispatch_get(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        path = _alias_agent_tasks(path)
        query = parse_qs(parsed.query)

        if path in ("/", "/index.html"):
            self._serve_dashboard()
            return
        if path in ("/office", "/office.html"):
            self._serve_office()
            return
        if path == "/health":
            self._send_json(200, core.health())
            return
        if path == "/config":
            self._send_json(200, {"ok": True, **config.public_config()})
            return
        if path == "/bot-webhooks":
            self._send_json(200, config.bot_webhooks_status())
            return
        if path == "/summary":
            self._send_json(200, core.summary())
            return
        if path == "/roster":
            include_archived = (query.get("include_archived") or ["0"])[0] in ("1", "true", "yes")
            self._send_json(200, roster.get_roster(include_archived=include_archived))
            return
        if path == "/repos":
            refresh = (query.get("refresh") or ["0"])[0] in ("1", "true", "yes")
            q = (query.get("q") or [""])[0]
            self._send_json(200, repos.list_repos(refresh=refresh, query=q))
            return
        if path == "/tasks":
            owner = (query.get("owner_bot") or [""])[0]
            running = (query.get("running") or ["0"])[0] in ("1", "true", "yes")
            tail = int((query.get("tail") or ["0"])[0] or 0)
            self._send_json(200, {"ok": True, "tasks": core.status(owner_bot=owner, running_only=running, tail=tail)})
            return
        if path == "/events":
            self._sse_events()
            return
        if path.startswith("/tasks/"):
            parts = [p for p in path.split("/") if p]
            if len(parts) == 2:
                tail = int((query.get("tail") or ["0"])[0] or 0)
                self._send_json(200, core.status(task_id=parts[1], tail=tail))
                return
            if len(parts) == 3 and parts[2] == "logs":
                follow = (query.get("follow") or ["1"])[0] not in ("0", "false")
                accept = self.headers.get("Accept", "")
                if follow or "text/event-stream" in accept:
                    self._sse_logs(parts[1])
                else:
                    task = core.status(task_id=parts[1], tail=int((query.get("tail") or ["200"])[0] or 200))
                    self._send_json(200, {"ok": True, "task_id": parts[1], "log_tail": task.get("log_tail") or []})
                return
            if len(parts) == 3 and parts[2] == "events":
                task = db.get_task(parts[1])
                if not task:
                    raise BridgeError("not_found", "task not found", exit_code=5, http_status=404)
                self._send_json(200, {"ok": True, "events": db.list_events(parts[1])})
                return
        if path.startswith("/web/"):
            self._serve_static(path[len("/web/") :])
            return
        if self._dispatch_domain_get(path, query):
            return
        raise BridgeError("not_found", f"no route for {path}", exit_code=5, http_status=404)

    def _dispatch_post(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        path = _alias_agent_tasks(path)
        body = self._read_json()

        if path == "/roster":
            result = roster.write_roster(body.get("roster") if "roster" in body else body)
            enriched = roster.get_roster(include_archived=True)
            result["bots"] = enriched.get("bots")
            result["counts"] = enriched.get("counts")
            result["performance_meta"] = enriched.get("performance_meta")
            self._send_json(200, result)
            return

        if path == "/repos/worktrees/remove":
            result = repos.remove_worktree(
                repo_path=str(body.get("repo_path") or ""),
                worktree_path=str(body.get("worktree_path") or ""),
                force=bool(body.get("force")),
            )
            self._send_json(200, result)
            return

        if path == "/repos/worktrees/prune":
            result = repos.prune_worktrees(repo_path=str(body.get("repo_path") or ""))
            self._send_json(200, result)
            return

        if path == "/tasks":
            result = core.dispatch(
                owner_bot=str(body.get("owner_bot") or ""),
                repo=str(body.get("repo") or body.get("repo_path") or ""),
                prompt=body.get("prompt"),
                prompt_file=body.get("prompt_file"),
                cli=str(body.get("cli") or "codex"),
                model=str(body.get("model") or ""),
                scenario=str(body.get("scenario") or "dev"),
                worktree=str(body.get("worktree") or "new"),
                branch=str(body.get("branch") or ""),
                worktree_name=str(body.get("worktree_name") or ""),
                permission=str(body.get("permission") or "default"),
                approval_policy=str(body.get("approval_policy") or ""),
                purpose=str(body.get("purpose") or ""),
                dry_run=bool(body.get("dry_run")),
                work_task_id=_body_work_task_id(body),
                notify_enabled=_body_notify_enabled(body),
            )
            self._send_json(200, result)
            return

        if path.startswith("/tasks/"):
            parts = [p for p in path.split("/") if p]
            if len(parts) == 3 and parts[2] == "resume":
                result = core.resume(
                    task_id=parts[1],
                    prompt=body.get("prompt"),
                    prompt_file=body.get("prompt_file"),
                    model=str(body.get("model") or ""),
                    approval_policy=str(body.get("approval_policy") or ""),
                )
                self._send_json(200, result)
                return
            if len(parts) == 3 and parts[2] == "reply":
                action = str(body.get("action") or "")
                if body.get("approve"):
                    action = "approve"
                elif body.get("approve_session"):
                    action = "approve_session"
                elif body.get("deny"):
                    action = "deny"
                elif body.get("answer") is not None and not action:
                    action = "answer"
                if not action and "result" in body:
                    action = "raw"
                raw_json = ""
                if action == "raw":
                    raw_json = json.dumps(body["result"]) if "result" in body else str(body.get("json") or "")
                result = core.reply(
                    parts[1],
                    action=action,
                    answer=str(body.get("answer") or body.get("text") or ""),
                    raw_json=raw_json,
                )
                self._send_json(200, result)
                return
            if len(parts) == 3 and parts[2] == "stop":
                result = core.stop(parts[1], force=bool(body.get("force")))
                self._send_json(200, result)
                return
        if path == "/bot-webhooks":
            self._send_json(200, _upsert_bot_webhook(body))
            return
        if path == "/bot-webhooks/fallback":
            self._send_json(200, _update_fallback_webhook(body))
            return
        if self._dispatch_domain_post(path, body):
            return
        raise BridgeError("not_found", f"no route for {path}", exit_code=5, http_status=404)

    def _dispatch_put(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        body = self._read_json()
        if path == "/roster":
            result = roster.write_roster(body.get("roster") if "roster" in body else body)
            enriched = roster.get_roster(include_archived=True)
            result["bots"] = enriched.get("bots")
            result["counts"] = enriched.get("counts")
            result["performance_meta"] = enriched.get("performance_meta")
            self._send_json(200, result)
            return
        if path == "/bot-webhooks":
            self._send_json(200, _upsert_bot_webhook(body))
            return
        if path == "/bot-webhooks/fallback":
            self._send_json(200, _update_fallback_webhook(body))
            return
        raise BridgeError("not_found", f"no route for {path}", exit_code=5, http_status=404)

    def _dispatch_patch(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        body = self._read_json()
        parts = [p for p in path.split("/") if p]
        if len(parts) == 2 and parts[0] == "projects":
            self._send_json(200, projects.update_project(parts[1], body))
            return
        if len(parts) == 2 and parts[0] == "work-tasks":
            self._send_json(200, work_tasks.update_work_task(parts[1], body))
            return
        raise BridgeError("not_found", f"no route for {path}", exit_code=5, http_status=404)

    def _dispatch_delete(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        parts = [p for p in path.split("/") if p]
        if len(parts) == 4 and parts[0] == "work-tasks" and parts[2] == "agent-tasks":
            self._send_json(200, work_tasks.unlink_agent_task(parts[1], parts[3]))
            return
        if len(parts) == 2 and parts[0] == "bot-webhooks":
            owner_bot = unquote(parts[1]).strip()
            if not owner_bot or owner_bot == "fallback":
                raise BridgeError("not_found", "bot webhook not found", exit_code=5, http_status=404)
            if not config.remove_bot_webhook(owner_bot):
                raise BridgeError("not_found", "bot webhook not found", exit_code=5, http_status=404)
            self._send_json(200, {"ok": True, "removed": owner_bot})
            return
        raise BridgeError("not_found", f"no route for {path}", exit_code=5, http_status=404)

    def _dispatch_domain_get(self, path: str, query: Dict[str, Any]) -> bool:
        def q(key: str, default: str = "") -> str:
            return (query.get(key) or [default])[0]

        if path == "/projects":
            items = projects.list_projects(status=q("status"), owner=q("owner"), q=q("q"))
            self._send_json(200, {"ok": True, "projects": items})
            return True
        if path.startswith("/projects/"):
            parts = [p for p in path.split("/") if p]
            if len(parts) == 2:
                self._send_json(200, projects.get_project(parts[1]))
                return True
        if path == "/work-tasks":
            parent = q("parent_task_id")
            payload = work_tasks.list_work_tasks(
                project_id=q("project_id"),
                status=q("status"),
                priority=q("priority"),
                label=q("label"),
                assignee=q("assignee"),
                parent_task_id=parent if "parent_task_id" in query else None,
                q=q("q"),
                source_kind=q("source_kind"),
                unassigned_project=q("unassigned_project") in ("1", "true", "yes"),
                group_by=q("group_by"),
            )
            self._send_json(200, payload)
            return True
        if path.startswith("/work-tasks/"):
            parts = [p for p in path.split("/") if p]
            if len(parts) == 2:
                self._send_json(200, work_tasks.get_work_task(parts[1]))
                return True
            if len(parts) == 3 and parts[2] == "activity":
                self._send_json(200, {"ok": True, "activity": work_tasks.list_activity(parts[1])})
                return True
        if path == "/reports/overview":
            self._send_json(200, reports.overview())
            return True
        if path == "/reports/tasks":
            self._send_json(200, reports.tasks_report())
            return True
        if path == "/reports/agent-tasks":
            self._send_json(200, reports.agent_tasks_report())
            return True
        if path == "/reports/export":
            period = q("period", "week") or "week"
            self._send_json(200, reports.export_markdown(period=period))
            return True
        return False

    def _dispatch_domain_post(self, path: str, body: Dict[str, Any]) -> bool:
        if path == "/projects":
            self._send_json(200, projects.create_project(body))
            return True
        if path == "/work-tasks":
            self._send_json(200, work_tasks.create_work_task(body))
            return True
        parts = [p for p in path.split("/") if p]
        if len(parts) == 3 and parts[0] == "work-tasks" and parts[2] == "dispatch":
            self._send_json(200, work_tasks.dispatch_for_work_task(parts[1], body))
            return True
        if len(parts) == 4 and parts[0] == "work-tasks" and parts[2] == "agent-tasks":
            self._send_json(200, work_tasks.link_agent_task(parts[1], parts[3], actor=body.get("actor")))
            return True
        if len(parts) == 3 and parts[0] == "work-tasks" and parts[2] == "activity":
            note = str(body.get("note") or body.get("detail") or body.get("text") or "")
            self._send_json(200, work_tasks.add_note(parts[1], note, actor=body.get("actor")))
            return True
        return False

    def _serve_dashboard(self) -> None:
        index = os.path.join(WEB_DIR, "index.html")
        with open(index, "rb") as fh:
            body = fh.read()
        self._send(200, body, "text/html; charset=utf-8")

    def _serve_office(self) -> None:
        path = os.path.join(WEB_DIR, "office.html")
        with open(path, "rb") as fh:
            body = fh.read()
        self._send(200, body, "text/html; charset=utf-8")

    def _serve_static(self, rel: str) -> None:
        rel = posixpath.normpath(rel).lstrip("/")
        if rel.startswith(".."):
            raise BridgeError("not_found", "invalid path", exit_code=5, http_status=404)
        path = os.path.join(WEB_DIR, rel)
        if not os.path.isfile(path):
            raise BridgeError("not_found", "file not found", exit_code=5, http_status=404)
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        with open(path, "rb") as fh:
            body = fh.read()
        self._send(200, body, ctype)

    def _begin_sse(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

    def _sse_write(self, event: str, data: Any) -> None:
        payload = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
        chunk = f"event: {event}\ndata: {payload}\n\n".encode("utf-8")
        self.wfile.write(chunk)
        self.wfile.flush()

    def _sse_logs(self, task_id: str) -> None:
        task = db.get_task(task_id)
        if not task:
            raise BridgeError("not_found", "task not found", exit_code=5, http_status=404)
        log_path = task.get("log_path") or os.path.join(config.logs_dir(), f"{task_id}.log")
        self._begin_sse()
        offset = 0
        idle = 0
        try:
            self._sse_write("hello", {"task_id": task_id, "log_path": log_path})
            while True:
                if os.path.isfile(log_path):
                    with open(log_path, "r", encoding="utf-8", errors="replace") as fh:
                        fh.seek(offset)
                        chunk = fh.read()
                        offset = fh.tell()
                    if chunk:
                        for line in chunk.splitlines():
                            self._sse_write("log", {"task_id": task_id, "line": line})
                        idle = 0
                    else:
                        idle += 1
                else:
                    idle += 1
                fresh = db.get_task(task_id) or task
                if idle % 4 == 0:
                    self._sse_write(
                        "status",
                        {
                            "task_id": task_id,
                            "status": fresh.get("status"),
                            "turn_no": fresh.get("turn_no"),
                        },
                    )
                if fresh.get("status") in config.TERMINAL_STATUSES and idle >= 4:
                    self._sse_write("end", {"task_id": task_id, "status": fresh.get("status")})
                    break
                time.sleep(0.4)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return

    def _sse_events(self) -> None:
        self._begin_sse()
        last = ""
        try:
            while True:
                core.reconcile_lost()
                payload = {
                    "health": {
                        "ok": True,
                        "runners_alive": core.health().get("runners_alive"),
                        "counts": db.counts_by_status(),
                    },
                    "tasks": core.status(),
                }
                blob = json.dumps(payload, ensure_ascii=False, sort_keys=True)
                if blob != last:
                    self._sse_write("snapshot", payload)
                    last = blob
                else:
                    self._sse_write("ping", {"t": int(time.time())})
                time.sleep(1.0)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return


def _webhook_write_error(exc: ValueError) -> BridgeError:
    return BridgeError("bad_args", str(exc), exit_code=2, http_status=400)


def _upsert_bot_webhook(body: Dict[str, Any]) -> Dict[str, Any]:
    owner_bot = str(body.get("owner_bot") or "")
    existing = owner_bot.strip() in config.list_bot_webhooks()
    flags = config.parse_webhook_write_flags(body, editing_existing=existing)
    try:
        return config.upsert_bot_webhook(
            owner_bot,
            str(body.get("url") or ""),
            flags["auth"],
            keep_existing_auth=flags["keep_existing_auth"],
            clear_auth=flags["clear_auth"],
        )
    except ValueError as exc:
        raise _webhook_write_error(exc) from exc


def _update_fallback_webhook(body: Dict[str, Any]) -> Dict[str, Any]:
    flags = config.parse_webhook_write_flags(body, editing_existing=True)
    try:
        return config.update_fallback_webhook(
            body.get("url") if "url" in body else None,
            flags["auth"],
            keep_existing_auth=flags["keep_existing_auth"],
            clear_auth=flags["clear_auth"],
            url_provided="url" in body,
        )
    except ValueError as exc:
        raise _webhook_write_error(exc) from exc


def serve(host: Optional[str] = None, port: Optional[int] = None) -> None:
    config.ensure_runtime_dirs()
    db.init_db()
    core.reconcile_lost()
    bind_host = host or config.host()
    bind_port = int(port or config.port())
    if bind_host not in ("127.0.0.1", "localhost", "::1"):
        raise BridgeError("bad_args", "v1 listens on loopback only", exit_code=2)
    httpd = ThreadingHTTPServer((bind_host, bind_port), BridgeHandler)
    httpd.daemon_threads = True
    print(f"agent-bridge listening on http://{bind_host}:{bind_port}/", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


def serve_in_thread(host: str, port: int) -> Tuple[ThreadingHTTPServer, threading.Thread]:
    config.ensure_runtime_dirs()
    db.init_db()
    httpd = ThreadingHTTPServer((host, port), BridgeHandler)
    httpd.daemon_threads = True
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, thread
