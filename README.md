# agent-bridge

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

本地多 Agent 调度服务：用 Python 3 标准库提供 HTTP + SSE、统一 CLI、SQLite WAL 状态库，以及内嵌实时看板。执行层沿用已实测的 `tmux -L agents` 双向 JSONL runner，分别对接：

- Codex：`codex app-server --stdio`
- Claude Code：`stream-json`
- Grok Build：`grok agent --no-leader stdio`（ACP JSON-RPC）

运行时不依赖第三方 pip 包，也不需要前端构建。默认只监听 `127.0.0.1:8765`。

> **一句话**：Agent Bridge 是运行在本机的多 Agent 调度与工作管理服务。它让各个 Bot 通过统一的 CLI / REST 接口，把编码任务派给本机的 Codex、Claude Code、Grok Build，并在运行中处理审批和追问；同时用 Project / Task / Agent Task 把"要做的工作"和"交给 Agent 的执行"分开管理，再用原生 macOS 客户端、像素办公室和 per-bot webhook 统一查看与回调。

## 设计目的与背景

原先本机的编码任务通过 Orca 调度。Orca 停用后，需要一个由自己掌控、只在本机运行的替代方案，解决下面几个问题：

| 问题 | Agent Bridge 的做法 |
|-|-|
| 多个 Bot 各自调用不同的编码 CLI，接口和状态不统一 | 提供统一的 `agent-bridge` CLI 和本机 REST API，用同一套参数派发 Codex / Claude Code / Grok Build，并统一记录状态 |
| Agent 执行中需要命令审批或向人追问时，Bot 无法及时介入 | 双向 runner：遇到审批或追问时任务进入 `waiting_input` 并回调 Bot，Bot 或人工回复后 Agent 原地继续 |
| 多个任务并行改同一个仓库容易互相干扰 | 按 `~/worktrees/<repo>/<slug>` 为任务建立隔离工作树，已有工作区优先复用 |
| 工作任务分散在外部表格里，难以和实际执行对应 | 把外部「工作任务」迁入本机 SQLite，统一用 Project / Task 管理，并关联对应的 Agent Task |
| 缺少直观的多任务进度视图 | 提供原生 macOS 客户端（主窗口 + 菜单栏）、像素办公室（`/office`）和统计报表 |
| 不同 Bot 需要不同的回调出口 | 支持全局 fallback webhook，以及按 `owner_bot` 配置独立回调（密钥不回显） |

## 整体架构

![Agent Bridge 整体架构图](docs/images/architecture.png)

- **常驻本地服务**：只监听本机 `127.0.0.1`；用 Python 3 标准库实现 HTTP + SSE，不依赖第三方 pip 包；状态保存在 SQLite（WAL 模式），旧库在启动时就地升级。任务进入 `waiting_input` 或到达终态时，服务通过 webhook（带 Bearer token）或 hook 回调 Bot，终态回调按 `(task_id, turn_no)` 去重。
- **双向 CLI 执行器（Runners）**：每个 Agent Task 的 runner 托管在 `tmux -L agents` 会话中，关闭客户端或看板不影响正在运行的任务。`resume` 在同一会话上继续下一轮，适合"实现完再 push / 开 MR"这类后续指令。
- **Codex 优雅退出**：一轮完成后，runner 先做一次 best-effort 的 `thread/unsubscribe`，再关闭 `stdin` 最多等 2 秒，让 `app-server` 自行退出并释放 thread-store 的 writer 锁；超时才依次 `SIGTERM`（等 3 秒）和 `SIGKILL`。目的是避免之后 `resume` 同一线程时报 `already has an active writer`。
- **工作区与仓库**：新建隔离工作树位于 `~/worktrees/<repo>/<slug>`，slug 使用能看出在做什么的短名；`--worktree none` 直接在指定目录运行，用于复用已有任务工作区。删除 worktree 有保护：拒绝删除主工作树、仍有 `running` / `waiting_input` 任务的目录，以及未显式 `force` 的有未提交改动的 worktree。
- **原生 macOS 客户端**：纯 SwiftUI 实现，直接请求本机 REST API；包含主窗口和菜单栏。Project / Task / Subtask 中的链接按 `PRD / Doc`、`MR / PR`、`Wiki`、`Link` 分组；侧栏含 Projects、Tasks、Agent Tasks、Reports、Repositories、像素办公室、Webhooks。
- **像素办公室**：`GET /office`（零 CDN）与 macOS App「办公室」页，把 `roster.json` 里的 bot 画成工位办公区 / 休息区；`running` / `waiting_input` 在工位，`idle` 在休息区（床铺午睡 / 咖啡厅）。
- **Per-bot Webhooks**：除全局 fallback 外，可为每个 `owner_bot` 注册独立回调 URL 与可选 Bearer token；`GET /bot-webhooks` 只返回 URL 与 `has_auth`，不回显密钥。

