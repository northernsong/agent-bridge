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
1. Run the skill's init: it clones or updates the agent-bridge repository into
   `~/.agent-bridge/`, creates `~/.agent-dispatch/` for runtime data, writes a local
   config, and installs the background service (launchd on macOS, systemd on Linux).
2. Configure the callback target for the bridge bot without printing it. Never
   store webhook URLs, tokens, or keys in this skill, a bot description, memory, or chat.
3. Check: `agent-bridge doctor` and `agent-bridge status` show the service healthy, and
   the dashboard opens at the local address in the config.

## Model routing
1. If the user named an agent or model, use exactly that.
2. Otherwise use Codex with `gpt-6.3-astra`. Never use a 6.1 model.
3. Only when the ChatGPT/Codex weekly quota is exhausted, switch to Claude Code
   with the configured group for the scenario: `dev`, `small`, `deep`, `deep-small`,
   `review`, `review-small`.
4. If every pool in the chosen group fails, use the `agy` CLI directly. If `agy`
   cannot run either, stop and report.

## Dispatch
1. `agent-bridge dispatch --owner-bot {bot} --repo {repo-path} --prompt-file {file} [--cli codex|claude|grok] [--model {model}] [--worktree new|none] [--worktree-name {slug}] [--branch {branch}] [--purpose {purpose}]`
2. New worktrees are created at `~/worktrees/<repo>/<slug>` (override with `AGENT_DISPATCH_WORKTREES_DIR` or config `worktrees_dir`). Pass `--worktree-name {slug}` for a readable directory and `agent/{slug}` branch. To reuse an existing worktree, pass that path as `--repo` and `--worktree none`.
3. Read the JSON output for `task_id`, `session_id`, tmux target.
4. Confirm with `agent-bridge status {task_id}`: status `running` and `session_id` recorded.
   A command receipt alone is not proof the agent started.

## Approvals and questions (waiting_input)
1. When a waiting_input callback arrives, inspect with `agent-bridge status {task_id}`.
2. After the user confirms, or when the task policy already decides it, reply in place:
   `agent-bridge reply {task_id} --approve | --approve-session | --deny | --answer "{text}"`
3. The runner forwards the reply over stdin and the CLI continues without restarting.

## Callbacks
- Callbacks with an Orca terminal or pane identifier use the existing Orca routing.
- Otherwise look up `task_id` or `session_id` in `~/.agent-dispatch/tasks.db`. Forward
  waiting_input to `owner_bot`. Forward a final state once per turn using
  `turn_no` / `notified_turn`.
- Not registered: a session the user started manually; ignore silently.

## Resume, status, stop, takeover
- `agent-bridge resume {task_id} --prompt-file {file}`: same `session_id`, `turn_no + 1`.
- `agent-bridge status [{task_id}] [--owner-bot {bot}] [--running] [--tail {n}]`
- `agent-bridge stop {task_id} [--force]`: status becomes `stopped`.
- Watch: `tmux -L agents attach -t agents`, or the web dashboard.
- Take over: `codex resume {session_id}`; `claude --resume {session_id}`; `grok -r {session_id}`.

## Status values
`registered`, `running`, `waiting_input`, `done`, `failed`, `stopped`, `lost`.

## Pitfalls
- Default to middle permissions; `bypass` is allowed with `worktree new` or when reusing an existing worktree (`worktree none`).
- Never pass Codex `--ephemeral`, or Claude Code `--no-session-persistence` or `--bare`.
- Grok Build can trigger Claude Code Stop hooks; rely on per-turn deduplication.
- Do not modify existing hooks, `notify.sh`, or its env.
- Company repositories and material stay on the user's computer.
