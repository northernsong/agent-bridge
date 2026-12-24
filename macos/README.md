# Agent Bridge macOS 应用

纯原生 SwiftUI 客户端：主窗口 + 菜单栏。应用直接请求本机 `agent-bridge` JSON API，不使用 `WKWebView` 包装网页看板。

默认连接 `http://127.0.0.1:8766`，可在 Settings 中修改。若本地服务仍监听 `8765`，把 URL 改成 `http://127.0.0.1:8765`，或用 `AGENT_BRIDGE_PORT=8766` 启动服务。

## 要求

- macOS 14+
- Xcode 15+ / Swift 5.9+
- 已运行的 `agent-bridge serve`

## 开发

```bash
cd macos/AgentBridgeApp
swift test
swift build -c release
swift run AgentBridgeApp
```

未打包运行时，系统通知可能不可用；菜单栏和主窗口仍可使用。

## 打包

```bash
macos/scripts/build-app.sh
open "macos/dist/Agent Bridge.app"
```

脚本会编译 release 二进制，生成 `Info.plist`、应用图标，并输出可双击运行的 `Agent Bridge.app`。

安装到 `/Applications`：

```bash
macos/scripts/install-app.sh
```

也可以传入自定义目标路径：

```bash
macos/scripts/install-app.sh "$HOME/Applications/Agent Bridge.app"
```

## 功能

- 菜单栏显示连接状态、运行中任务数，以及 `waiting_input` 高亮
- 主窗口侧栏：Projects、Tasks（工作任务，List / Kanban）、Agent Tasks（All / Running / Waiting / Done / Failed）、Reports、Repositories（按 group 分组、可搜索）、办公室（像素办公室 `/office`）、Webhooks / 回调路由
- Projects：列表卡片、新建 / 编辑 / 归档、进度条、可点击仓库芯片（跳到 Repositories 并选中匹配仓库），以及跳转到该项目的 Tasks
- 项目与任务中的链接可直接在默认浏览器打开，旁边保留 Copy URL；链接按 kind 分组（PRD / Doc、MR / PR、Wiki、Link）
- Tasks：按项目 / 状态 / 优先级 / 来源 / 搜索筛选；详情含描述、子任务、关联任务、可点击链接、已绑定 Agent Task、一键 Dispatch to Agent、活动时间线与备注
- Agent Tasks 详情：Created / Completed 时间戳、运行中任务的 `tmux attach`（Copy + Open in Terminal，会在所选终端里直接执行）、结束后的 Resume Session、日志、事件、停止、Approve / Deny / 自定义回复；若已绑定 Work Task 会显示徽章并可跳转
- Reports：KPI、Swift Charts、按后端支持的 `day` / `week` 导出 Markdown（复制到剪贴板并可用保存面板写入文件）
- 仓库详情：Finder / Terminal / Cursor / IDEA / Copy Path，以及 worktree 列表与安全 Remove / Prune
- Webhooks：查看全局 fallback 与各 bot 注册情况，支持新增 / 编辑 / 删除；密钥用 SecureField 填写，编辑时留空则保留现有密钥，也可清除现有密钥
- Settings（`⌘,`）里选择全局终端：Terminal、Ghostty、iTerm2、Warp、WezTerm、Kitty、Alacritty
- 侧栏底部服务状态可打开 Server Management：Start / Stop / Restart，以及 Launch at Login（`RunAtLoad`）
- 轮询发现新的 `waiting_input` 或 `done` / `failed` 时发送 macOS 通知
- 自动跟随系统浅色 / 深色外观