### 典型端到端流程

![Agent Bridge 典型端到端流程图](docs/images/workflow.png)

### 数据模型

| 层级 | 含义 | 谁维护 | 主要内容 |
|-|-|-|
| Project（`P-n`） | 一项短期或长期的工作，拆解为若干 Task | 人或人让 AI 记录维护 | 状态（`planned` / `active` / `paused` / `done` / `archived`）、关联仓库、项目文档链接；进度按已完成 Task / 未取消 Task 动态计算 |
| Task / Subtask（`T-n`） | 项目拆出的工作任务，或临时小任务（可不挂项目）；子任务最多一层 | 人或人让 AI 记录维护 | 状态（`todo` / `in_progress` / `blocked` / `review` / `done` / `on_hold` / `cancelled`）、优先级、文档 / MR 等链接、关联任务、活动时间线 |
| Agent Task | 交给 Codex / Claude Code / Grok Build 的一次派发，是完成 Task 的手段 | 由派发它的 Bot 驱动，状态由 runner 自动更新 | CLI 会话、仓库 / 工作树 / 分支、执行日志与事件；可通过 `work_task_id` 绑定到 Task |
| Roster | bot 花名册（`roster.json`） | 人或 AI 维护，服务热加载 | code / name / status / project / bridge 引用；与 live SQLite 任务合并成 `effective_state` |
| Reports | 对以上对象的统计视图 | 系统自动汇总 | 任务状态分布、项目进度、Agent 执行量，支持按日 / 周导出 Markdown |

Project 和 Task 的状态由人决定。Agent Task 完成只代表一次执行结束，默认只向 Task 追加活动记录和摘要，不会自动把 Task 标为完成。一个 Task 可以对应多次 Agent Task（调研、实现、修复、复查），一个 Agent Task 最多属于一个 Task。

### 核心设计原则与边界

| 原则 | 说明 |
|-|-|
| 数据与安全边界 | 仓库代码和资料只在本机分析和落盘，不拷贝到外部助手环境。隔离工作树内的常规非破坏性命令（如 `git fetch`、只读查询、常规构建测试）可由助手审核放行；破坏性操作、代码冲突、生产操作或对外发送消息，需要人工拍板。 |
| 高可用与无感更新 | Bot 派活和 hooks 都依赖常驻服务。更新客户端（`Agent Bridge.app`）或 runner 代码时，不中断、不重启常驻服务，保证派活与回调持续在线；runner 改动对新启动的任务生效。 |
| 优雅释放会话 | Codex 任务结束时先让 `app-server` 自行退出并释放 thread-store writer 锁，再做信号兜底，保证后续 `resume` 不会撞锁。 |
| 质量保障 | macOS 客户端的编译、单测、实际启动点击和截图自检优先在独立的 macOS 环境完成；安装前用真实后端状态（含 `waiting_input` 等边缘数据）验证解码和健康检查，并确认拉起的终端或外部应用在本机确实已安装。 |
| 人与 Agent 分工 | Project / Task 记录"要做什么、做到哪一步"，由人或代人记录的 AI 维护；Agent Task 只是执行手段，其结果不替代人的验收。 |

