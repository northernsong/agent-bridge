# agent-bridge

[English](README.md) | **简体中文**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

本机多 Agent 调度服务：用统一的 CLI / REST 把编码任务派给 **Codex**、**Claude Code** 或 **Grok Build**，用 Project / Task 管理要做的事，再用原生 macOS 客户端和可爱的像素办公室查看进度——包括教练式的 **成长荣誉榜**。

只监听 `127.0.0.1`。纯 Python 3 标准库（无 pip 依赖），无需前端构建。

## 截图

| 看板与 Projects | macOS App · Task 链接 |
|:-:|:-:|
| ![Projects](docs/images/projects.png) | ![Task links](docs/images/task-links.png) |
| **Tasks 看板** | **Reports** |
| ![Kanban](docs/images/kanban.png) | ![Reports](docs/images/reports.png) |
| **像素办公室** | **成长荣誉榜** |
| ![Pixel Office](docs/images/pixel-office.png) | ![Growth Leaderboard](docs/images/pixel-office-leaderboard.png) |
| **Webhooks** | |
| ![Webhooks](docs/images/webhooks.png) | |

截图一律使用通用 demo bot（如 `01 · Frontend Bot`、`02 · Backend Bot`），不含私人路径或公司信息。

## 快速开始（把这段发给你的 Grok Bot）

把下面整段复制给 Grok Bot（或任何能在你的 Mac / Grok Build macOS 虚拟机里跑 shell 的助手）：

```text
请在这台 Mac 上帮我装好 agent-bridge。

1. 先完整阅读公开仓库 https://github.com/northernsong/agent-bridge 以及
   https://github.com/northernsong/agent-bridge/blob/main/docs/ai-guide.md ，
   再动手改任何东西。
2. 克隆（或更新）仓库，执行 `python3 -m agent_bridge init`，启动本机服务，
   并用 `agent-bridge doctor` / `agent-bridge health` 确认健康。
3. 构建并安装原生应用：`macos/scripts/build-app.sh`，再
   `macos/scripts/install-app.sh`（或直接打开 `macos/dist/Agent Bridge.app`）。
4. 把 `skill/SKILL.md`（或 `skill/local-agent-dispatch/`）安装进我的 agent
   skills，方便之后派发 / 审批回复 / 续跑。
5. 问我哪些 bot 要用 agent-bridge；为它们注册 per-bot webhook（不要打印密钥），
   如需要再同步 `roster.json`，以便像素办公室和成长荣誉榜展示。
   任何示例数据只用通用 demo 名称。
6. 打开看板 (http://127.0.0.1:8765/)、像素办公室 (/office) 和
   Agent Bridge.app，并在 demo 仓库上派一个很小的冒烟任务。

所有 CLI / REST 细节以 docs/ai-guide.md 为准。不要合并 PR，也不要外泄
私人路径、token 或公司名称。
```

## 给 AI 助手与完整参考

安装、运维、扩展 agent-bridge 所需的全部说明都在这里：

**→ [`docs/ai-guide.md`](docs/ai-guide.md)** — 架构、安装（`launchd`）、macOS App 构建、完整 CLI / REST、webhook、`roster.json`（含 `performance_meta` / `performance`），以及可直接保存的 Skill 模板。

另见 [`skill/SKILL.md`](skill/SKILL.md) 与 [`macos/README.md`](macos/README.md)。

## License

[MIT](LICENSE) © 2026 northernsong
