import Foundation

public enum TaskStatus: String, Codable, CaseIterable, Sendable {
    case registered
    case running
    case waitingInput = "waiting_input"
    case done
    case failed
    case stopped
    case lost

    public var isActive: Bool {
        switch self {
        case .registered, .running, .waitingInput:
            return true
        default:
            return false
        }
    }

    public var label: String {
        switch self {
        case .registered: return "Registered"
        case .running: return "Running"
        case .waitingInput: return "Waiting"
        case .done: return "Done"
        case .failed: return "Failed"
        case .stopped: return "Stopped"
        case .lost: return "Lost"
        }
    }
}

public enum TaskFilter: String, CaseIterable, Identifiable, Sendable {
    case all
    case running
    case waiting
    case done
    case failed

    public var id: String { rawValue }

    public var title: String {
        switch self {
        case .all: return "All"
        case .running: return "Running"
        case .waiting: return "Waiting"
        case .done: return "Done"
        case .failed: return "Failed"
        }
    }

    public func matches(_ status: String) -> Bool {
        switch self {
        case .all:
            return true
        case .running:
            return status == TaskStatus.running.rawValue || status == TaskStatus.registered.rawValue
        case .waiting:
            return status == TaskStatus.waitingInput.rawValue
        case .done:
            return status == TaskStatus.done.rawValue
        case .failed:
            return status == TaskStatus.failed.rawValue || status == TaskStatus.lost.rawValue
        }
    }
}

public struct HealthResponse: Codable, Equatable, Sendable {
    public var ok: Bool
    public var service: String?
    public var version: String?
    public var host: String?
    public var port: Int?
    public var runnersAlive: Int?
    public var dbPath: String?
    public var counts: [String: Int]?
    public var dashboard: String?

    public init(
        ok: Bool,
        service: String? = nil,
        version: String? = nil,
        host: String? = nil,
        port: Int? = nil,
        runnersAlive: Int? = nil,
        dbPath: String? = nil,
        counts: [String: Int]? = nil,
        dashboard: String? = nil
    ) {
        self.ok = ok
        self.service = service
        self.version = version
        self.host = host
        self.port = port
        self.runnersAlive = runnersAlive
        self.dbPath = dbPath
        self.counts = counts
        self.dashboard = dashboard
    }
}

public struct PublicConfig: Codable, Equatable, Sendable {
    public var ok: Bool?
    public var host: String?
    public var port: Int?
    public var dispatchHome: String?
    public var worktreesDir: String?
    public var repoRoots: [String]?
    public var repoScanDepth: Int?
    public var tmuxSocket: String?
    public var tmuxSession: String?
    public var installHome: String?
    public var codexModel: String?
    public var claudeModel: String?
    public var grokModel: String?
    public var callbackConfigured: Bool?
    public var taskAutoStartOnDispatch: Bool?
    public var taskAutoReviewOnAgentDone: Bool?
}

public struct PendingRequest: Codable, Equatable, Hashable, Sendable {
    public var method: String?
    public var summary: String?
    public var createdAt: String?
    public var replyHint: String?
    public var requestId: String?
    public var cli: String?

    private enum CodingKeys: String, CodingKey {
        case method, summary, createdAt, replyHint, requestId, cli
    }

    public init(
        method: String? = nil,
        summary: String? = nil,
        createdAt: String? = nil,
        replyHint: String? = nil,
        requestId: String? = nil,
        cli: String? = nil
    ) {
        self.method = method
        self.summary = summary
        self.createdAt = createdAt
        self.replyHint = replyHint
        self.requestId = requestId
        self.cli = cli
    }

    /// JSON-RPC request IDs may be a string or a number (Codex sends integers such as `0`).
    /// Numeric IDs are normalized to their string form so the rest of the app sees one type.
    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        method = try? container.decodeIfPresent(String.self, forKey: .method)
        summary = try? container.decodeIfPresent(String.self, forKey: .summary)
        createdAt = try? container.decodeIfPresent(String.self, forKey: .createdAt)
        replyHint = try? container.decodeIfPresent(String.self, forKey: .replyHint)
        cli = try? container.decodeIfPresent(String.self, forKey: .cli)
        requestId = Self.decodeRequestID(from: container)
    }

    private static func decodeRequestID(from container: KeyedDecodingContainer<CodingKeys>) -> String? {
        guard container.contains(.requestId) else { return nil }
        if (try? container.decodeNil(forKey: .requestId)) == true { return nil }
        if let value = try? container.decode(String.self, forKey: .requestId) { return value }
        if let value = try? container.decode(Int.self, forKey: .requestId) { return String(value) }
        if let value = try? container.decode(Double.self, forKey: .requestId) {
            if value.rounded() == value, abs(value) < 9.0e18 {
                return String(Int64(value))
            }
            return String(value)
        }
        return nil
    }
}