### macOS 客户端截图

| Projects：项目卡片、进度与仓库标签 | Task 详情：分组链接可直接在浏览器打开 |
|:-:|:-:|
| ![Projects](docs/images/projects.png) | ![Task links](docs/images/task-links.png) |
| **Tasks 看板：按状态分列的工作任务** | **Reports：任务状态分布与项目进度** |
| ![Kanban](docs/images/kanban.png) | ![Reports](docs/images/reports.png) |
| **像素办公室：工位办公区 + 休息区** | **Webhooks：全局 fallback + per-bot 回调** |
| ![Pixel Office](docs/images/pixel-office.png) | ![Webhooks](docs/images/webhooks.png) |

## 使用说明（Usage Guide）

### 前置条件

- Python 3.9+（标准库即可，无 pip 依赖）
- `tmux`、`git`
- 本机已安装至少一种编码 CLI：`codex` / `claude` / `grok`
- macOS 客户端另需 macOS 14+、Xcode 15+ / Swift 5.9+

### 安装与本地服务

```bash
# 克隆后进入仓库
git clone https://github.com/northernsong/agent-bridge.git
cd agent-bridge

# 首次安装：检查依赖、写入 ~/.agent-bridge 与 ~/.agent-dispatch、可选安装 launchd/systemd
python3 -m agent_bridge init --skip-daemon

# 前台启动（开发 / 调试）
python3 -m agent_bridge serve

# 健康检查
python3 -m agent_bridge doctor
python3 -m agent_bridge health
```

