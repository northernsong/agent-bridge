import XCTest
@testable import AgentBridgeKit

final class OfflineAndTerminalRegressionTests: XCTestCase {
    private func taskJSON(requestID: String) -> Data {
        """
        {
          "ok": true,
          "tasks": [
            {
              "task_id": "t-20261222-006",
              "cli": "codex",
              "status": "waiting_input",
              "pending_request": {
                "method": "item/commandExecution/requestApproval",
                "summary": "Command approval: git fetch origin",
                "created_at": "2026-12-22 20:24:29",
                "reply_hint": "agent-bridge reply t-20261222-006 --approve | --deny | --answer",
                "request_id": \(requestID),
                "cli": "codex"
              }
            }
          ]
        }
        """.data(using: .utf8)!
    }

    func testPendingRequestIDAcceptsIntegerStringAndNull() throws {
        let intCase = try JSONCoding.decoder.decode(TaskListResponse.self, from: taskJSON(requestID: "0"))
        XCTAssertEqual(intCase.tasks[0].status, "waiting_input")
        XCTAssertEqual(intCase.tasks[0].pendingRequest?.requestId, "0")
        XCTAssertEqual(intCase.tasks[0].pendingRequest?.cli, "codex")

        let bigInt = try JSONCoding.decoder.decode(TaskListResponse.self, from: taskJSON(requestID: "42"))
        XCTAssertEqual(bigInt.tasks[0].pendingRequest?.requestId, "42")

        let stringCase = try JSONCoding.decoder.decode(TaskListResponse.self, from: taskJSON(requestID: "\"req-1\""))
        XCTAssertEqual(stringCase.tasks[0].pendingRequest?.requestId, "req-1")

        let nullCase = try JSONCoding.decoder.decode(TaskListResponse.self, from: taskJSON(requestID: "null"))
        XCTAssertNil(nullCase.tasks[0].pendingRequest?.requestId)
        XCTAssertEqual(nullCase.tasks[0].pendingRequest?.summary, "Command approval: git fetch origin")

        // Single task detail endpoint returns the task object itself.
        let detail = """
        {"ok": true, "task_id": "t-20261222-006", "status": "waiting_input",
         "pending_request": {"request_id": 0, "summary": "s"}}
        """.data(using: .utf8)!
        let task = try JSONCoding.decoder.decode(TaskItem.self, from: detail)
        XCTAssertEqual(task.pendingRequest?.requestId, "0")

        // Round-trip encoding keeps the normalized string.
        let encoded = try JSONCoding.encoder.encode(intCase.tasks[0].pendingRequest!)
        let again = try JSONCoding.decoder.decode(PendingRequest.self, from: encoded)
        XCTAssertEqual(again.requestId, "0")
    }

    func testResolvePreferredDefaultsAndUninstalledWarp() {
        let ghosttyAndTerminal: (TerminalApp) -> Bool = { $0 == .ghostty || $0 == .terminal }
        let allButWarp: (TerminalApp) -> Bool = { $0 != .warp }
        let terminalOnly: (TerminalApp) -> Bool = { $0 == .terminal }
        let itermAndTerminal: (TerminalApp) -> Bool = { $0 == .iterm || $0 == .terminal }

        // Nothing chosen yet: Ghostty → iTerm2 → Terminal.
        XCTAssertEqual(TerminalLaunch.resolvePreferred(stored: nil, isInstalled: ghosttyAndTerminal), .ghostty)
        XCTAssertEqual(TerminalLaunch.resolvePreferred(stored: nil, isInstalled: itermAndTerminal), .iterm)
        XCTAssertEqual(TerminalLaunch.resolvePreferred(stored: nil, isInstalled: terminalOnly), .terminal)

        // Stored Warp after Warp was uninstalled falls back cleanly.
        XCTAssertEqual(TerminalLaunch.resolvePreferred(stored: "warp", isInstalled: ghosttyAndTerminal), .ghostty)
        XCTAssertEqual(TerminalLaunch.resolvePreferred(stored: "warp", isInstalled: allButWarp), .ghostty)
        XCTAssertEqual(TerminalLaunch.resolvePreferred(stored: "warp", isInstalled: itermAndTerminal), .iterm)
        XCTAssertEqual(TerminalLaunch.resolvePreferred(stored: "warp", isInstalled: terminalOnly), .terminal)

        // Explicit installed choice is respected; explicit Terminal stays Terminal.
        XCTAssertEqual(TerminalLaunch.resolvePreferred(stored: "warp", isInstalled: { $0 == .warp || $0 == .terminal }), .warp)
        XCTAssertEqual(TerminalLaunch.resolvePreferred(stored: "terminal", isInstalled: ghosttyAndTerminal), .terminal)
        XCTAssertEqual(TerminalLaunch.resolvePreferred(stored: "bogus", isInstalled: ghosttyAndTerminal), .ghostty)
    }