public struct TaskItem: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: String { taskId }
    public var ok: Bool?
    public var taskId: String
    public var ownerBot: String?
    public var purpose: String?
    public var scenario: String?
    public var cli: String?
    public var model: String?
    public var permission: String?
    public var approvalPolicy: String?
    public var sessionId: String?
    public var status: String
    public var turnNo: Int?
    public var exitCode: Int?
    public var tmuxWindow: String?
    public var tmuxWindowState: String?
    public var tmuxAlive: Bool?
    public var repoPath: String?
    public var worktreePath: String?
    public var branch: String?
    public var logPath: String?
    public var attachCmd: String?
    public var takeoverCmd: String?
    public var updatedAt: String?
    public var createdAt: String?
    public var pendingRequest: PendingRequest?
    public var logTail: [String]?
    public var workTaskId: String?

    public init(
        ok: Bool? = nil,
        taskId: String,
        ownerBot: String? = nil,
        purpose: String? = nil,
        scenario: String? = nil,
        cli: String? = nil,
        model: String? = nil,
        permission: String? = nil,
        approvalPolicy: String? = nil,
        sessionId: String? = nil,
        status: String,
        turnNo: Int? = nil,
        exitCode: Int? = nil,
        tmuxWindow: String? = nil,
        tmuxWindowState: String? = nil,
        tmuxAlive: Bool? = nil,
        repoPath: String? = nil,
        worktreePath: String? = nil,
        branch: String? = nil,
        logPath: String? = nil,
        attachCmd: String? = nil,
        takeoverCmd: String? = nil,
        updatedAt: String? = nil,
        createdAt: String? = nil,
        pendingRequest: PendingRequest? = nil,
        logTail: [String]? = nil,
        workTaskId: String? = nil
    ) {
        self.ok = ok
        self.taskId = taskId
        self.ownerBot = ownerBot
        self.purpose = purpose
        self.scenario = scenario
        self.cli = cli
        self.model = model
        self.permission = permission
        self.approvalPolicy = approvalPolicy
        self.sessionId = sessionId
        self.status = status
        self.turnNo = turnNo
        self.exitCode = exitCode
        self.tmuxWindow = tmuxWindow
        self.tmuxWindowState = tmuxWindowState
        self.tmuxAlive = tmuxAlive
        self.repoPath = repoPath
        self.worktreePath = worktreePath
        self.branch = branch
        self.logPath = logPath
        self.attachCmd = attachCmd
        self.takeoverCmd = takeoverCmd
        self.updatedAt = updatedAt
        self.createdAt = createdAt
        self.pendingRequest = pendingRequest
        self.logTail = logTail
        self.workTaskId = workTaskId
    }

    public var repoName: String {
        let path = worktreePath?.isEmpty == false ? worktreePath : repoPath
        guard let path, !path.isEmpty else { return "—" }
        return URL(fileURLWithPath: path).lastPathComponent
    }

    public var attachCommand: String {
        if let attachCmd, !attachCmd.isEmpty {
            return attachCmd
        }
        return "tmux -L agents attach -t agents:\(taskId)"
    }
}

public struct TaskListResponse: Codable, Equatable, Sendable {
    public var ok: Bool
    public var tasks: [TaskItem]
}

public struct TaskLogsResponse: Codable, Equatable, Sendable {
    public var ok: Bool
    public var taskId: String?
    public var logTail: [String]?
}

public struct TaskEvent: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: Int
    public var taskId: String?
    public var turnNo: Int?
    public var event: String
    public var detail: String?
    public var createdAt: String?
}

public struct TaskEventsResponse: Codable, Equatable, Sendable {
    public var ok: Bool
    public var events: [TaskEvent]
}

public struct LinkedTask: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: String { taskId }
    public var taskId: String
    public var status: String?
    public var cli: String?
    public var model: String?
    public var purpose: String?
    public var ownerBot: String?
    public var branch: String?
    public var repoPath: String?
    public var worktreePath: String?
    public var updatedAt: String?
}

public struct WorktreeItem: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: String { path }
    public var path: String
    public var branch: String?
    public var headSha: String?
    public var isMain: Bool
    public var isDirty: Bool
    public var dirtyCount: Int
    public var staged: Int?
    public var unstaged: Int?
    public var untracked: Int?
    public var exists: Bool
    public var prunable: Bool?
    public var locked: Bool?
    public var detached: Bool?
    public var tasks: [LinkedTask]?
    public var activeTaskCount: Int?

    public init(
        path: String,
        branch: String? = nil,
        headSha: String? = nil,
        isMain: Bool,
        isDirty: Bool,
        dirtyCount: Int,
        staged: Int? = nil,
        unstaged: Int? = nil,
        untracked: Int? = nil,
        exists: Bool,
        prunable: Bool? = nil,
        locked: Bool? = nil,
        detached: Bool? = nil,
        tasks: [LinkedTask]? = nil,
        activeTaskCount: Int? = nil
    ) {
        self.path = path
        self.branch = branch
        self.headSha = headSha
        self.isMain = isMain
        self.isDirty = isDirty
        self.dirtyCount = dirtyCount
        self.staged = staged
        self.unstaged = unstaged
        self.untracked = untracked
        self.exists = exists
        self.prunable = prunable
        self.locked = locked
        self.detached = detached
        self.tasks = tasks
        self.activeTaskCount = activeTaskCount
    }

    public var name: String {
        URL(fileURLWithPath: path).lastPathComponent
    }
}