浏览器打开 [http://127.0.0.1:8765/](http://127.0.0.1:8765/)（看板）或 [http://127.0.0.1:8765/office](http://127.0.0.1:8765/office)（像素办公室）。关闭页面不会停止 tmux 里的 runner。

安装后也可使用：

```bash
~/.agent-bridge/bin/agent-bridge doctor
~/.agent-bridge/bin/agent-bridge dispatch --owner-bot demo --repo {repo-path} --prompt "Summarize this repository"
```

`init` 会检查 `python3` / `tmux` / `git`，把程序放到 `~/.agent-bridge/`，创建 `~/.agent-dispatch/{logs,prompts,state}` 以及默认 worktree 根目录 `~/worktrees`，写入本地配置，并安装 launchd（macOS）或 systemd user unit（Linux）。回调地址只写入配置，不会打印到输出。升级时再执行一次 `init` 即可。

#### macOS App 构建与安装

```bash
macos/scripts/build-app.sh
open "macos/dist/Agent Bridge.app"

# 或安装到 Applications
macos/scripts/install-app.sh
```

应用默认连接 `http://127.0.0.1:8766`；若服务监听 `8765`，在 Settings 中改 Server URL，或用 `AGENT_BRIDGE_PORT=8766` 启动服务。

### 目录与配置

| 路径 | 用途 |
|-|-|
| `~/.agent-bridge/` | 程序安装目录 |
| `~/.agent-dispatch/tasks.db` | SQLite WAL 任务库 |
| `~/.agent-dispatch/logs/` | 任务日志 |
| `~/.agent-dispatch/prompts/` | 每轮提示词 |
| `~/.agent-dispatch/state/` | `pending.json` / `reply.json` / stop 标记 |
| `~/.agent-dispatch/roster.json` | bot 花名册（热加载） |
| `~/worktrees/<repo>/<slug>/` | 可选 git worktree，按仓库分组 |
| `~/.agent-dispatch/config.json` | 端口、默认模型、回调出口、`bot_webhooks`、`worktrees_dir`、`repo_roots`、`repo_scan_depth` |
| `macos/AgentBridgeApp` | 原生 SwiftUI macOS 应用（主窗口 + 菜单栏） |

可用环境变量覆盖：`AGENT_DISPATCH_HOME`、`AGENT_DISPATCH_WORKTREES_DIR`、`AGENT_DISPATCH_REPO_ROOTS`（冒号分隔）、`AGENT_BRIDGE_HOME`、`AGENT_BRIDGE_HOST`、`AGENT_BRIDGE_PORT`、`AGENT_DISPATCH_WEBHOOK_URL`、`AGENT_DISPATCH_WEBHOOK_AUTH`、`AGENT_DISPATCH_CODEX_MODEL`、`AGENT_DISPATCH_CLAUDE_MODEL`、`AGENT_DISPATCH_GROK_MODEL`。

本地仓库扫描默认根目录为 `~/project` 与 `~/dev`，深度 `3`。可在 `config.json` 设置 `repo_roots` / `repo_scan_depth`；`AGENT_DISPATCH_REPO_ROOTS` 优先于配置文件。

worktree 根目录优先级：`AGENT_DISPATCH_WORKTREES_DIR` > `config.json` 的 `worktrees_dir` > 若显式设置了 `AGENT_DISPATCH_HOME` 则使用 `<dispatch_home>/worktrees` > 默认 `~/worktrees`。新建 worktree 位于 `<worktrees_dir>/<repo_name>/<slug>`，例如 `~/worktrees/demo-webapp/cart-checkout`。`--worktree none` 会直接在 `--repo` 目录运行，用于复用已有 worktree。

`init` 可用 `--webhook-url` 和 `--webhook-auth` 写入全局回调地址与 Bearer token。token 只保存在权限为 `0600` 的 `config.json` 中，不会打印到输出。直接 webhook 回调会带上 `Authorization: Bearer <token>`。

也可在 `config.json` 的 `bot_webhooks` 中为每个 `owner_bot` 配置独立回调。派发时若未设置 `AGENT_DISPATCH_WEBHOOK_URL`，会优先使用该 bot 的 URL；per-bot 条目缺少 `auth` 时不会回落到全局 `webhook_auth`。`GET /config` 只返回已注册 bot 名称，不含 URL 或密钥。本机客户端可通过 `GET /bot-webhooks` 查看 fallback 与各 bot 的 URL 和 `has_auth`，并用 `PUT /bot-webhooks`、`PUT /bot-webhooks/fallback`、`DELETE /bot-webhooks/{owner_bot}` 编辑；任何 GET 响应都不会返回原始 token。

### 核心 CLI 工作流

```bash
# 项目管理
agent-bridge project create --name "demo-webapp" --owner demo
agent-bridge project list
agent-bridge project show P-1

# 工作任务
agent-bridge task create --title "Add webhook routing" --project P-1 --priority high
agent-bridge task list --project P-1
agent-bridge task move T-1 --status in_progress
agent-bridge task dispatch T-1 --owner-bot "01 · Frontend Bot" --repo ~/project/demo-webapp --prompt "Implement webhook routing"

# 直接派发 Agent Task
agent-bridge dispatch \
  --owner-bot "01 · Frontend Bot" \
  --repo ~/project/demo-webapp \
  --prompt "Summarize the repository structure" \
  --cli codex \
  --worktree new

# 状态 / 审批 / 续跑 / 停止
agent-bridge status --running
agent-bridge status A-xxxx --tail 40
agent-bridge reply A-xxxx --approve
agent-bridge reply A-xxxx --answer "Use example.com for the demo URL"
agent-bridge resume A-xxxx --prompt "Open a PR and paste the URL"
agent-bridge stop A-xxxx

# 报表、花名册、bot webhook
agent-bridge report --period week --format markdown
agent-bridge roster show --json
agent-bridge bot list
agent-bridge bot register "01 · Frontend Bot" --webhook-url https://example.com/webhooks/frontend-bot
```

服务已启动时，CLI 走本机 REST；服务未启动时，CLI 直接操作同一套核心逻辑和数据库。

退出码：`0` 成功，`2` 参数错误，`3` 前置检查失败，`4` 启动失败，`5` 任务不存在，`6` 任务仍在运行，`7` 窗口已不存在，`8` 任务不在 `waiting_input`。

## CLI 参考

```text
agent-bridge init [--webhook-url URL] [--webhook-auth TOKEN]
agent-bridge serve
agent-bridge dispatch --owner-bot BOT --repo PATH (--prompt TEXT | --prompt-file FILE)
                      [--cli codex|claude|grok] [--model MODEL] [--worktree new|none]
                      [--worktree-name SLUG] [--branch BRANCH]
                      [--permission default|bypass] [--approval-policy on-request|untrusted|never]
                      [--no-webhook]
agent-bridge resume TASK_ID (--prompt TEXT | --prompt-file FILE)
agent-bridge reply TASK_ID --approve | --approve-session | --deny | --answer TEXT
agent-bridge status [TASK_ID] [--owner-bot BOT] [--running] [--tail N]
agent-bridge stop TASK_ID [--force]
agent-bridge logs TASK_ID [--follow]
agent-bridge health
agent-bridge doctor
agent-bridge repos [--json] [--refresh] [--q TEXT]
agent-bridge project list|show|create|update|archive
agent-bridge task list|show|create|update|move|note|link|dispatch
agent-bridge agent-task dispatch|status|resume|reply|stop|logs
agent-bridge dispatch ... [--task T-n]
agent-bridge report [--period day|week] [--format table|json|markdown]
agent-bridge bot register OWNER_BOT --webhook-url URL
                 [--webhook-auth-env ENV | --webhook-auth-file PATH | --webhook-auth-stdin]
                 [--delete-auth-file]
agent-bridge bot list
agent-bridge bot remove OWNER_BOT
agent-bridge roster path|show|sync
agent-bridge migrate feishu [--base TOKEN] [--from-dir DIR] [--dry-run] [--include-inquiries|--no-inquiries]
```

## REST

| 方法 | 路径 | 说明 |
|-|-|-|
| `GET` | `/` | 内嵌看板 |
| `GET` | `/office` | 像素办公室（roster 可视化，零 CDN） |
| `GET` | `/roster` | bot 花名册（默认排除 archived；`?include_archived=1`） |
| `PUT/POST` | `/roster` | 校验并原子写入 `roster.json` |
| `GET` | `/health` | 健康检查 |
| `GET` | `/config` | 公开配置（含 `repo_roots`） |
| `GET` | `/bot-webhooks` | fallback 与已注册 bot webhook（含 URL / `has_auth`，不含密钥） |
| `PUT/POST` | `/bot-webhooks` | 新增或更新某个 `owner_bot` 的 webhook |
| `PUT` | `/bot-webhooks/fallback` | 更新全局 fallback webhook |
| `DELETE` | `/bot-webhooks/{owner_bot}` | 删除某个 bot webhook（路径需 URL 编码） |
| `GET` | `/repos` | 本地仓库与 worktree 清单，支持 `?refresh=1`、`?q=` |
| `POST` | `/repos/worktrees/remove` | 安全删除非主 worktree |
| `POST` | `/repos/worktrees/prune` | 清理缺失 / prunable worktree |
| `GET` | `/tasks` | 任务列表 |
| `POST` | `/tasks` | 派发 |
| `GET` | `/tasks/{task_id}` | 单个任务 |
| `POST` | `/tasks/{task_id}/resume` | 续跑 |
| `POST` | `/tasks/{task_id}/reply` | 审批 / 提问回复 |
| `POST` | `/tasks/{task_id}/stop` | 停止 |
| `GET` | `/tasks/{task_id}/logs` | SSE 日志流；`?follow=0` 返回 JSON `log_tail` |
| `GET` | `/tasks/{task_id}/events` | 任务事件时间线 |
| `GET` | `/events` | SSE 状态推送 |
| `GET/POST` | `/agent-tasks` `/agent-tasks/{id}*` | `/tasks*` 的别名 |
| `GET/POST` | `/projects` | 项目列表 / 创建；列表支持 `status` `owner` `q` |
| `GET/PATCH` | `/projects/{id}` | 项目详情（含动态进度）/ 更新 |
| `GET/POST` | `/work-tasks` | 工作任务列表 / 创建 |
| `GET/PATCH` | `/work-tasks/{id}` | 工作任务详情 / 更新 |
| `POST` | `/work-tasks/{id}/dispatch` | 派发绑定该工作任务的 Agent Task |
| `POST/DELETE` | `/work-tasks/{id}/agent-tasks/{agent_task_id}` | 手工关联 / 取消关联 |
| `GET/POST` | `/work-tasks/{id}/activity` | 活动时间线 / 手工备注 |
| `GET` | `/reports/overview` `/reports/tasks` `/reports/agent-tasks` | 进度与工作量报表 |
| `GET` | `/reports/export?format=markdown&period=week` | 日报 / 周报 Markdown |

删除 worktree 时会拒绝主工作树、拒绝仍有 `running` / `waiting_input` 任务的目录，以及未传 `force: true` 的脏 worktree。

## 状态

Agent Task 统一使用 7 个状态：`registered`、`running`、`waiting_input`、`done`、`failed`、`stopped`、`lost`。物理表名仍为 `tasks`。

领域模型分三层：

- Project（`P-n`）：`planned|active|paused|done|archived`
- Work Task（`T-n`）：`todo|in_progress|blocked|review|done|on_hold|cancelled`，优先级 `urgent|high|normal|low`
- Agent Task：现有 CLI 派发记录，可通过 `work_task_id` 绑定到 Work Task

项目进度按 `done_tasks / non_cancelled_tasks` 动态计算。`task_auto_start_on_dispatch` 默认为 true；`task_auto_review_on_agent_done` 默认为 false，且 Agent Task 完成时不会自动把 Work Task 标为 `done`。SQLite schema 版本为 4，已有 `tasks.db` 会在启动时就地升级。`--no-webhook` 会把任务的 `notify_enabled` 记为 0，后续 `waiting_input` / 终态 / `stop` / `resume` 都跳过 webhook 与 `notify_script`。

审批 / 提问回环：

1. CLI 发出 ServerRequest
2. runner 写入 `state/{task_id}.pending.json`，状态变为 `waiting_input`
3. `reply` 写入 `state/{task_id}.reply.json`
4. runner 经 stdin 回传 JSON-RPC response，CLI 原地继续

终态回调按 `(task_id, turn_no)` / `notified_turn` 去重。Grok Build 可能继承 Claude Code 的 Stop hook，同一轮只转发一次终态。`waiting_input` 不去重为终态。

## 默认模型与权限

| CLI | 默认模型 | 默认权限 |
|-|-|-|
| Codex | `gpt-6.3-astra` | sandbox `workspace-write`，`approvalPolicy=on-request` |
| Claude Code | 可配置，未设置时沿用 CLI 默认模型 | `acceptEdits` |
| Grok Build | `grok-4.7` | 默认询问权限 |

`bypass` / `never` 只允许在独立 worktree 中显式开启。禁止使用 6.1 系列模型。

## 如何让 AI 接入 agent-bridge（AI Agent Integration Guide）

本节说明任意具备 shell / HTTP 能力的 AI 助手（Grok Bot、Claude、Codex/ChatGPT 编排器、OpenClaw，或自建 LLM agent）如何把本地编码任务委托给 `agent-bridge`，再由本机 `codex` / `claude` / `grok` 执行。

### 1. 接入架构

```text
你的 AI 助手 (chat / orchestrator)
        │  CLI 或 REST
        ▼
agent-bridge 常驻服务  (127.0.0.1)
        │  tmux runner
        ▼
本机 Codex / Claude Code / Grok Build
        │  waiting_input / 终态
        ▼
per-bot webhook 回调 → 你的 AI 助手继续决策
```

要点：

- **代码与密钥留在本机**。外部助手只拿到 `task_id`、状态摘要和你主动转发的日志片段。
- **统一入口**：用同一个 `--owner-bot` 标识调用方；回调按该名字路由到独立 webhook。
- **双向控制**：审批 / 追问时任务停在 `waiting_input`，助手用 `reply` 放行；一轮结束后用 `resume` 追加下一轮指令。

### 2. 任务派发与双向控制

**CLI 派发：**

```bash
agent-bridge dispatch \
  --owner-bot "my-assistant" \
  --repo /Users/dev/project/demo-webapp \
  --prompt-file /tmp/prompt.md \
  --cli codex \
  --worktree new \
  --worktree-name cart-checkout
```

**REST 派发：**

```bash
curl -s http://127.0.0.1:8765/tasks -H 'Content-Type: application/json' -d '{
  "owner_bot": "my-assistant",
  "repo": "/Users/dev/project/demo-webapp",
  "prompt": "Implement cart checkout and add tests",
  "cli": "codex",
  "worktree": "new",
  "worktree_name": "cart-checkout"
}'
```

读返回 JSON 中的 `task_id`，再用：

```bash
agent-bridge status A-xxxx --tail 80
# 或
curl -s http://127.0.0.1:8765/tasks/A-xxxx
```

处理 `waiting_input`：

```bash
agent-bridge reply A-xxxx --approve                 # 批准本次请求
agent-bridge reply A-xxxx --approve-session         # 本会话后续同类请求自动通过
agent-bridge reply A-xxxx --deny                    # 拒绝
agent-bridge reply A-xxxx --answer "Use port 8080"  # 回答追问
```

多轮续跑（同一 `session_id`，`turn_no + 1`）：

```bash
agent-bridge resume A-xxxx --prompt "Push the branch and open a pull request"
```

绑定工作任务：

```bash
agent-bridge task dispatch T-1 \
  --owner-bot "my-assistant" \
  --repo /Users/dev/project/demo-webapp \
  --prompt "Implement the linked PRD section"
```

### 3. Per-bot Webhook 回调

注册（密钥优先走环境变量或文件，避免出现在 shell history / skill 文本里）：

```bash
export MY_BOT_WEBHOOK_AUTH='replace-me'
agent-bridge bot register "my-assistant" \
  --webhook-url https://example.com/webhooks/my-bot \
  --webhook-auth-env MY_BOT_WEBHOOK_AUTH

agent-bridge bot list
```

示例回调 JSON（`waiting_input`）：

```json
{
  "source": "dispatch-wrapper",
  "event": "waiting_input",
  "task_id": "A-xxxx",
  "owner_bot": "my-assistant",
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

示例终态回调（`event: stop`）额外含 `exit_code`、`tail_output` 等。处理原则：

- 用 `(task_id, turn_no)` 做幂等；同一轮终态只会成功投递一次（`notified_turn`）。
- `waiting_input` 不是终态，可多次到达，每次都需要 `reply`。
- 未配置该 bot webhook 时回落到全局 `webhook_url`；也可用 `--no-webhook` 跳过本任务全部回调。

macOS App 的 Webhooks 页可查看 / 编辑 fallback 与各 bot URL；密钥只显示「已配置 / 未配置」。

### 4. 像素办公室与 `roster.json`

`roster.json` 默认路径：`~/.agent-dispatch/roster.json`（可用 `AGENT_DISPATCH_HOME` 覆盖）。服务按文件 mtime **热加载**。

最小 schema：

```json
{
  "version": 1,
  "section_id": "demo-office",
  "next_index": 6,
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
      "archived_at": null
    }
  ]
}
```

`name` 必须与派发时的 `--owner-bot` 一致，才会把 live 任务合并进 `effective_state`：

| `effective_state` | 含义 | 办公室位置 |
|-|-|-|
| `active` | roster 标为 active，或有 `running` 任务 | 工位办公区 |
| `waiting_input` | 有 `waiting_input` 任务 | 工位办公区（问号气泡） |
| `idle` | 无活跃任务 | 休息区（床铺 / 咖啡厅） |
| `archived` | 已归档 | 默认不展示 |

API / CLI：

```bash
# 读取（含 effective_state 与 active_tasks）
curl -s http://127.0.0.1:8765/roster
agent-bridge roster show --json

