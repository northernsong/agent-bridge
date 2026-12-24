"""Runtime configuration from environment and local config file."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_CODEX_MODEL = "gpt-6.3-astra"
DEFAULT_GROK_MODEL = "grok-4.7"
DEFAULT_CLAUDE_MODEL = ""
DEFAULT_TMUX_SOCKET = "agents"
DEFAULT_TMUX_SESSION = "agents"
DEFAULT_REPO_ROOTS = ("~/project", "~/dev")
DEFAULT_REPO_SCAN_DEPTH = 3
REPO_URL = "https://github.com/northernsong/agent-bridge.git"

ACTIVE_STATUSES = ("registered", "running", "waiting_input")
TERMINAL_STATUSES = ("done", "failed", "stopped", "lost")
ALL_STATUSES = ACTIVE_STATUSES + TERMINAL_STATUSES


def expand(path: str) -> str:
    return os.path.abspath(os.path.expanduser(path))


def dispatch_home() -> str:
    return expand(os.environ.get("AGENT_DISPATCH_HOME", "~/.agent-dispatch"))


def install_home() -> str:
    return expand(os.environ.get("AGENT_BRIDGE_HOME", "~/.agent-bridge"))


def config_path() -> str:
    override = os.environ.get("AGENT_BRIDGE_CONFIG")
    if override:
        return expand(override)
    return os.path.join(dispatch_home(), "config.json")


def db_path() -> str:
    return os.path.join(dispatch_home(), "tasks.db")


def roster_path() -> str:
    """Path to roster.json (bot office roster).

    Precedence:
    1. AGENT_BRIDGE_ROSTER_PATH when set
    2. <AGENT_DISPATCH_HOME>/roster.json
    """
    override = os.environ.get("AGENT_BRIDGE_ROSTER_PATH", "").strip()
    if override:
        return expand(override)
    return os.path.join(dispatch_home(), "roster.json")


def logs_dir() -> str:
    return os.path.join(dispatch_home(), "logs")


def prompts_dir() -> str:
    return os.path.join(dispatch_home(), "prompts")


def state_dir() -> str:
    return os.path.join(dispatch_home(), "state")


def worktrees_dir() -> str:
    """Resolve the centralized git worktree root.

    Precedence:
    1. AGENT_DISPATCH_WORKTREES_DIR when set and non-empty
    2. config.json key worktrees_dir when set and non-empty
    3. <AGENT_DISPATCH_HOME>/worktrees when AGENT_DISPATCH_HOME is explicitly set
       (keeps tests that isolate dispatch home inside that directory)
    4. ~/worktrees
    """
    env = os.environ.get("AGENT_DISPATCH_WORKTREES_DIR", "").strip()
    if env:
        return expand(env)
    cfg = load_file_config()
    configured = str(cfg.get("worktrees_dir") or "").strip()
    if configured:
        return expand(configured)
    home_override = os.environ.get("AGENT_DISPATCH_HOME")
    if home_override is not None and str(home_override).strip():
        return os.path.join(dispatch_home(), "worktrees")
    return expand("~/worktrees")


def load_file_config() -> Dict[str, Any]:
    path = config_path()
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _env_or_cfg(env_key: str, cfg: Dict[str, Any], cfg_key: str, default: Any) -> Any:
    if env_key in os.environ and os.environ[env_key] != "":
        return os.environ[env_key]
    if cfg_key in cfg and cfg[cfg_key] not in (None, ""):
        return cfg[cfg_key]
    return default


def host() -> str:
    cfg = load_file_config()
    return str(_env_or_cfg("AGENT_BRIDGE_HOST", cfg, "host", DEFAULT_HOST))


def port() -> int:
    cfg = load_file_config()
    raw = _env_or_cfg("AGENT_BRIDGE_PORT", cfg, "port", DEFAULT_PORT)
    return int(raw)


def tmux_socket() -> str:
    cfg = load_file_config()
    return str(_env_or_cfg("AGENT_DISPATCH_TMUX_SOCKET", cfg, "tmux_socket", DEFAULT_TMUX_SOCKET))


def tmux_session() -> str:
    cfg = load_file_config()
    return str(_env_or_cfg("AGENT_DISPATCH_TMUX_SESSION", cfg, "tmux_session", DEFAULT_TMUX_SESSION))


def webhook_url() -> str:
    cfg = load_file_config()
    env = os.environ.get("AGENT_DISPATCH_WEBHOOK_URL", "").strip()
    if env:
        return env
    return str(cfg.get("webhook_url") or "").strip()


def webhook_auth() -> str:
    cfg = load_file_config()
    env = os.environ.get("AGENT_DISPATCH_WEBHOOK_AUTH", "").strip()
    if env:
        return env
    return str(cfg.get("webhook_auth") or "").strip()


def _webhook_env_override_set() -> bool:
    """True when AGENT_DISPATCH_WEBHOOK_URL is explicitly set to a non-empty value."""
    return bool(os.environ.get("AGENT_DISPATCH_WEBHOOK_URL", "").strip())


def _bot_webhooks_raw() -> Dict[str, Any]:
    cfg = load_file_config()
    raw = cfg.get("bot_webhooks")
    return raw if isinstance(raw, dict) else {}


def _normalize_bot_entry(entry: Any) -> Optional[Dict[str, str]]:
    if not isinstance(entry, dict):
        return None
    url = str(entry.get("url") or "").strip()
    auth = str(entry.get("auth") or "").strip()
    return {"url": url, "auth": auth}


def resolve_webhook(owner_bot: str | None) -> Tuple[str | None, str | None]:
    """Resolve webhook URL and auth for a task owner.

    Precedence:
    1. AGENT_DISPATCH_WEBHOOK_URL env override (same as webhook_url()/webhook_auth())
    2. bot_webhooks[owner_bot] when the entry has a non-empty url
       (per-bot auth is isolated: missing/empty auth returns None, never global auth)
    3. global webhook_url() / webhook_auth()
    """
    if _webhook_env_override_set():
        url = webhook_url() or None
        auth = webhook_auth() or None
        return (url, auth)
    name = (owner_bot or "").strip()
    if name:
        entry = _normalize_bot_entry(_bot_webhooks_raw().get(name))
        if entry and entry["url"]:
            return (entry["url"], entry["auth"] or None)
    url = webhook_url() or None
    auth = webhook_auth() or None
    return (url, auth)


def register_bot_webhook(owner_bot: str, url: str, auth: str | None) -> Dict[str, Any]:
    name = (owner_bot or "").strip()
    webhook = (url or "").strip()
    if not name:
        raise ValueError("owner_bot is required")
    if not webhook:
        raise ValueError("webhook url is required")
    mapping = dict(_bot_webhooks_raw())
    token = (auth or "").strip()
    mapping[name] = {"url": webhook, "auth": token}
    write_config({"bot_webhooks": mapping})
    return {"owner_bot": name, "webhook_url": webhook, "has_auth": bool(token)}


def remove_bot_webhook(owner_bot: str) -> bool:
    name = (owner_bot or "").strip()
    mapping = dict(_bot_webhooks_raw())
    if name not in mapping:
        return False
    del mapping[name]
    write_config({"bot_webhooks": mapping})
    return True


def list_bot_webhooks() -> Dict[str, Dict[str, Any]]:
    """Return registered bots with URL and has_auth only. Never includes secrets."""
    out: Dict[str, Dict[str, Any]] = {}
    for raw_name, raw_entry in _bot_webhooks_raw().items():
        name = str(raw_name or "").strip()
        if not name:
            continue
        entry = _normalize_bot_entry(raw_entry) or {"url": "", "auth": ""}
        out[name] = {"url": entry["url"], "has_auth": bool(entry["auth"])}
    return out


def stored_webhook_url() -> str:
    """Fallback webhook URL from config.json only. Ignores process env overrides."""
    cfg = load_file_config()
    return str(cfg.get("webhook_url") or "").strip()


def stored_webhook_auth() -> str:
    """Fallback webhook auth from config.json only. Ignores process env overrides."""
    cfg = load_file_config()
    return str(cfg.get("webhook_auth") or "").strip()


def validate_webhook_url(url: str, *, allow_empty: bool = False) -> str:
    webhook = (url or "").strip()
    if not webhook:
        if allow_empty:
            return ""
        raise ValueError("webhook url is required")
    if not (webhook.startswith("http://") or webhook.startswith("https://")):
        raise ValueError("webhook url must start with http:// or https://")
    return webhook


def _as_flag(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off", ""):
        return False
    return default


def _next_auth(
    existing: str,
    auth: Any,
    *,
    keep_existing_auth: bool,
    clear_auth: bool,
) -> str:
    if clear_auth:
        return ""
    if auth is not None:
        token = str(auth).strip()
        if token:
            return token
    if keep_existing_auth:
        return existing
    return ""


def fallback_webhook_public() -> Dict[str, Any]:
    url = stored_webhook_url()
    return {
        "configured": bool(url),
        "url": url,
        "has_auth": bool(stored_webhook_auth()),
    }


def bot_webhooks_status() -> Dict[str, Any]:
    """Sanitized webhook overview for GET /bot-webhooks. Never includes secrets."""
    listed = list_bot_webhooks()
    bots = []
    for name in sorted(listed.keys()):
        item = listed[name]
        bots.append(
            {
                "owner_bot": name,
                "url": item.get("url") or "",
                "has_auth": bool(item.get("has_auth")),
            }
        )
    return {"ok": True, "fallback": fallback_webhook_public(), "bots": bots}


def upsert_bot_webhook(
    owner_bot: str,
    url: str,
    auth: Any = None,
    *,
    keep_existing_auth: Optional[bool] = None,
    clear_auth: bool = False,
) -> Dict[str, Any]:
    name = (owner_bot or "").strip()
    if not name:
        raise ValueError("owner_bot is required")
    if name == "fallback":
        raise ValueError("owner_bot 'fallback' is reserved")
    webhook = validate_webhook_url(url)
    mapping = dict(_bot_webhooks_raw())
    existing_entry = _normalize_bot_entry(mapping.get(name)) or {"url": "", "auth": ""}
    exists = name in mapping
    keep = True if keep_existing_auth is None else bool(keep_existing_auth)
    if keep_existing_auth is None and not exists:
        keep = False
    token = _next_auth(
        existing_entry["auth"],
        auth,
        keep_existing_auth=keep,
        clear_auth=bool(clear_auth),
    )
    mapping[name] = {"url": webhook, "auth": token}
    write_config({"bot_webhooks": mapping})
    return {"ok": True, "owner_bot": name, "url": webhook, "has_auth": bool(token)}


def update_fallback_webhook(
    url: Any = None,
    auth: Any = None,
    *,
    keep_existing_auth: Optional[bool] = None,
    clear_auth: bool = False,
    url_provided: bool = True,
) -> Dict[str, Any]:
    current_url = stored_webhook_url()
    current_auth = stored_webhook_auth()
    if url_provided:
        webhook = validate_webhook_url("" if url is None else str(url), allow_empty=True)
    else:
        webhook = current_url
    keep = True if keep_existing_auth is None else bool(keep_existing_auth)
    token = _next_auth(
        current_auth,
        auth,
        keep_existing_auth=keep,
        clear_auth=bool(clear_auth),
    )
    write_config({"webhook_url": webhook, "webhook_auth": token})
    return {"ok": True, **fallback_webhook_public()}


def parse_webhook_write_flags(body: Dict[str, Any], *, editing_existing: bool) -> Dict[str, Any]:
    keep_default = True if editing_existing else False
    return {
        "auth": body.get("auth") if "auth" in body else None,
        "keep_existing_auth": _as_flag(body.get("keep_existing_auth"), keep_default)
        if "keep_existing_auth" in body
        else keep_default,
        "clear_auth": _as_flag(body.get("clear_auth"), False),
    }


def normalize_db_path(path: str) -> str:
    return os.path.realpath(os.path.abspath(os.path.expanduser(path)))


def health_db_path(payload: Dict[str, Any]) -> str:
    raw = payload.get("db_path")
    if not raw:
        database = payload.get("database")
        if isinstance(database, dict):
            raw = database.get("path")
    return str(raw or "").strip()


def health_matches_local_db(payload: Dict[str, Any]) -> bool:
    remote = health_db_path(payload)
    if not remote:
        return False
    return normalize_db_path(remote) == normalize_db_path(db_path())


def health_conflict_detail(payload: Dict[str, Any]) -> str:
    remote = health_db_path(payload) or "(missing)"
    return (
        f"port conflict: /health db_path {remote} does not match local {db_path()}"
    )


def _as_path_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, str):
        parts = [p.strip() for p in value.split(":") if p.strip()]
        return parts
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            text = str(item or "").strip()
            if text:
                out.append(text)
        return out
    return []


def repo_roots() -> list:
    """Directories scanned for local Git repositories.

    Precedence:
    1. AGENT_DISPATCH_REPO_ROOTS colon-separated env var
    2. config.json key repo_roots (list or colon-separated string)
    3. default ["~/project", "~/dev"]
    """
    env = os.environ.get("AGENT_DISPATCH_REPO_ROOTS")
    if env is not None and str(env).strip():
        raw = _as_path_list(env)
    else:
        cfg = load_file_config()
        if "repo_roots" in cfg and cfg.get("repo_roots") not in (None, "", []):
            raw = _as_path_list(cfg.get("repo_roots"))
        else:
            raw = list(DEFAULT_REPO_ROOTS)
    seen = set()
    out = []
    for item in raw:
        path = expand(item)
        if path in seen:
            continue
        seen.add(path)
        out.append(path)
    return out


def repo_scan_depth() -> int:
    cfg = load_file_config()
    raw = cfg.get("repo_scan_depth", DEFAULT_REPO_SCAN_DEPTH)
    try:
        depth = int(raw)
    except (TypeError, ValueError):
        depth = DEFAULT_REPO_SCAN_DEPTH
    return max(1, min(depth, 12))


def notify_script() -> str:
    cfg = load_file_config()
    env = os.environ.get("AGENT_DISPATCH_NOTIFY", "").strip()
    if env:
        return expand(env)
    configured = str(cfg.get("notify_script") or "").strip()
    if configured:
        return expand(configured)
    return expand("~/.grok-hook/notify.sh")


def disable_native_hooks() -> bool:
    return os.environ.get("AGENT_DISPATCH_DISABLE_NATIVE_HOOKS", "0") == "1"


def _as_bool(value: Any, default: bool) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    return default


def task_auto_start_on_dispatch() -> bool:
    env = os.environ.get("AGENT_BRIDGE_TASK_AUTO_START_ON_DISPATCH")
    if env is not None and str(env).strip() != "":
        return _as_bool(env, True)
    cfg = load_file_config()
    if "task_auto_start_on_dispatch" in cfg:
        return _as_bool(cfg.get("task_auto_start_on_dispatch"), True)
    return True


def task_auto_review_on_agent_done() -> bool:
    env = os.environ.get("AGENT_BRIDGE_TASK_AUTO_REVIEW_ON_AGENT_DONE")
    if env is not None and str(env).strip() != "":
        return _as_bool(env, False)
    cfg = load_file_config()
    if "task_auto_review_on_agent_done" in cfg:
        return _as_bool(cfg.get("task_auto_review_on_agent_done"), False)
    return False


def default_model(cli: str) -> str:
    cfg = load_file_config()
    if cli == "codex":
        return str(_env_or_cfg("AGENT_DISPATCH_CODEX_MODEL", cfg, "codex_model", DEFAULT_CODEX_MODEL))
    if cli == "claude":
        return str(_env_or_cfg("AGENT_DISPATCH_CLAUDE_MODEL", cfg, "claude_model", DEFAULT_CLAUDE_MODEL))
    if cli == "grok":
        return str(_env_or_cfg("AGENT_DISPATCH_GROK_MODEL", cfg, "grok_model", DEFAULT_GROK_MODEL))
    return ""


def package_root() -> str:
    return str(Path(__file__).resolve().parent.parent)


def ensure_runtime_dirs() -> None:
    for path in (dispatch_home(), logs_dir(), prompts_dir(), state_dir(), worktrees_dir()):
        os.makedirs(path, exist_ok=True)


def write_config(updates: Optional[Dict[str, Any]] = None, overwrite: bool = False) -> Dict[str, Any]:
    ensure_runtime_dirs()
    current = {} if overwrite else load_file_config()
    defaults = {
        "host": DEFAULT_HOST,
        "port": DEFAULT_PORT,
        "tmux_socket": DEFAULT_TMUX_SOCKET,
        "tmux_session": DEFAULT_TMUX_SESSION,
        "codex_model": DEFAULT_CODEX_MODEL,
        "claude_model": DEFAULT_CLAUDE_MODEL,
        "grok_model": DEFAULT_GROK_MODEL,
        "webhook_url": "",
        "webhook_auth": "",
        "notify_script": "",
        "worktrees_dir": "~/worktrees",
        "repo_roots": list(DEFAULT_REPO_ROOTS),
        "repo_scan_depth": DEFAULT_REPO_SCAN_DEPTH,
        "task_auto_start_on_dispatch": True,
        "task_auto_review_on_agent_done": False,
    }
    merged = dict(defaults)
    merged.update(current)
    if updates:
        merged.update(updates)
    path = config_path()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(merged, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return merged


def public_config() -> Dict[str, Any]:
    """Config values safe to print. Callback URL and webhook auth are never included."""
    return {
        "host": host(),
        "port": port(),
        "dispatch_home": dispatch_home(),
        "install_home": install_home(),
        "worktrees_dir": worktrees_dir(),
        "repo_roots": repo_roots(),
        "repo_scan_depth": repo_scan_depth(),
        "tmux_socket": tmux_socket(),
        "tmux_session": tmux_session(),
        "codex_model": default_model("codex"),
        "claude_model": default_model("claude"),
        "grok_model": default_model("grok"),
        "callback_configured": bool(
            webhook_url()
            or any(item.get("url") for item in list_bot_webhooks().values())
            or os.path.isfile(notify_script())
        ),
        "registered_bots": sorted(list_bot_webhooks().keys()),
        "task_auto_start_on_dispatch": task_auto_start_on_dispatch(),
        "task_auto_review_on_agent_done": task_auto_review_on_agent_done(),
    }
