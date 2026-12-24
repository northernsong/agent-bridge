import XCTest
@testable import AgentBridgeKit

final class FeedbackLogicTests: XCTestCase {
    func testTaskListTimestampsUseCreatedAndCompletedClocks() {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone.current
        let now = DateParsing.parse("2026-12-22 16:05:00")!

        let active = DateParsing.taskListTimestamp(
            createdAt: "2026-12-22 14:20:00",
            completedAt: nil,
            isFinished: false,
            now: now,
            calendar: calendar
        )
        XCTAssertEqual(active, "Created 14:20")
        XCTAssertFalse(active.contains("m"))
        XCTAssertFalse(active.contains("→"))

        let finished = DateParsing.taskListTimestamp(
            createdAt: "2026-12-22 14:20:00",
            completedAt: "2026-12-22 14:35:00",
            isFinished: true,
            now: now,
            calendar: calendar
        )
        XCTAssertEqual(finished, "Created 14:20 · Done 14:35")

        let otherDay = DateParsing.taskListTimestamp(
            createdAt: "2026-12-21 09:05:00",
            completedAt: "2026-12-21 11:40:00",
            isFinished: true,
            now: now,
            calendar: calendar
        )
        XCTAssertEqual(otherDay, "Created Dec 21 09:05 · Done Dec 21 11:40")
    }

    func testAttachAndResumeState() {
        let running = task("t-run", status: "running", session: "sess-1")
        XCTAssertTrue(TaskLogic.isAttachable(running))
        XCTAssertFalse(TaskLogic.canResume(running))

        let waiting = task("t-wait", status: "waiting_input", session: "sess-2")
        XCTAssertTrue(TaskLogic.isAttachable(waiting))
        XCTAssertFalse(TaskLogic.canResume(waiting))

        let starting = TaskLogic.isAttachable(status: "starting", tmuxAlive: nil)
        XCTAssertTrue(starting)

        let done = task("t-done", status: "done", session: "sess-3")
        XCTAssertFalse(TaskLogic.isAttachable(done))
        XCTAssertTrue(TaskLogic.canResume(done))
        XCTAssertEqual(DateParsing.taskListTimestamp(for: done, now: DateParsing.parse("2026-12-22 16:00:00")!), "Created 14:20 · Done 14:35")

        let doneWithoutSession = task("t-empty", status: "done", session: "  ")
        XCTAssertFalse(TaskLogic.canResume(doneWithoutSession))

        let stopped = task("t-stop", status: "stopped", session: "sess-4")
        XCTAssertFalse(TaskLogic.isAttachable(stopped))
        XCTAssertTrue(TaskLogic.canResume(stopped))

        let failed = task("t-fail", status: "failed", session: "sess-5")
        XCTAssertTrue(TaskLogic.canResume(failed))

        let cancelled = TaskLogic.canResume(status: "cancelled", sessionId: "sess-6", tmuxAlive: false)
        XCTAssertTrue(cancelled)

        var stillAlive = done
        stillAlive.tmuxAlive = true
        XCTAssertTrue(TaskLogic.isAttachable(stillAlive))
        XCTAssertFalse(TaskLogic.canResume(stillAlive))
    }

    func testTerminalCommandPlansAutoRunAndFallBack() {
        XCTAssertEqual(
            TerminalLaunch.resolvePreferred(stored: "ghostty", isInstalled: { $0 == .terminal }),
            .terminal
        )
        XCTAssertEqual(
            TerminalLaunch.resolvePreferred(stored: "warp", isInstalled: { $0 == .warp || $0 == .terminal }),
            .warp
        )
        XCTAssertEqual(TerminalApp.parse("nope"), .terminal)

        let terminal = TerminalLaunch.runCommandPlan(
            app: .terminal,
            command: "tmux -L agents attach -t agents:t-1",
            cwd: "/tmp/repo"
        )
        XCTAssertEqual(terminal.kind, .appleScript)
        XCTAssertTrue(terminal.appleScript?.contains("do script \"tmux -L agents attach -t agents:t-1\"") == true)
        XCTAssertTrue(terminal.appleScript?.contains("activate") == true)

        let ghostty = TerminalLaunch.runCommandPlan(
            app: .ghostty,
            command: "tmux attach",
            cwd: "/tmp/work"
        )
        XCTAssertEqual(ghostty.executable, "/usr/bin/open")
        XCTAssertTrue(ghostty.arguments.contains("--working-directory=/tmp/work"))
        XCTAssertTrue(ghostty.arguments.contains("--initial-command=/bin/zsh -lc 'tmux attach'"))
        XCTAssertEqual(ghostty.kind, .process)
        XCTAssertNil(ghostty.appleScript)

        let iterm = TerminalLaunch.openDirectoryPlan(app: .iterm, path: "/tmp/repo")
        XCTAssertTrue(iterm.appleScript?.contains("write text") == true)
        XCTAssertTrue(iterm.appleScript?.contains("cd '/tmp/repo'") == true)

        let warp = TerminalLaunch.runCommandPlan(app: .warp, command: "tmux attach", cwd: "/tmp/repo")
        XCTAssertEqual(warp.kind, .warpLaunchConfig)
        XCTAssertEqual(warp.url, "warp://launch/Agent%20Bridge%20Attach")
        XCTAssertTrue(warp.warpConfigYAML?.contains("exec: \"tmux attach\"") == true)
        XCTAssertTrue(warp.warpConfigYAML?.contains("cwd: /tmp/repo") == true)

        let wez = TerminalLaunch.runCommandPlan(app: .wezterm, command: "echo hi", cwd: "/work")
        XCTAssertTrue(wez.arguments.contains("--cwd"))
        XCTAssertTrue(wez.arguments.contains("/work"))
        XCTAssertTrue(wez.arguments.contains("echo hi"))

        let kitty = TerminalLaunch.openDirectoryPlan(app: .kitty, path: "/work")
        XCTAssertTrue(kitty.arguments.contains("--directory"))
        XCTAssertTrue(kitty.arguments.contains("/work"))

        let alacritty = TerminalLaunch.runCommandPlan(app: .alacritty, command: "pwd", cwd: "/work")
        XCTAssertTrue(alacritty.arguments.contains("--working-directory"))
        XCTAssertTrue(alacritty.arguments.contains("-e"))
        XCTAssertTrue(alacritty.arguments.contains("pwd"))
    }