public struct RepoItem: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: String { path }
    public var name: String
    public var group: String
    public var path: String
    public var scanRoot: String?
    public var branch: String?
    public var headSha: String?
    public var remoteUrl: String?
    public var dirtyCount: Int
    public var staged: Int?
    public var unstaged: Int?
    public var untracked: Int?
    public var ahead: Int?
    public var behind: Int?
    public var lastCommitAt: String?
    public var lastCommitSubject: String?
    public var worktreeCount: Int?
    public var activeTaskCount: Int?
    public var worktrees: [WorktreeItem]
    public var tasks: [LinkedTask]?

    public init(
        name: String,
        group: String,
        path: String,
        scanRoot: String? = nil,
        branch: String? = nil,
        headSha: String? = nil,
        remoteUrl: String? = nil,
        dirtyCount: Int,
        staged: Int? = nil,
        unstaged: Int? = nil,
        untracked: Int? = nil,
        ahead: Int? = nil,
        behind: Int? = nil,
        lastCommitAt: String? = nil,
        lastCommitSubject: String? = nil,
        worktreeCount: Int? = nil,
        activeTaskCount: Int? = nil,
        worktrees: [WorktreeItem],
        tasks: [LinkedTask]? = nil
    ) {
        self.name = name
        self.group = group
        self.path = path
        self.scanRoot = scanRoot
        self.branch = branch
        self.headSha = headSha
        self.remoteUrl = remoteUrl
        self.dirtyCount = dirtyCount
        self.staged = staged
        self.unstaged = unstaged
        self.untracked = untracked
        self.ahead = ahead
        self.behind = behind
        self.lastCommitAt = lastCommitAt
        self.lastCommitSubject = lastCommitSubject
        self.worktreeCount = worktreeCount
        self.activeTaskCount = activeTaskCount
        self.worktrees = worktrees
        self.tasks = tasks
    }

    public var isDirty: Bool { dirtyCount > 0 }
}

public struct RepoInventory: Codable, Equatable, Sendable {
    public var ok: Bool
    public var repoRoots: [String]?
    public var repoScanDepth: Int?
    public var scannedAt: String?
    public var cached: Bool?
    public var query: String?
    public var repoCount: Int?
    public var repos: [RepoItem]
}

public struct APIErrorPayload: Codable, Equatable, Sendable {
    public var ok: Bool?
    public var error: String?
    public var message: String?
}

public struct MutationResponse: Codable, Equatable, Sendable {
    public var ok: Bool
    public var taskId: String?
    public var status: String?
    public var message: String?
    public var removed: Bool?
    public var prunedCount: Int?
}

public struct FallbackWebhook: Codable, Equatable, Sendable {
    public var configured: Bool
    public var url: String
    public var hasAuth: Bool

    public init(configured: Bool, url: String, hasAuth: Bool) {
        self.configured = configured
        self.url = url
        self.hasAuth = hasAuth
    }
}

public struct BotWebhookEntry: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: String { ownerBot }
    public var ownerBot: String
    public var url: String
    public var hasAuth: Bool

    public init(ownerBot: String, url: String, hasAuth: Bool) {
        self.ownerBot = ownerBot
        self.url = url
        self.hasAuth = hasAuth
    }
}

public struct BotWebhooksResponse: Codable, Equatable, Sendable {
    public var ok: Bool?
    public var fallback: FallbackWebhook
    public var bots: [BotWebhookEntry]

    public init(ok: Bool? = true, fallback: FallbackWebhook, bots: [BotWebhookEntry]) {
        self.ok = ok
        self.fallback = fallback
        self.bots = bots
    }
}

public struct BotWebhookMutationResponse: Codable, Equatable, Sendable {
    public var ok: Bool?
    public var ownerBot: String?
    public var url: String?
    public var hasAuth: Bool?
    public var configured: Bool?
    public var removed: String?
}

public enum BotWebhookLogic {
    public static func trimmed(_ value: String) -> String {
        value.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    public static func isValidOwnerBot(_ value: String) -> Bool {
        !trimmed(value).isEmpty
    }

    public static func isValidWebhookURL(_ value: String, allowEmpty: Bool = false) -> Bool {
        let url = trimmed(value)
        if url.isEmpty { return allowEmpty }
        return url.hasPrefix("http://") || url.hasPrefix("https://")
    }

    public static func authBadge(hasAuth: Bool) -> String {
        hasAuth ? "已配置密钥" : "未配置密钥"
    }
}

public struct RepoGroup: Equatable, Identifiable, Sendable {
    public var id: String { name }
    public var name: String
    public var repos: [RepoItem]
}

public enum JSONCoding {
    public static let decoder: JSONDecoder = {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return decoder
    }()

    public static let encoder: JSONEncoder = {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        return encoder
    }()
}