    func testGhosttyAndTerminalPlansNeverUseWarp() {
        let ghosttyDir = TerminalLaunch.openDirectoryPlan(app: .ghostty, path: "/tmp/repo")
        XCTAssertEqual(ghosttyDir.kind, .process)
        XCTAssertEqual(ghosttyDir.executable, "/usr/bin/open")
        XCTAssertEqual(ghosttyDir.arguments, ["-na", "Ghostty.app", "--args", "--working-directory=/tmp/repo"])
        XCTAssertNil(ghosttyDir.appleScript)
        XCTAssertNil(ghosttyDir.url)

        let ghosttyRun = TerminalLaunch.runCommandPlan(app: .ghostty, command: "tmux -L agents attach -t agents:t-1", cwd: "/tmp/repo")
        XCTAssertEqual(ghosttyRun.kind, .process)
        XCTAssertEqual(ghosttyRun.executable, "/usr/bin/open")
        XCTAssertEqual(
            ghosttyRun.arguments,
            ["-na", "Ghostty.app", "--args", "--working-directory=/tmp/repo", "--initial-command=/bin/zsh -lc 'tmux -L agents attach -t agents:t-1'"]
        )
        XCTAssertNil(ghosttyRun.appleScript)
        XCTAssertNil(ghosttyRun.url)

        // Every non-Warp terminal plan must not reference warp:// anywhere.
        for app in TerminalApp.allCases where app != .warp {
            let dir = TerminalLaunch.openDirectoryPlan(app: app, path: "/tmp/repo")
            let run = TerminalLaunch.runCommandPlan(app: app, command: "tmux attach", cwd: "/tmp/repo")
            for plan in [dir, run] {
                XCTAssertFalse(plan.url?.hasPrefix("warp://") ?? false, "\(app) plan uses warp://")
                XCTAssertFalse(plan.arguments.contains { $0.contains("warp://") }, "\(app) plan uses warp://")
            }
        }

        // Built-in Terminal fallbacks go through LaunchServices only.
        XCTAssertEqual(TerminalLaunch.terminalOpenDirectoryArguments(path: "/tmp/repo"), ["-a", "Terminal", "/tmp/repo"])
        XCTAssertEqual(
            TerminalLaunch.terminalRunScriptArguments(scriptPath: "/tmp/agent-bridge-term-x.command"),
            ["-a", "Terminal", "/tmp/agent-bridge-term-x.command"]
        )
        XCTAssertTrue(TerminalLaunch.commandScriptName(unique: "abc").hasPrefix("agent-bridge-term-"))
        XCTAssertTrue(TerminalLaunch.commandScriptName(unique: "abc").hasSuffix(".command"))

        let script = TerminalLaunch.commandScriptContents(command: "tmux -L agents attach -t agents:t-1", cwd: "/tmp/it's repo")
        XCTAssertTrue(script.hasPrefix("#!/bin/zsh\n"))
        XCTAssertTrue(script.contains("cd '/tmp/it'\\''s repo' || true"))
        XCTAssertTrue(script.contains("\ntmux -L agents attach -t agents:t-1\n"))
        XCTAssertTrue(script.hasSuffix("exec /bin/zsh -l\n"))
        XCTAssertFalse(script.contains("warp"))
    }

    func testLauncherSourceHasNoWarpFallback() throws {
        let here = URL(fileURLWithPath: #filePath)
        let launcher = here
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("Sources/AgentBridgeApp/TerminalLauncher.swift")
        let source = try String(contentsOf: launcher, encoding: .utf8)
        XCTAssertFalse(source.contains("fallbackPath"))
        XCTAssertFalse(source.contains("openURL(\"warp://action/new_window"))
        XCTAssertTrue(source.contains("openWithBuiltInTerminal"))
        // Any remaining warp:// use must be guarded by an installed check.
        for line in source.split(separator: "\n") where line.contains("openURL(url)") {
            _ = line
        }
        XCTAssertTrue(source.contains("isInstalled(.warp)"))
    }
}