# 原子替换
curl -s -X PUT http://127.0.0.1:8765/roster \
  -H 'Content-Type: application/json' \
  --data-binary @roster.json
agent-bridge roster sync --file ./roster.json

# 可视化
open http://127.0.0.1:8765/office
```

### 5. 可直接粘贴的 AI Prompt / Skill 模板

把下面片段交给你的 AI 助手（系统提示或 skill），即可立刻使用 `agent-bridge`：

```markdown
# Skill: local agent-bridge

You run on a machine with `agent-bridge` installed. Use it to delegate coding
work to local Codex / Claude Code / Grok Build. Never paste webhook URLs,
tokens, or secrets into chat, memory, or this skill.

## Bootstrap
1. `agent-bridge doctor` and `agent-bridge health` must succeed.
2. Your owner name is `{BOT_NAME}`. Always pass `--owner-bot {BOT_NAME}`.
3. Prefer isolated worktrees: `--worktree new --worktree-name {slug}`.
   Reuse an existing worktree with `--repo {path} --worktree none`.

## Dispatch
agent-bridge dispatch --owner-bot {BOT_NAME} --repo {repo} \
  --prompt-file {file} [--cli codex|claude|grok] [--model {model}] \
  [--worktree new|none] [--worktree-name {slug}] [--purpose {purpose}]

