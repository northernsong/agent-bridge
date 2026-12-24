import XCTest
@testable import AgentBridgeKit

final class ModelDecodingTests: XCTestCase {
    func testDecodeHealthAndTasks() throws {
        let healthJSON = """
        {
          "ok": true,
          "service": "agent-bridge",
          "version": "0.1.0",
          "host": "127.0.0.1",
          "port": 8766,
          "runners_alive": 2,
          "db_path": "/tmp/tasks.db",
          "counts": {"running": 1, "waiting_input": 1, "done": 3}
        }
        """.data(using: .utf8)!
        let health = try JSONCoding.decoder.decode(HealthResponse.self, from: healthJSON)
        XCTAssertTrue(health.ok)
        XCTAssertEqual(health.runnersAlive, 2)
        XCTAssertEqual(health.counts?["waiting_input"], 1)

        let tasksJSON = """
        {
          "ok": true,
          "tasks": [
            {
              "task_id": "t-20261222-001",
              "owner_bot": "demo",
              "purpose": "scan repos",
              "cli": "grok",
              "model": "grok-4.7",
              "status": "waiting_input",
              "repo_path": "/Users/dev/project/engine/alpha",
              "worktree_path": "/Users/dev/worktrees/alpha/scan-repos",
              "branch": "agent/scan-repos",
              "attach_cmd": "tmux -L agents attach -t agents:t-20261222-001",
              "created_at": "2026-12-22 00:41:00",
              "updated_at": "2026-12-22 00:42:00",
              "pending_request": {"method": "session/request_permission", "summary": "Allow edit?"}
            }
          ]
        }
        """.data(using: .utf8)!
        let listing = try JSONCoding.decoder.decode(TaskListResponse.self, from: tasksJSON)
        XCTAssertEqual(listing.tasks.count, 1)
        XCTAssertEqual(listing.tasks[0].taskId, "t-20261222-001")
        XCTAssertEqual(listing.tasks[0].pendingRequest?.summary, "Allow edit?")
        XCTAssertEqual(listing.tasks[0].repoName, "scan-repos")
    }

    func testDecodeRepoInventoryAndEvents() throws {
        let reposJSON = """
        {
          "ok": true,
          "repo_roots": ["/Users/dev/project"],
          "repo_scan_depth": 3,
          "cached": false,
          "repo_count": 1,
          "repos": [
            {
              "name": "alpha",
              "group": "engine",
              "path": "/Users/dev/project/engine/alpha",
              "branch": "main",
              "head_sha": "abc123",
              "remote_url": "git@example.com:alpha.git",
              "dirty_count": 2,
              "staged": 1,
              "unstaged": 0,
              "untracked": 1,
              "ahead": 0,
              "behind": 1,
              "last_commit_at": "2026-12-22T00:40:00+08:00",
              "last_commit_subject": "init",
              "worktree_count": 2,
              "active_task_count": 1,
              "worktrees": [
                {
                  "path": "/Users/dev/project/engine/alpha",
                  "branch": "main",
                  "head_sha": "abc123",
                  "is_main": true,
                  "is_dirty": true,
                  "dirty_count": 2,
                  "exists": true,
                  "tasks": []
                },
                {
                  "path": "/Users/dev/worktrees/alpha/scan-repos",
                  "branch": "agent/scan-repos",
                  "head_sha": "abc123",
                  "is_main": false,
                  "is_dirty": false,
                  "dirty_count": 0,
                  "exists": true,
                  "tasks": [
                    {"task_id": "t-20261222-001", "status": "running", "purpose": "scan repos"}
                  ]
                }
              ]
            }
          ]
        }
        """.data(using: .utf8)!
        let inventory = try JSONCoding.decoder.decode(RepoInventory.self, from: reposJSON)
        XCTAssertEqual(inventory.repos.first?.group, "engine")
        XCTAssertEqual(inventory.repos.first?.worktrees.count, 2)
        XCTAssertEqual(inventory.repos.first?.worktrees.last?.tasks?.first?.taskId, "t-20261222-001")

        let eventsJSON = """
        {"ok": true, "events": [{"id": 1, "task_id": "t-1", "turn_no": 1, "event": "dispatch", "detail": "grok", "created_at": "2026-12-22 00:41:00"}]}
        """.data(using: .utf8)!
        let events = try JSONCoding.decoder.decode(TaskEventsResponse.self, from: eventsJSON)
        XCTAssertEqual(events.events.first?.event, "dispatch")
    }

    func testDecodeBotWebhooksResponseWithoutSecrets() throws {
        let json = """
        {
          "ok": true,
          "fallback": {
            "configured": true,
            "url": "https://global.example.test/hook",
            "has_auth": true
          },
          "bots": [
            {
              "owner_bot": "dazongguan",
              "url": "https://guan.example.test/hook",
              "has_auth": false
            },
            {
              "owner_bot": "程序员bot",
              "url": "https://coder.example.test/hook",
              "has_auth": true
            }
          ]
        }
        """.data(using: .utf8)!
        let payload = try JSONCoding.decoder.decode(BotWebhooksResponse.self, from: json)
        XCTAssertEqual(payload.fallback.url, "https://global.example.test/hook")
        XCTAssertTrue(payload.fallback.hasAuth)
        XCTAssertEqual(payload.bots.map(\.ownerBot), ["dazongguan", "程序员bot"])
        XCTAssertEqual(payload.bots[1].ownerBot, "程序员bot")
        XCTAssertTrue(payload.bots[1].hasAuth)
        XCTAssertFalse(payload.bots[0].hasAuth)
        XCTAssertEqual(BotWebhookLogic.authBadge(hasAuth: true), "已配置密钥")
        XCTAssertEqual(BotWebhookLogic.authBadge(hasAuth: false), "未配置密钥")
        XCTAssertTrue(BotWebhookLogic.isValidOwnerBot("  程序员bot "))
        XCTAssertFalse(BotWebhookLogic.isValidOwnerBot("   "))
        XCTAssertTrue(BotWebhookLogic.isValidWebhookURL("https://coder.example.test/hook"))
        XCTAssertFalse(BotWebhookLogic.isValidWebhookURL("ftp://bad.example.test/hook"))
        XCTAssertTrue(BotWebhookLogic.isValidWebhookURL("", allowEmpty: true))
    }

    func testDecodeBotWebhookMutationResponses() throws {
        let upsert = """
        {"ok": true, "owner_bot": "程序员bot", "url": "https://coder.example.test/hook", "has_auth": true}
        """.data(using: .utf8)!
        let saved = try JSONCoding.decoder.decode(BotWebhookMutationResponse.self, from: upsert)
        XCTAssertEqual(saved.ownerBot, "程序员bot")
        XCTAssertEqual(saved.hasAuth, true)

        let removed = """
        {"ok": true, "removed": "程序员bot"}
        """.data(using: .utf8)!
        let deleted = try JSONCoding.decoder.decode(BotWebhookMutationResponse.self, from: removed)
        XCTAssertEqual(deleted.removed, "程序员bot")
    }
}
