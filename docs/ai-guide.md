# agent-bridge — AI Agent Guide

Detailed reference for AI assistants (Grok Bot, Claude, Codex, and similar) that install, operate, or extend [agent-bridge](https://github.com/northernsong/agent-bridge) on the user's Mac.

Human overview: [`README.md`](../README.md) · [`README.zh-CN.md`](../README.zh-CN.md)

**Rules for assistants**

- Use only generic demo names in samples (`01 · Frontend Bot`, `demo-webapp`, `https://example.com/...`).
- Never print webhook URLs, tokens, or secrets into chat, memory, or skills.
- Prefer isolated worktrees. Do not copy private source trees into external context.
- Do not merge pull requests unless the user explicitly asks.

---

## 1. What it is

Local multi-agent dispatch: one CLI + localhost REST/SSE service sends coding work to:

| CLI | Transport | Default model |
|-|-|-|
| Codex | `codex app-server --stdio` | `gpt-6.3-astra` |
| Claude Code | `stream-json` | CLI default / configured |
| Grok Build | `grok agent --no-leader stdio` (ACP JSON-RPC) | `grok-4.7` |

Also manages Projects / Work Tasks, a native macOS app, Pixel Office (`/office`) with an optional Growth Leaderboard, and per-bot webhooks.

- Runtime: Python 3.9+ **stdlib only** (no pip). Default bind: `127.0.0.1:8765`.
- Runners live in `tmux -L agents`; closing the dashboard does not stop them.

### Architecture

![Architecture](images/architecture.png)

![End-to-end workflow](images/workflow.png)

| Layer | ID | Owner | Notes |
|-|-|-|-|
| Project | `P-n` | human / AI-for-human | `planned\|active\|paused\|done\|archived` |
| Work Task / Subtask | `T-n` | human / AI-for-human | `todo\|in_progress\|blocked\|review\|done\|on_hold\|cancelled` |
| Agent Task | `A-…` | dispatching bot + runner | `registered\|running\|waiting_input\|done\|failed\|stopped\|lost` |
| Roster | `roster.json` | human / AI | hot-reloaded; optional performance fields |

Agent Task completion does **not** auto-mark a Work Task `done`.

---

## 2. Install & local service

### Prerequisites

- Python 3.9+, `tmux`, `git`
- At least one of: `codex` / `claude` / `grok`
- macOS app: macOS 14+, Xcode 15+ / Swift 5.9+

### Bootstrap

```bash
git clone https://github.com/northernsong/agent-bridge.git
cd agent-bridge

# Checks deps, installs into ~/.agent-bridge, creates ~/.agent-dispatch,
# optional launchd (macOS) or systemd user unit (Linux)
python3 -m agent_bridge init --skip-daemon   # or omit --skip-daemon to install daemon

# Foreground (dev)
python3 -m agent_bridge serve

# Health
python3 -m agent_bridge doctor
python3 -m agent_bridge health
```

After install you can also use `~/.agent-bridge/bin/agent-bridge …`.

Dashboard: `http://127.0.0.1:8765/` · Pixel Office: `http://127.0.0.1:8765/office`

### Important paths

| Path | Purpose |
|-|-|
| `~/.agent-bridge/` | Installed program |
| `~/.agent-dispatch/tasks.db` | SQLite WAL |
| `~/.agent-dispatch/logs/` | Task logs |
| `~/.agent-dispatch/prompts/` | Per-turn prompts |
| `~/.agent-dispatch/state/` | pending / reply / stop markers |
| `~/.agent-dispatch/roster.json` | Bot roster (hot reload, mode `0600` on write) |
| `~/.agent-dispatch/config.json` | Port, models, webhooks, `worktrees_dir`, `repo_roots` |
| `~/worktrees/<repo>/<slug>/` | Default isolated worktrees |

Env overrides: `AGENT_DISPATCH_HOME`, `AGENT_BRIDGE_HOME`, `AGENT_BRIDGE_HOST`, `AGENT_BRIDGE_PORT`, `AGENT_DISPATCH_WORKTREES_DIR`, `AGENT_DISPATCH_REPO_ROOTS`, `AGENT_DISPATCH_WEBHOOK_URL`, `AGENT_DISPATCH_WEBHOOK_AUTH`, `AGENT_DISPATCH_CODEX_MODEL`, `AGENT_DISPATCH_CLAUDE_MODEL`, `AGENT_DISPATCH_GROK_MODEL`.

`init --webhook-url` / `--webhook-auth` write the global callback into `config.json` (`0600`) without printing the token.

### launchd / background service

On macOS, `init` (without `--skip-daemon`) installs a LaunchAgent so the service survives logout of the terminal. Re-run `init` after upgrades. Prefer updating the app or runners **without** restarting the daemon so in-flight dispatches keep running.

---

## 3. macOS App (build & install)

Works on a local Mac or a **Grok Build macOS VM** with Xcode installed.

```bash
cd agent-bridge
macos/scripts/build-app.sh
open "macos/dist/Agent Bridge.app"

# Optional: install into /Applications
macos/scripts/install-app.sh
```

Tests:

```bash
cd macos/AgentBridgeApp && swift test
```

The app talks to the local JSON API. Default server URL is often `http://127.0.0.1:8766` — set **Settings → Server URL** or start the service with matching `AGENT_BRIDGE_PORT`.

Sidebar: Projects, Tasks, Agent Tasks, Reports, Repositories, **办公室** (WKWebView → `/office`), Webhooks.

More: [`macos/README.md`](../macos/README.md).

---

## 4. Core workflows

### Dispatch

```bash
agent-bridge dispatch \
  --owner-bot "01 · Frontend Bot" \
  --repo /path/to/demo-webapp \
  --prompt "Summarize the repository structure" \
  --cli codex \
  --worktree new \
  --worktree-name demo-summary
```

REST:

```bash
curl -s http://127.0.0.1:8765/tasks -H 'Content-Type: application/json' -d '{
  "owner_bot": "01 · Frontend Bot",
  "repo": "/path/to/demo-webapp",
  "prompt": "Summarize the repository structure",
  "cli": "codex",
  "worktree": "new",
  "worktree_name": "demo-summary"
}'
```

Always confirm with `agent-bridge status {task_id}` that status is `running` and `session_id` is set. A CLI receipt alone is not enough.

Bind to a work task: `agent-bridge task dispatch T-1 --owner-bot "…" --repo … --prompt "…"`.

### waiting_input → reply

1. Runner writes `state/{task_id}.pending.json`, status → `waiting_input`, webhook fires.
2. Inspect: `agent-bridge status A-xxxx`
3. Reply in place:

```bash
agent-bridge reply A-xxxx --approve
agent-bridge reply A-xxxx --approve-session
agent-bridge reply A-xxxx --deny
agent-bridge reply A-xxxx --answer "Use example.com for the demo URL"
```

### Resume / stop / report

```bash
agent-bridge resume A-xxxx --prompt "Open a PR and paste the URL"
agent-bridge stop A-xxxx
agent-bridge report --period week --format markdown
```

Exit codes: `0` ok, `2` bad args, `3` preflight, `4` start failed, `5` missing task, `6` still running, `7` window gone, `8` not `waiting_input`.

When the service is up, CLI uses REST; when down, CLI hits the same core/DB directly (`AGENT_BRIDGE_DIRECT=1` in tests).

---

## 5. CLI reference

```text
agent-bridge init [--webhook-url URL] [--webhook-auth TOKEN] [--skip-daemon]
agent-bridge serve
agent-bridge doctor
agent-bridge health

agent-bridge dispatch --owner-bot BOT --repo PATH (--prompt TEXT | --prompt-file FILE)
                      [--cli codex|claude|grok] [--model MODEL] [--worktree new|none]
                      [--worktree-name SLUG] [--branch BRANCH]
                      [--permission default|bypass] [--approval-policy on-request|untrusted|never]
                      [--no-webhook] [--purpose TEXT] [--task T-n]

agent-bridge resume TASK_ID (--prompt TEXT | --prompt-file FILE)
agent-bridge reply TASK_ID --approve | --approve-session | --deny | --answer TEXT
agent-bridge status [TASK_ID] [--owner-bot BOT] [--running] [--tail N]
agent-bridge stop TASK_ID [--force]
agent-bridge logs TASK_ID [--follow]

agent-bridge project list|show|create|update|archive
agent-bridge task list|show|create|update|move|note|link|dispatch
agent-bridge agent-task dispatch|status|resume|reply|stop|logs

agent-bridge repos [--json] [--refresh] [--q TEXT]
agent-bridge report [--period day|week] [--format table|json|markdown]

agent-bridge bot register OWNER_BOT --webhook-url URL
                 [--webhook-auth-env ENV | --webhook-auth-file PATH | --webhook-auth-stdin]
                 [--delete-auth-file]
agent-bridge bot list
agent-bridge bot remove OWNER_BOT

agent-bridge roster path|show|sync
agent-bridge migrate feishu [--base TOKEN] [--from-dir DIR] [--dry-run]
```

Permissions: prefer middle defaults. `bypass` / `never` are allowed with `worktree new` or when reusing an existing worktree (`worktree none`). Never use 6.1-series models.

---

## 6. REST API

| Method | Path | Notes |
|-|-|-|
| `GET` | `/` | Embedded dashboard |
| `GET` | `/office` | Pixel Office + Growth Leaderboard (zero CDN) |
| `GET` | `/roster` | Enriched roster; `?include_archived=1` |
| `PUT`/`POST` | `/roster` | Validate + atomic write (`0600`) |
| `GET` | `/health` | Health |
| `GET` | `/config` | Public config (no secrets) |
| `GET` | `/bot-webhooks` | Fallback + bots (`url`, `has_auth` only) |
| `PUT`/`POST` | `/bot-webhooks` | Upsert one `owner_bot` |
| `PUT` | `/bot-webhooks/fallback` | Global fallback |
| `DELETE` | `/bot-webhooks/{owner_bot}` | URL-encoded name |
| `GET` | `/repos` | `?refresh=1` `&q=` |
| `POST` | `/repos/worktrees/remove` | Safe remove |
| `POST` | `/repos/worktrees/prune` | Prune missing |
| `GET`/`POST` | `/tasks` | List / dispatch |
| `GET` | `/tasks/{id}` | Detail |
| `POST` | `/tasks/{id}/resume` | Next turn |
| `POST` | `/tasks/{id}/reply` | Approve / deny / answer |
| `POST` | `/tasks/{id}/stop` | Stop |
| `GET` | `/tasks/{id}/logs` | SSE; `?follow=0` → JSON tail |
| `GET` | `/tasks/{id}/events` | Event timeline |
| `GET` | `/events` | Global SSE snapshots |
| `GET`/`POST` | `/agent-tasks…` | Aliases of `/tasks…` |
| `GET`/`POST` | `/projects` | List / create |
| `GET`/`PATCH` | `/projects/{id}` | Detail / update |
| `GET`/`POST` | `/work-tasks` | List / create |
| `GET`/`PATCH` | `/work-tasks/{id}` | Detail / update |
| `POST` | `/work-tasks/{id}/dispatch` | Dispatch bound Agent Task |
| `GET` | `/reports/overview` `/reports/tasks` `/reports/agent-tasks` | Reports |
| `GET` | `/reports/export?format=markdown&period=week` | Markdown export |

Worktree delete refuses: main tree, dirs with `running`/`waiting_input` tasks, dirty trees without `force: true`.

---

## 7. Per-bot webhooks

```bash
export MY_BOT_WEBHOOK_AUTH='replace-me'
agent-bridge bot register "01 · Frontend Bot" \
  --webhook-url https://example.com/webhooks/frontend-bot \
  --webhook-auth-env MY_BOT_WEBHOOK_AUTH

agent-bridge bot list
```

Prefer `--webhook-auth-env` or `--webhook-auth-file` so secrets never land in shell history or skill text.

### Example `waiting_input` payload

```json
{
  "source": "dispatch-wrapper",
  "event": "waiting_input",
  "task_id": "A-xxxx",
  "owner_bot": "01 · Frontend Bot",
  "session_id": "sess_...",
  "cli": "codex",
  "model": "gpt-6.3-astra",
  "status": "waiting_input",
  "turn_no": 1,
  "pending_method": "command_execution",
  "summary": "Approve running pytest?",
  "reply_hint": "agent-bridge reply A-xxxx --approve | --deny | --answer <text>"
}
```

Terminal callbacks (`event: stop`) add `exit_code`, `tail_output`, etc.

**Handling rules**

- Idempotent on `(task_id, turn_no)` for terminal events (`notified_turn`).
- `waiting_input` is not terminal — may arrive multiple times; each needs `reply`.
- Missing per-bot URL falls back to global `webhook_url`.
- `--no-webhook` / `notify_enabled=0` skips all callbacks for that task.

`GET` responses never echo raw tokens — only `has_auth`.

---

## 8. Pixel Office, Growth Leaderboard & `roster.json`

Path: `~/.agent-dispatch/roster.json` (override with `AGENT_DISPATCH_HOME`). Hot-reloads on mtime. Writes are atomic with mode `0600`.

`version` must be `1`. `performance_meta` and each bot's `performance` are **optional**. Older files without them remain valid; API returns `null` for missing fields.

### Schema (generic demo)

```json
{
  "version": 1,
  "section_id": "demo-office",
  "next_index": 5,
  "performance_meta": {
    "updated_at": "2026-12-24T15:22:30+08:00",
    "cycle": "2026-12-24 kickoff review",
    "philosophy": "Grow skills and share best practices — never punish."
  },
  "bots": [
    {
      "code": "01",
      "agent_id": null,
      "name": "01 · Frontend Bot",
      "status": "active",
      "project": "demo-webapp UI",
      "bridge_project": "P-1",
      "bridge_task": "T-1",
      "repo": "demo-webapp",
      "feishu_url": null,
      "created_at": "2026-12-23T10:00:00+00:00",
      "archived_at": null,
      "performance": {
        "score": 93,
        "rank": 1,
        "grade": "S",
        "strengths": ["Steady delivery cadence", "Reusable UI pieces"],
        "weaknesses": ["Cross-repo notes can be shorter"],
        "growth_tip": "Turn this week's UI retro into a short checklist peers can reuse.",
        "updated_at": "2026-12-24T15:22:30+08:00"
      }
    },
    {
      "code": "04",
      "name": "04 · QA Bot",
      "status": "idle",
      "project": "regression suite",
      "performance": null
    }
  ]
}
```

| Field | Meaning |
|-|-|
| `performance_meta.cycle` | Human label for the review cycle (shown in office header) |
| `performance_meta.philosophy` | Coach-style subtitle |
| `bots[].performance.score` | 0–100 (number) |
| `bots[].performance.rank` | 1-based rank (sort key) |
| `bots[].performance.grade` | e.g. `S` / `A` / `B+` |
| `bots[].performance.strengths` / `weaknesses` | string arrays |
| `bots[].performance.growth_tip` | Next coaching suggestion |

**Office UI**

- Floor: `active` / `waiting_input` at desks; `idle` in lounge (beds / coffee / sofa); `archived` hidden by default.
- **成长荣誉榜 / Growth Leaderboard**: collapsible bottom panel; sort by `rank` asc, else `score` desc; unrated bots last as `未评分`.
- Row click or canvas click opens the detail drawer **成长档案** (rank, grade, score, strengths, weaknesses, growth tip). Tone is honor / growth-coach, not punitive.

```bash
curl -s http://127.0.0.1:8765/roster
agent-bridge roster show --json
agent-bridge roster sync --file ./roster.json
open http://127.0.0.1:8765/office
```

`name` must equal `--owner-bot` for live task enrichment → `effective_state`.

| `effective_state` | Meaning | Office zone |
|-|-|-|
| `active` | roster active or `running` task | Work desks |
| `waiting_input` | has `waiting_input` | Desks + `?` bubble |
| `idle` | no active tasks | Rest area |
| `archived` | archived | Hidden by default |

---

## 9. Ready-to-install Skill template

Save the following as an agent skill (also mirrored in [`skill/SKILL.md`](../skill/SKILL.md)). Contains no private paths, tokens, or fixed bot IDs.

```markdown
---
name: local-agent-dispatch
description: >-
  Use when a bot needs to install or upgrade the local agent-bridge service,
  or start, resume, reply to approvals or questions for, check, or stop a
  local coding agent (Codex via app-server, Claude Code via stream-json,
  Grok Build via ACP stdio) on the user's own computer, and when routing
  waiting_input or completion callbacks by session_id or task_id.
---
# Local agent dispatch (agent-bridge)

## Init (once per computer, and for upgrades)
1. Clone or update https://github.com/northernsong/agent-bridge, run
   `python3 -m agent_bridge init`, create `~/.agent-dispatch/`, install
   launchd/systemd as appropriate. Read docs/ai-guide.md for details.
2. Configure the callback target without printing it. Never store webhook
   URLs, tokens, or keys in this skill, a bot description, memory, or chat.
3. Check: `agent-bridge doctor` and `agent-bridge health` succeed; dashboard
   opens at the local address in config.

## Model routing
1. If the user named an agent or model, use exactly that.
2. Otherwise use Codex with `gpt-6.3-astra`. Never use a 6.1 model.
3. Prefer middle permissions; `bypass` is allowed with `worktree new` or `worktree none`.

## Dispatch
agent-bridge dispatch --owner-bot {BOT_NAME} --repo {repo} \
  --prompt-file {file} [--cli codex|claude|grok] [--model {model}] \
  [--worktree new|none] [--worktree-name {slug}] [--purpose {purpose}]

Read JSON for `task_id`. Confirm with `agent-bridge status {task_id}` that
status is `running` and `session_id` is set.

## waiting_input
1. `agent-bridge status {task_id}`
2. After user confirm (or policy): 
   `agent-bridge reply {task_id} --approve | --approve-session | --deny | --answer "{text}"`

## Resume / stop / roster
- Next turn: `agent-bridge resume {task_id} --prompt-file {file}`
- Stop: `agent-bridge stop {task_id}`
- Optional: keep `~/.agent-dispatch/roster.json` `name` == `{BOT_NAME}`;
  sync performance fields for the Growth Leaderboard when the user asks.

## Safety
Private repos and material stay on the user's computer. Destructive git /
production actions need explicit human approval.
```

---

## 10. Tests

```bash
python3 -m unittest discover -s tests -q
# or: python3 -m pytest tests -q

cd macos/AgentBridgeApp && swift test
```

Python tests use mock Codex / Claude / Grok binaries — no real CLI accounts required.

---

## 11. Codex runner note

After a completed turn the Codex runner best-effort `thread/unsubscribe`s, closes stdin (≤2s) so `app-server` can exit and release the thread-store writer lock, then escalates `SIGTERM` / `SIGKILL`. This avoids `already has an active writer` on later `resume`.
