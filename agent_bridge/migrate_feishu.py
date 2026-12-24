"""Idempotent Feishu Base importer for work tasks, subtasks, and inquiries."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

from agent_bridge import config, db, projects, work_tasks
from agent_bridge.errors import BridgeError

DEFAULT_BASE = "TMZ5bRjPoarf83sjlu3cS8dqn2f"
TABLE_WORK = "tblNsqcEOthkV8Sm"
TABLE_SUB = "tblRDQoXyxUg9P3C"
TABLE_INQUIRY = "tblXU3ooZFTWvtil"
SOURCE = "feishu"

STATUS_MAP = {
    "待办": "todo",
    "待澄清": "todo",
    "待排期": "todo",
    "已排期": "todo",
    "执行中": "in_progress",
    "进行中": "in_progress",
    "阻塞": "blocked",
    "待验收": "review",
    "待验证": "review",
    "已完成": "done",
    "完成": "done",
    "搁置": "on_hold",
    "已取消": "cancelled",
    "todo": "todo",
    "in_progress": "in_progress",
    "blocked": "blocked",
    "review": "review",
    "done": "done",
    "on_hold": "on_hold",
    "cancelled": "cancelled",
}

PRIORITY_MAP = {
    "紧急": "urgent",
    "高": "high",
    "普通": "normal",
    "低": "low",
    "urgent": "urgent",
    "high": "high",
    "normal": "normal",
    "low": "low",
}

TITLE_FIELDS = ("任务名称", "任务", "标题", "名称", "问讯", "待办", "主题", "title", "Name", "name")
STATUS_FIELDS = ("状态", "任务状态", "status", "Status")
PRIORITY_FIELDS = ("优先级", "priority", "Priority")
ASSIGNEE_FIELDS = ("负责人", "执行人", "处理人", "assignee", "Assignee")
DESC_FIELDS = ("描述", "任务描述", "说明", "详情", "description", "备注")
BODY_FIELDS = ("正文", "内容", "body")
DUE_FIELDS = ("截止日期", "截止时间", "到期日", "due_at", "Due")
LABEL_FIELDS = ("标签", "labels", "Tags")
TYPE_FIELDS = ("类型", "任务类型", "type")
PRIMARY_PROJECT_FIELDS = ("目标关联项目",)
SECONDARY_PROJECT_FIELDS = ("关联项目",)
PARENT_FIELDS = ("父任务", "所属任务", "工作任务", "关联工作任务", "主任务", "parent")
RELATED_FIELDS = ("关联任务", "相关任务", "依赖任务", "阻塞任务")
LINK_FIELDS = ("文档", "链接", "交付物", "结果链接", "来源链接", "MR", "Jira")
NO_FIELDS = ("编号", "序号", "No", "legacy_no")

FILE_CANDIDATES = {
    "work_tasks": ("work_tasks.json", "work_tasks.ndjson", f"{TABLE_WORK}.json", f"{TABLE_WORK}.ndjson"),
    "subtasks": ("subtasks.json", "subtasks.ndjson", f"{TABLE_SUB}.json", f"{TABLE_SUB}.ndjson"),
    "inquiries": ("inquiries.json", "inquiries.ndjson", f"{TABLE_INQUIRY}.json", f"{TABLE_INQUIRY}.ndjson"),
}

MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)]+)\)")
BARE_URL_RE = re.compile(r"https?://[^\s)>\]]+")


def map_status(raw: Any) -> Tuple[str, Optional[str]]:
    text = _scalar_text(raw)
    if not text:
        return "todo", None
    mapped = STATUS_MAP.get(text)
    if mapped:
        return mapped, text
    return "todo", text


def map_priority(raw: Any) -> str:
    text = _scalar_text(raw)
    if not text:
        return "normal"
    return PRIORITY_MAP.get(text, "normal")


def _scalar_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        parts = [_scalar_text(v) for v in value]
        return ",".join([p for p in parts if p])
    if isinstance(value, dict):
        for key in ("text", "name", "value", "title", "link"):
            if value.get(key):
                return str(value.get(key)).strip()
        return ""
    return str(value).strip()


def _first_field(fields: Dict[str, Any], names: Sequence[str]) -> Any:
    for name in names:
        if name in fields and fields[name] not in (None, "", [], {}):
            return fields[name]
    lower = {str(k).lower(): v for k, v in fields.items()}
    for name in names:
        value = lower.get(name.lower())
        if value not in (None, "", [], {}):
            return value
    return None


def _as_datetime(value: Any) -> Optional[str]:
    if value in (None, "", [], {}):
        return None
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 10**12:
            ts = ts / 1000.0
        import datetime

        return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
    text = _scalar_text(value)
    if not text:
        return None
    text = text.replace("T", " ").replace("Z", "")
    if "+" in text[10:]:
        text = text.split("+", 1)[0].strip()
    return text[:19]


def extract_links(value: Any) -> List[Dict[str, str]]:
    found: List[Dict[str, str]] = []

    def add(title: str, url: str) -> None:
        url = (url or "").strip()
        if not url:
            return
        for item in found:
            if item["url"] == url:
                return
        found.append({"title": (title or "").strip() or url, "url": url})

    def walk(node: Any) -> None:
        if node is None:
            return
        if isinstance(node, str):
            for match in MD_LINK_RE.finditer(node):
                add(match.group(1), match.group(2))
            if not MD_LINK_RE.search(node):
                for match in BARE_URL_RE.finditer(node):
                    add(node.strip() if node.strip() == match.group(0) else match.group(0), match.group(0))
            return
        if isinstance(node, dict):
            url = str(node.get("link") or node.get("url") or node.get("href") or "").strip()
            title = str(node.get("text") or node.get("title") or node.get("name") or "").strip()
            if url:
                add(title, url)
            for key in ("link", "url", "text", "value"):
                if key in node and not url:
                    walk(node.get(key))
            return
        if isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    walk(value)
    return found


def extract_record_ids(value: Any) -> List[str]:
    ids: List[str] = []

    def walk(node: Any) -> None:
        if node is None:
            return
        if isinstance(node, str):
            text = node.strip()
            if text.startswith("rec"):
                ids.append(text)
            return
        if isinstance(node, dict):
            rid = str(node.get("id") or node.get("record_id") or node.get("recordId") or "").strip()
            if rid:
                ids.append(rid)
            for key in ("link_record_ids", "record_ids", "ids"):
                if key in node:
                    walk(node.get(key))
            return
        if isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    walk(value)
    out = []
    seen = set()
    for rid in ids:
        if rid not in seen:
            seen.add(rid)
            out.append(rid)
    return out


def extract_people(value: Any) -> Optional[str]:
    if value in (None, "", [], {}):
        return None
    if isinstance(value, str):
        return value.strip() or None
    names = []
    if isinstance(value, dict):
        value = [value]
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                name = str(item.get("name") or item.get("en_name") or item.get("id") or "").strip()
                if name:
                    names.append(name)
            elif item:
                names.append(str(item).strip())
    return ", ".join(names) if names else None


def extract_labels(value: Any) -> List[str]:
    if value in (None, "", [], {}):
        return []
    if isinstance(value, str):
        return [p.strip() for p in re.split(r"[,，]", value) if p.strip()]
    if isinstance(value, list):
        out = []
        for item in value:
            text = _scalar_text(item)
            if text:
                out.append(text)
        return out
    text = _scalar_text(value)
    return [text] if text else []


def _record_id(record: Dict[str, Any]) -> str:
    return str(record.get("record_id") or record.get("id") or record.get("recordId") or "").strip()


def _fields(record: Dict[str, Any]) -> Dict[str, Any]:
    fields = record.get("fields")
    if isinstance(fields, dict):
        return fields
    skip = {"record_id", "id", "recordId", "fields"}
    return {k: v for k, v in record.items() if k not in skip}


def load_records_file(path: str) -> List[Dict[str, Any]]:
    if not os.path.isfile(path):
        return []
    with open(path, "r", encoding="utf-8") as fh:
        raw = fh.read()
    text = raw.strip()
    if not text:
        return []
    if path.endswith(".ndjson") or ("\n" in text and not text.startswith("{") and not text.startswith("[")):
        records = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            records.append(json.loads(line))
        return [_normalize_record(r) for r in records]
    data = json.loads(text)
    items: Any
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        items = (
            data.get("items")
            or data.get("records")
            or data.get("data")
            or []
        )
        if isinstance(items, dict):
            items = items.get("items") or items.get("records") or []
    else:
        items = []
    if not isinstance(items, list):
        raise BridgeError("bad_args", f"unrecognized records JSON in {path}", exit_code=2)
    return [_normalize_record(r) for r in items if isinstance(r, dict)]


def _normalize_record(record: Dict[str, Any]) -> Dict[str, Any]:
    rid = _record_id(record)
    fields = _fields(record)
    if not rid:
        rid = str(fields.get("record_id") or "")
    return {"record_id": rid, "fields": fields}


def _find_table_file(directory: str, names: Sequence[str]) -> Optional[str]:
    for name in names:
        path = os.path.join(directory, name)
        if os.path.isfile(path):
            return path
    return None


def load_from_dir(directory: str, include_inquiries: bool = True) -> Dict[str, List[Dict[str, Any]]]:
    if not os.path.isdir(directory):
        raise BridgeError("bad_args", f"from-dir not found: {directory}", exit_code=2)
    work_path = _find_table_file(directory, FILE_CANDIDATES["work_tasks"])
    sub_path = _find_table_file(directory, FILE_CANDIDATES["subtasks"])
    inq_path = _find_table_file(directory, FILE_CANDIDATES["inquiries"])
    if not work_path:
        raise BridgeError("bad_args", f"work_tasks.json not found in {directory}", exit_code=2)
    data = {
        "work_tasks": load_records_file(work_path),
        "subtasks": load_records_file(sub_path) if sub_path else [],
        "inquiries": load_records_file(inq_path) if include_inquiries and inq_path else [],
    }
    return data


def _which_lark() -> str:
    path = shutil.which("lark-cli") or shutil.which("lark")
    if not path:
        raise BridgeError("prereq", "lark-cli not found; use --from-dir for offline import", exit_code=3, http_status=503)
    return path


def _run_lark(args: List[str], cwd: Optional[str] = None) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        args,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return proc


def fetch_live(base: str, dest_dir: str) -> Dict[str, str]:
    cli = _which_lark()
    os.makedirs(dest_dir, exist_ok=True)
    mapping = {
        "work_tasks": TABLE_WORK,
        "subtasks": TABLE_SUB,
        "inquiries": TABLE_INQUIRY,
    }
    written = {}
    for name, table_id in mapping.items():
        ndjson = os.path.join(dest_dir, f"{name}.ndjson")
        json_path = os.path.join(dest_dir, f"{name}.json")
        offset = 0
        records: List[Dict[str, Any]] = []
        while True:
            cmd = [
                cli,
                "base",
                "+record-list",
                "--base-token",
                base,
                "--table-id",
                table_id,
                "--offset",
                str(offset),
                "--limit",
                "2000",
                "--format",
                "ndjson",
                "--output",
                ndjson,
                "--as",
                "user",
            ]
            proc = _run_lark(cmd)
            if proc.returncode != 0:
                # Fallback: json stdout without --as user
                cmd_json = [
                    cli,
                    "base",
                    "+record-list",
                    "--base-token",
                    base,
                    "--table-id",
                    table_id,
                    "--offset",
                    str(offset),
                    "--limit",
                    "200",
                    "--format",
                    "json",
                ]
                proc = _run_lark(cmd_json)
                if proc.returncode != 0:
                    raise BridgeError(
                        "prereq",
                        f"lark-cli export failed for {table_id}: {(proc.stderr or proc.stdout).strip()}",
                        exit_code=3,
                        http_status=503,
                    )
                chunk = load_records_payload(proc.stdout)
                records.extend(chunk)
                if len(chunk) < 200:
                    break
                offset += len(chunk)
                continue
            chunk = load_records_file(ndjson) if os.path.isfile(ndjson) else load_records_payload(proc.stdout)
            records.extend(chunk)
            manifest_path = ndjson.replace(".ndjson", ".manifest.json")
            has_more = False
            next_offset = offset + len(chunk)
            if os.path.isfile(manifest_path):
                try:
                    with open(manifest_path, "r", encoding="utf-8") as fh:
                        manifest = json.load(fh)
                    has_more = bool(manifest.get("has_more"))
                    if manifest.get("next_offset") is not None:
                        next_offset = int(manifest.get("next_offset"))
                except (OSError, json.JSONDecodeError, TypeError, ValueError):
                    has_more = len(chunk) >= 2000
            else:
                has_more = len(chunk) >= 2000
            if not has_more:
                break
            offset = next_offset
        with open(json_path, "w", encoding="utf-8") as fh:
            json.dump({"items": records}, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        written[name] = json_path
    return written


def load_records_payload(raw: str) -> List[Dict[str, Any]]:
    text = (raw or "").strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        records = []
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("{"):
                records.append(_normalize_record(json.loads(line)))
        return records
    if isinstance(data, list):
        return [_normalize_record(r) for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        items = data.get("items") or data.get("records") or data.get("data") or []
        if isinstance(items, dict):
            items = items.get("items") or items.get("records") or []
        if isinstance(items, list):
            return [_normalize_record(r) for r in items if isinstance(r, dict)]
    return []


def backup_db() -> Optional[str]:
    src = config.db_path()
    if not os.path.isfile(src):
        return None
    dest = src + ".bak-feishu-" + db.now_local().replace(" ", "T").replace(":", "")
    shutil.copy2(src, dest)
    return dest


def _lookup_migration(source_table: str, record_id: str, path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    con = db.connect(path)
    try:
        row = con.execute(
            "SELECT * FROM migration_sources WHERE source=? AND source_table=? AND source_record_id=?",
            (SOURCE, source_table, record_id),
        ).fetchone()
        return db.row_to_dict(row)
    finally:
        con.close()


def _record_migration(
    source_table: str,
    record_id: str,
    target_kind: str,
    target_id: str,
    path: Optional[str] = None,
) -> None:
    con = db.connect(path)
    try:
        con.execute(
            "INSERT OR IGNORE INTO migration_sources"
            "(source, source_table, source_record_id, target_kind, target_id, imported_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (SOURCE, source_table, record_id, target_kind, target_id, db.now_local()),
        )
    finally:
        con.close()


def _project_url_key(url: str) -> str:
    parsed = urlparse(url)
    return (parsed.scheme + "://" + parsed.netloc + parsed.path).rstrip("/")


def _ensure_project_for_link(
    link: Dict[str, str],
    url_index: Dict[str, str],
    dry_run: bool,
    stats: Dict[str, Any],
    path: Optional[str] = None,
) -> Optional[str]:
    url = link["url"]
    key = _project_url_key(url)
    if key in url_index:
        return url_index[key]
    existing = projects.find_project_by_link_url(url, path=path)
    if existing:
        url_index[key] = existing["project_id"]
        stats["projects_skipped"] += 1
        return existing["project_id"]
    title = link.get("title") or url
    stats["projects_imported"] += 1
    if dry_run:
        fake_id = f"P-dry-{stats['projects_imported']}"
        url_index[key] = fake_id
        return fake_id
    created = projects.create_project(
        {
            "name": title,
            "status": "active",
            "description": url,
            "links": [{"kind": "source", "title": title, "url": url}],
        },
        path=path,
    )
    project_id = created["project_id"]
    url_index[key] = project_id
    _record_migration("projects", key, "project", project_id, path=path)
    return project_id


def _collect_project_links(records: Iterable[Dict[str, Any]]) -> List[Dict[str, str]]:
    found: List[Dict[str, str]] = []
    seen = set()
    for record in records:
        fields = record.get("fields") or {}
        for name in PRIMARY_PROJECT_FIELDS + SECONDARY_PROJECT_FIELDS:
            for link in extract_links(fields.get(name)):
                key = _project_url_key(link["url"])
                if key in seen:
                    continue
                seen.add(key)
                found.append(link)
    return found


def _task_fields_from_record(record: Dict[str, Any], source_kind: str) -> Dict[str, Any]:
    fields = record.get("fields") or {}
    status, legacy = map_status(_first_field(fields, STATUS_FIELDS))
    title = _scalar_text(_first_field(fields, TITLE_FIELDS)) or record.get("record_id") or "untitled"
    payload = {
        "title": title,
        "status": status,
        "legacy_status": legacy,
        "priority": map_priority(_first_field(fields, PRIORITY_FIELDS)),
        "assignee": extract_people(_first_field(fields, ASSIGNEE_FIELDS)),
        "description": _scalar_text(_first_field(fields, DESC_FIELDS)) or None,
        "body": _scalar_text(_first_field(fields, BODY_FIELDS)) or None,
        "due_at": _as_datetime(_first_field(fields, DUE_FIELDS)),
        "type": _scalar_text(_first_field(fields, TYPE_FIELDS)) or None,
        "legacy_no": _scalar_text(_first_field(fields, NO_FIELDS)) or None,
        "source": SOURCE,
        "source_kind": source_kind,
        "legacy_meta": json.dumps(fields, ensure_ascii=False),
        "labels": extract_labels(_first_field(fields, LABEL_FIELDS)),
        "created_by": "feishu-migrate",
    }
    return payload


def _primary_secondary_projects(fields: Dict[str, Any]) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    primary = extract_links(_first_field(fields, PRIMARY_PROJECT_FIELDS))
    secondary = extract_links(_first_field(fields, SECONDARY_PROJECT_FIELDS))
    if not primary and secondary:
        return secondary, []
    if primary and secondary:
        primary_keys = {_project_url_key(x["url"]) for x in primary}
        secondary_diff = [x for x in secondary if _project_url_key(x["url"]) not in primary_keys]
        return primary, secondary_diff
    return primary, []


def _status_counts(records: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for record in records:
        raw = _scalar_text(_first_field(record.get("fields") or {}, STATUS_FIELDS)) or "(empty)"
        counts[raw] = counts.get(raw, 0) + 1
    return counts


def _imported_status_counts(path: Optional[str] = None) -> Dict[str, int]:
    con = db.connect(path)
    try:
        rows = con.execute(
            "SELECT status, COUNT(*) AS n FROM work_tasks WHERE source=? GROUP BY status",
            (SOURCE,),
        ).fetchall()
        return {row["status"]: int(row["n"]) for row in rows}
    finally:
        con.close()


def _import_one_task(
    record: Dict[str, Any],
    source_table: str,
    source_kind: str,
    url_index: Dict[str, str],
    id_map: Dict[str, str],
    dry_run: bool,
    stats: Dict[str, Any],
    parent_task_id: Optional[str] = None,
    path: Optional[str] = None,
) -> Optional[str]:
    record_id = record.get("record_id") or ""
    if not record_id:
        stats["skipped"] += 1
        stats["notes"].append("record missing record_id")
        return None
    existing = _lookup_migration(source_table, record_id, path=path)
    if existing:
        stats["skipped"] += 1
        id_map[record_id] = existing["target_id"]
        return existing["target_id"]
    fields = record.get("fields") or {}
    payload = _task_fields_from_record(record, source_kind=source_kind)
    primary, secondary = _primary_secondary_projects(fields)
    project_id = None
    if primary:
        project_id = url_index.get(_project_url_key(primary[0]["url"]))
        if not project_id:
            project_id = _ensure_project_for_link(primary[0], url_index, dry_run, stats, path=path)
    payload["project_id"] = project_id if project_id and not str(project_id).startswith("P-dry-") else (
        None if dry_run else project_id
    )
    if parent_task_id:
        payload["parent_task_id"] = parent_task_id
    extra_links = []
    for link in primary[1:]:
        extra_links.append({"kind": "related_project", "title": link["title"], "url": link["url"]})
    for link in secondary:
        extra_links.append({"kind": "related_project", "title": link["title"], "url": link["url"]})
    for name in LINK_FIELDS:
        for link in extract_links(fields.get(name)):
            extra_links.append({"kind": "doc", "title": link["title"], "url": link["url"]})
    if extra_links:
        payload["links"] = extra_links
    stats["imported"] += 1
    mapped_status = payload["status"]
    stats["mapped_status"][mapped_status] = stats["mapped_status"].get(mapped_status, 0) + 1
    if dry_run:
        fake = f"T-dry-{stats['imported']}"
        id_map[record_id] = fake
        return fake
    created = work_tasks.create_work_task(payload, path=path)
    task_id = created["task_id"]
    id_map[record_id] = task_id
    _record_migration(source_table, record_id, "task", task_id, path=path)
    stats["samples"].append({"record_id": record_id, "task_id": task_id, "title": payload["title"], "status": payload["status"]})
    return task_id


def _resolve_parent(
    record: Dict[str, Any],
    id_map: Dict[str, str],
    path: Optional[str] = None,
) -> Optional[str]:
    fields = record.get("fields") or {}
    parent_ids = extract_record_ids(_first_field(fields, PARENT_FIELDS))
    if not parent_ids:
        # maybe the parent is stored as a title match later
        return None
    parent_rec = parent_ids[0]
    parent_task_id = id_map.get(parent_rec)
    if not parent_task_id:
        mapped = _lookup_migration(TABLE_WORK, parent_rec, path=path) or _lookup_migration(
            "work_tasks", parent_rec, path=path
        )
        if mapped:
            parent_task_id = mapped["target_id"]
    if not parent_task_id or str(parent_task_id).startswith("T-dry-"):
        return parent_task_id
    parent = work_tasks.get_work_task_row(parent_task_id, path=path)
    if parent and parent.get("parent_task_id"):
        return parent.get("parent_task_id")
    return parent_task_id


def _import_relations(
    records: Sequence[Dict[str, Any]],
    source_table: str,
    id_map: Dict[str, str],
    dry_run: bool,
    stats: Dict[str, Any],
    path: Optional[str] = None,
) -> None:
    for record in records:
        rec_id = record.get("record_id") or ""
        task_id = id_map.get(rec_id)
        if not task_id:
            continue
        related_ids = extract_record_ids(_first_field(record.get("fields") or {}, RELATED_FIELDS))
        for related_rec in related_ids:
            related_task = id_map.get(related_rec)
            if not related_task:
                mapped = (
                    _lookup_migration(TABLE_WORK, related_rec, path=path)
                    or _lookup_migration("work_tasks", related_rec, path=path)
                    or _lookup_migration(TABLE_SUB, related_rec, path=path)
                    or _lookup_migration("subtasks", related_rec, path=path)
                )
                related_task = mapped["target_id"] if mapped else None
            if not related_task or related_task == task_id:
                continue
            stats["relations"] += 1
            if dry_run or str(task_id).startswith("T-dry-") or str(related_task).startswith("T-dry-"):
                continue
            work_tasks.add_relation(task_id, related_task, kind="related", path=path)


def verification_report(stats: Dict[str, Any]) -> str:
    lines = [
        "# Feishu migration verification",
        "",
        f"- dry_run: {stats.get('dry_run')}",
        f"- include_inquiries: {stats.get('include_inquiries')}",
        f"- backup: {stats.get('backup') or '(none)'}",
        "",
        "## Source vs imported",
        "",
        f"- work_tasks source: {stats['source_counts']['work_tasks']} imported={stats['tables']['work_tasks']['imported']} skipped={stats['tables']['work_tasks']['skipped']}",
        f"- subtasks source: {stats['source_counts']['subtasks']} imported={stats['tables']['subtasks']['imported']} skipped={stats['tables']['subtasks']['skipped']}",
        f"- inquiries source: {stats['source_counts']['inquiries']} imported={stats['tables']['inquiries']['imported']} skipped={stats['tables']['inquiries']['skipped']}",
        f"- projects imported: {stats['projects_imported']} skipped: {stats['projects_skipped']}",
        f"- parent-child links: {stats['parent_child']}",
        f"- relations: {stats['relations']}",
        "",
        "## Status counts before (source raw)",
        "",
    ]
    for table, counts in stats["source_status"].items():
        lines.append(f"### {table}")
        if counts:
            for key, n in sorted(counts.items()):
                lines.append(f"- {key}: {n}")
        else:
            lines.append("- (none)")
        lines.append("")
    lines.extend(["## Status counts after (canonical)", ""])
    after = stats.get("after_status") or {}
    if after:
        for key, n in sorted(after.items()):
            lines.append(f"- {key}: {n}")
    else:
        for key, n in sorted((stats.get("mapped_status") or {}).items()):
            lines.append(f"- {key}: {n}")
    lines.extend(["", f"- project count: {stats.get('project_count', 0)}", "", "## Sample check", ""])
    samples = stats.get("samples") or []
    if samples:
        for item in samples[:8]:
            lines.append(
                f"- {item.get('record_id')} → {item.get('task_id')} {item.get('title')} [{item.get('status')}]"
            )
    else:
        lines.append("- (none)")
    if stats.get("notes"):
        lines.extend(["", "## Notes", ""])
        for note in stats["notes"]:
            lines.append(f"- {note}")
    return "\n".join(lines) + "\n"


def migrate(
    from_dir: str = "",
    base: str = DEFAULT_BASE,
    dry_run: bool = False,
    include_inquiries: bool = True,
    path: Optional[str] = None,
) -> Dict[str, Any]:
    db.init_db(path)
    tmp_dir = None
    backup = None
    source_dir = from_dir
    if not source_dir:
        tmp_dir = tempfile.mkdtemp(prefix="agent-bridge-feishu-")
        fetch_live(base or DEFAULT_BASE, tmp_dir)
        source_dir = tmp_dir
        if not dry_run:
            backup = backup_db()
    try:
        data = load_from_dir(source_dir, include_inquiries=include_inquiries)
        stats: Dict[str, Any] = {
            "ok": True,
            "dry_run": dry_run,
            "include_inquiries": include_inquiries,
            "backup": backup,
            "source_counts": {
                "work_tasks": len(data["work_tasks"]),
                "subtasks": len(data["subtasks"]),
                "inquiries": len(data["inquiries"]),
            },
            "source_status": {
                "work_tasks": _status_counts(data["work_tasks"]),
                "subtasks": _status_counts(data["subtasks"]),
                "inquiries": _status_counts(data["inquiries"]),
            },
            "tables": {
                "work_tasks": {"imported": 0, "skipped": 0},
                "subtasks": {"imported": 0, "skipped": 0},
                "inquiries": {"imported": 0, "skipped": 0},
            },
            "imported": 0,
            "skipped": 0,
            "projects_imported": 0,
            "projects_skipped": 0,
            "parent_child": 0,
            "relations": 0,
            "mapped_status": {},
            "samples": [],
            "notes": [],
        }

        url_index: Dict[str, str] = {}
        all_records = list(data["work_tasks"]) + list(data["subtasks"]) + list(data["inquiries"])
        for link in _collect_project_links(all_records):
            _ensure_project_for_link(link, url_index, dry_run, stats, path=path)

        id_map: Dict[str, str] = {}

        def _run_table(name: str, records: List[Dict[str, Any]], source_table: str, source_kind: str, with_parent: bool) -> None:
            before_imported = stats["imported"]
            before_skipped = stats["skipped"]
            for record in records:
                parent_id = _resolve_parent(record, id_map, path=path) if with_parent else None
                if with_parent and parent_id:
                    stats["parent_child"] += 1
                _import_one_task(
                    record,
                    source_table=source_table,
                    source_kind=source_kind,
                    url_index=url_index,
                    id_map=id_map,
                    dry_run=dry_run,
                    stats=stats,
                    parent_task_id=None if (parent_id and str(parent_id).startswith("T-dry-") and not dry_run) else parent_id,
                    path=path,
                )
            stats["tables"][name]["imported"] = stats["imported"] - before_imported
            stats["tables"][name]["skipped"] = stats["skipped"] - before_skipped

        _run_table("work_tasks", data["work_tasks"], TABLE_WORK, "飞书工作任务", False)
        # also index friendly table names used in fixtures
        for record in data["work_tasks"]:
            rid = record.get("record_id")
            if rid and rid in id_map and not dry_run:
                _record_migration("work_tasks", rid, "task", id_map[rid], path=path)
        _run_table("subtasks", data["subtasks"], TABLE_SUB, "飞书子任务", True)
        for record in data["subtasks"]:
            rid = record.get("record_id")
            if rid and rid in id_map and not dry_run:
                _record_migration("subtasks", rid, "task", id_map[rid], path=path)
        _import_relations(data["work_tasks"], TABLE_WORK, id_map, dry_run, stats, path=path)
        _import_relations(data["subtasks"], TABLE_SUB, id_map, dry_run, stats, path=path)
        if include_inquiries:
            _run_table("inquiries", data["inquiries"], TABLE_INQUIRY, "飞书会话", False)
            for record in data["inquiries"]:
                rid = record.get("record_id")
                if rid and rid in id_map and not dry_run:
                    _record_migration("inquiries", rid, "task", id_map[rid], path=path)
            _import_relations(data["inquiries"], TABLE_INQUIRY, id_map, dry_run, stats, path=path)

        if dry_run:
            stats["project_count"] = stats["projects_imported"] + stats["projects_skipped"]
            stats["after_status"] = dict(stats["mapped_status"])
        else:
            con = db.connect(path)
            try:
                row = con.execute("SELECT COUNT(*) AS n FROM projects").fetchone()
                stats["project_count"] = int(row["n"] if row else 0)
            finally:
                con.close()
            stats["after_status"] = _imported_status_counts(path=path)
        report = verification_report(stats)
        stats["report"] = report
        return stats
    finally:
        if tmp_dir:
            shutil.rmtree(tmp_dir, ignore_errors=True)