Read JSON for `task_id`. Confirm with `agent-bridge status {task_id}` that
status is `running` and `session_id` is set. A CLI receipt alone is not enough.

## waiting_input
When a webhook/callback arrives with event=waiting_input:
1. `agent-bridge status {task_id}`
2. After the user confirms (or policy already decides):
   `agent-bridge reply {task_id} --approve | --approve-session | --deny | --answer "{text}"`

## Resume / stop / report
- Next turn: `agent-bridge resume {task_id} --prompt-file {file}`
- Stop: `agent-bridge stop {task_id}`
- Work tracking: `agent-bridge project …` / `agent-bridge task …`
- Optional roster sync: keep `~/.agent-dispatch/roster.json` `name` == `{BOT_NAME}`

## Models
Default to Codex `gpt-6.3-astra`. Never use a 6.1 model. Use middle permissions;
bypass only inside a dedicated worktree.

## Safety
Company repos and private material stay on the user's computer. Do not copy
source trees into external chat context. Destructive git / prod actions need
explicit human approval.
```

更完整的可复用模板见 [`skill/SKILL.md`](skill/SKILL.md)。模板不含本机路径、密钥、会话记录或固定 Bot ID。

## 测试

```bash
python3 -m pytest tests -q
# 或
python3 -m unittest discover -s tests -v

cd macos/AgentBridgeApp && swift test
```

测试使用 mock 的 Codex / Claude / Grok 可执行文件，不依赖真实 CLI 账号。

## macOS 应用

原生 SwiftUI 客户端见 [`macos/README.md`](macos/README.md)。应用直接请求本机 JSON API；办公室页通过 `WKWebView` 加载本机 `/office`，Webhooks 页为原生 SwiftUI。

## Skill

可复用模板见 [`skill/SKILL.md`](skill/SKILL.md)。模板不含本机路径、密钥、会话记录或固定 Bot ID。

## License

本项目采用 [MIT License](LICENSE)。Copyright (c) 2026 northernsong。