    func testRunAtLoadRoundTripPreservesOtherKeys() throws {
        let original = """
        <?xml version="1.0" encoding="UTF-8"?>
        <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
        <plist version="1.0">
        <dict>
          <key>Label</key>
          <string>com.agent-bridge</string>
          <key>ProgramArguments</key>
          <array>
            <string>/usr/bin/python3</string>
            <string>-m</string>
            <string>agent_bridge</string>
            <string>serve</string>
          </array>
          <key>RunAtLoad</key>
          <true/>
          <key>KeepAlive</key>
          <true/>
          <key>WorkingDirectory</key>
          <string>/Users/dev/.agent-bridge</string>
        </dict>
        </plist>
        """.data(using: .utf8)!

        XCTAssertTrue(try LaunchdSupport.readRunAtLoad(from: original))
        let disabled = try LaunchdSupport.writeRunAtLoad(false, into: original)
        XCTAssertFalse(try LaunchdSupport.readRunAtLoad(from: disabled))
        let enabled = try LaunchdSupport.writeRunAtLoad(true, into: disabled)
        XCTAssertTrue(try LaunchdSupport.readRunAtLoad(from: enabled))

        let object = try PropertyListSerialization.propertyList(from: enabled, options: [], format: nil)
        let dict = try XCTUnwrap(object as? [String: Any])
        XCTAssertEqual(dict["Label"] as? String, "com.agent-bridge")
        XCTAssertEqual(dict["KeepAlive"] as? Bool, true)
        XCTAssertEqual(dict["WorkingDirectory"] as? String, "/Users/dev/.agent-bridge")
        let args = try XCTUnwrap(dict["ProgramArguments"] as? [String])
        XCTAssertEqual(args, ["/usr/bin/python3", "-m", "agent_bridge", "serve"])

        XCTAssertEqual(LaunchdSupport.startArguments(uid: 501, plistPath: "/tmp/com.agent-bridge.plist"), [
            "bootstrap", "gui/501", "/tmp/com.agent-bridge.plist",
        ])
        XCTAssertEqual(LaunchdSupport.stopArguments(uid: 501), ["bootout", "gui/501/com.agent-bridge"])
        XCTAssertEqual(LaunchdSupport.restartArguments(uid: 501), ["kickstart", "-k", "gui/501/com.agent-bridge"])

        let printed = """
        gui/501/com.agent-bridge = {
            state = running
            pid = 4321
        }
        """
        let status = LaunchdSupport.parsePrintOutput(printed)
        XCTAssertTrue(status.running)
        XCTAssertEqual(status.pid, 4321)
        XCTAssertEqual(status.state, "running")
    }

    func testIDEACandidatesIncludeToolboxAndApplications() {
        let paths = IntelliJLocator.candidateAppPaths(home: "/Users/dev")
        XCTAssertTrue(paths.contains("/Applications/IntelliJ IDEA.app"))
        XCTAssertTrue(paths.contains("/Applications/IntelliJ IDEA CE.app"))
        XCTAssertTrue(paths.contains("/Users/dev/Applications/IntelliJ IDEA Ultimate.app"))
        XCTAssertTrue(IntelliJLocator.toolboxSearchRoots(home: "/Users/dev").contains {
            $0.contains("JetBrains/Toolbox/apps")
        })
        XCTAssertTrue(IntelliJLocator.looksLikeIDEAApp("/tmp/IntelliJ IDEA CE.app"))
        XCTAssertFalse(IntelliJLocator.looksLikeIDEAApp("/tmp/Cursor.app"))
    }

    private func task(_ id: String, status: String, session: String) -> TaskItem {
        TaskItem(
            taskId: id,
            sessionId: session,
            status: status,
            updatedAt: "2026-12-22 14:35:00",
            createdAt: "2026-12-22 14:20:00"
        )
    }
}
