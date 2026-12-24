# agent-bridge

**English** | [简体中文](README.zh-CN.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Local multi-agent dispatch for your Mac: one CLI + REST API sends coding work to **Codex**, **Claude Code**, or **Grok Build**, tracks Projects / Tasks, and shows live progress in a native macOS app and a cute Pixel Office — including a coach-style **Growth Leaderboard**.

Runs on `127.0.0.1` only. Pure Python 3 stdlib (no pip). No frontend build step.

## Screenshots

| Dashboard & Projects | macOS App · Task links |
|:-:|:-:|
| ![Projects](docs/images/projects.png) | ![Task links](docs/images/task-links.png) |
| **Tasks kanban** | **Reports** |
| ![Kanban](docs/images/kanban.png) | ![Reports](docs/images/reports.png) |
| **Pixel Office** | **Growth Leaderboard** |
| ![Pixel Office](docs/images/pixel-office.png) | ![Growth Leaderboard](docs/images/pixel-office-leaderboard.png) |
| **Webhooks** | |
| ![Webhooks](docs/images/webhooks.png) | |

Demo screenshots use 100% generic bots (`01 · Frontend Bot`, `02 · Backend Bot`, …) — no private paths or company data.

## Quick Start (paste this to your Grok Bot)

Copy the block below into Grok Bot (or any coding agent with shell access on your Mac / a Grok Build macOS VM):

```text
Please set up agent-bridge on this Mac.

1. Read the public repo https://github.com/northernsong/agent-bridge and
   https://github.com/northernsong/agent-bridge/blob/main/docs/ai-guide.md
   end-to-end before changing anything.
2. Clone (or update) the repo, run `python3 -m agent_bridge init`, start the
   local service, and verify with `agent-bridge doctor` / `agent-bridge health`.
3. Build and install the native app: `macos/scripts/build-app.sh` then
   `macos/scripts/install-app.sh` (or open `macos/dist/Agent Bridge.app`).
4. Install the skill from `skill/SKILL.md` (or `skill/local-agent-dispatch/`)
   into my agent skills so future turns can dispatch / reply / resume.
5. Ask which of my bots should use agent-bridge; register per-bot webhooks
   (never print secrets) and optionally sync `roster.json` for Pixel Office
   + the Growth Leaderboard. Use only generic demo names in any sample data.
6. Show me the dashboard (http://127.0.0.1:8765/), Pixel Office (/office),
   and Agent Bridge.app, then dispatch a tiny smoke task on a demo repo.

Prefer docs/ai-guide.md for every CLI/REST detail. Do not merge PRs or
exfiltrate private paths, tokens, or company names.
```

## For AI Agents & Detailed Reference

Everything an assistant needs to install, operate, and extend agent-bridge lives here:

**→ [`docs/ai-guide.md`](docs/ai-guide.md)** — architecture, install (`launchd`), macOS app build, full CLI & REST, webhooks, `roster.json` (including `performance_meta` / `performance`), and a ready-to-save Skill template.

Also see [`skill/SKILL.md`](skill/SKILL.md) and [`macos/README.md`](macos/README.md).

## License

[MIT](LICENSE) © 2026 northernsong
