import Foundation

public enum ProjectStatus: String, Codable, CaseIterable, Identifiable, Sendable {
    case planned
    case active
    case paused
    case done
    case archived

    public var id: String { rawValue }

    public var label: String {
        switch self {
        case .planned: return "Planned"
        case .active: return "Active"
        case .paused: return "Paused"
        case .done: return "Done"
        case .archived: return "Archived"
        }
    }
}

public enum WorkTaskStatus: String, Codable, CaseIterable, Identifiable, Sendable {
    case todo
    case inProgress = "in_progress"
    case blocked
    case review
    case done
    case onHold = "on_hold"
    case cancelled

    public var id: String { rawValue }

    public var label: String {
        switch self {
        case .todo: return "Todo"
        case .inProgress: return "In Progress"
        case .blocked: return "Blocked"
        case .review: return "Review"
        case .done: return "Done"
        case .onHold: return "On Hold"
        case .cancelled: return "Cancelled"
        }
    }

    public var isOpen: Bool {
        switch self {
        case .todo, .inProgress, .blocked, .review, .onHold:
            return true
        case .done, .cancelled:
            return false
        }
    }
}

public enum WorkTaskPriority: String, Codable, CaseIterable, Identifiable, Sendable {
    case urgent
    case high
    case normal
    case low

    public var id: String { rawValue }

    public var label: String {
        switch self {
        case .urgent: return "Urgent"
        case .high: return "High"
        case .normal: return "Normal"
        case .low: return "Low"
        }
    }
}

public enum LinkKind: String, Codable, CaseIterable, Identifiable, Sendable {
    case doc
    case delivery
    case result
    case source
    case mr
    case jira
    case relatedProject = "related_project"
    case other

    public var id: String { rawValue }
}

public enum ReportPeriod: String, Codable, CaseIterable, Identifiable, Sendable {
    case day
    case week

    public var id: String { rawValue }

    public var label: String {
        switch self {
        case .day: return "Day"
        case .week: return "Week"
        }
    }
}

public struct TaskLink: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: Int { linkId }
    public var linkId: Int
    public var ownerKind: String?
    public var ownerId: String?
    public var kind: String
    public var title: String?
    public var url: String

    public init(
        linkId: Int,
        ownerKind: String? = nil,
        ownerId: String? = nil,
        kind: String,
        title: String? = nil,
        url: String
    ) {
        self.linkId = linkId
        self.ownerKind = ownerKind
        self.ownerId = ownerId
        self.kind = kind
        self.title = title
        self.url = url
    }
}

public struct TaskRelation: Codable, Equatable, Hashable, Sendable {
    public var taskId: String
    public var relatedTaskId: String
    public var kind: String

    public init(taskId: String, relatedTaskId: String, kind: String) {
        self.taskId = taskId
        self.relatedTaskId = relatedTaskId
        self.kind = kind
    }
}

public struct WorkTaskActivity: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: Int
    public var taskId: String?
    public var actor: String?
    public var event: String
    public var detail: String?
    public var createdAt: String?

    public init(
        id: Int,
        taskId: String? = nil,
        actor: String? = nil,
        event: String,
        detail: String? = nil,
        createdAt: String? = nil
    ) {
        self.id = id
        self.taskId = taskId
        self.actor = actor
        self.event = event
        self.detail = detail
        self.createdAt = createdAt
    }
}

public struct ProjectTaskSummary: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: String { taskId }
    public var taskId: String
    public var title: String
    public var status: String
    public var priority: String?
    public var parentTaskId: String?
    public var assignee: String?
    public var dueAt: String?
    public var sortOrder: Int?

    public init(
        taskId: String,
        title: String,
        status: String,
        priority: String? = nil,
        parentTaskId: String? = nil,
        assignee: String? = nil,
        dueAt: String? = nil,
        sortOrder: Int? = nil
    ) {
        self.taskId = taskId
        self.title = title
        self.status = status
        self.priority = priority
        self.parentTaskId = parentTaskId
        self.assignee = assignee
        self.dueAt = dueAt
        self.sortOrder = sortOrder
    }
}

public struct ProjectItem: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: String { projectId }
    public var ok: Bool?
    public var projectId: String
    public var name: String
    public var status: String
    public var owner: String?
    public var description: String?
    public var startAt: String?
    public var dueAt: String?
    public var sortOrder: Int?
    public var createdAt: String?
    public var updatedAt: String?
    public var archivedAt: String?
    public var progress: Double?
    public var doneTasks: Int?
    public var nonCancelledTasks: Int?
    public var totalTasks: Int?
    public var taskCounts: [String: Int]?
    public var activeAgentTasks: Int?
    public var repos: [String]?
    public var links: [TaskLink]?
    public var tasks: [ProjectTaskSummary]?

    public init(
        ok: Bool? = nil,
        projectId: String,
        name: String,
        status: String,
        owner: String? = nil,
        description: String? = nil,
        startAt: String? = nil,
        dueAt: String? = nil,
        sortOrder: Int? = nil,
        createdAt: String? = nil,
        updatedAt: String? = nil,
        archivedAt: String? = nil,
        progress: Double? = nil,
        doneTasks: Int? = nil,
        nonCancelledTasks: Int? = nil,
        totalTasks: Int? = nil,
        taskCounts: [String: Int]? = nil,
        activeAgentTasks: Int? = nil,
        repos: [String]? = nil,
        links: [TaskLink]? = nil,
        tasks: [ProjectTaskSummary]? = nil
    ) {
        self.ok = ok
        self.projectId = projectId
        self.name = name
        self.status = status
        self.owner = owner
        self.description = description
        self.startAt = startAt
        self.dueAt = dueAt
        self.sortOrder = sortOrder
        self.createdAt = createdAt
        self.updatedAt = updatedAt
        self.archivedAt = archivedAt
        self.progress = progress
        self.doneTasks = doneTasks
        self.nonCancelledTasks = nonCancelledTasks
        self.totalTasks = totalTasks
        self.taskCounts = taskCounts
        self.activeAgentTasks = activeAgentTasks
        self.repos = repos
        self.links = links
        self.tasks = tasks
    }

    public var inProgressCount: Int {
        let counts = taskCounts ?? [:]
        return (counts["in_progress"] ?? 0) + (counts["blocked"] ?? 0) + (counts["review"] ?? 0)
    }

    public var doneCount: Int { doneTasks ?? taskCounts?["done"] ?? 0 }
    public var totalCount: Int { totalTasks ?? 0 }
}

public struct ProjectListResponse: Codable, Equatable, Sendable {
    public var ok: Bool
    public var projects: [ProjectItem]
}

public struct WorkTask: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: String { taskId }
    public var ok: Bool?
    public var taskId: String
    public var projectId: String?
    public var parentTaskId: String?
    public var title: String
    public var status: String
    public var legacyStatus: String?
    public var priority: String
    public var type: String?
    public var tracker: String?
    public var assignee: String?
    public var description: String?
    public var body: String?
    public var plan: String?
    public var scope: String?
    public var currentStep: String?
    public var nextStep: String?
    public var blockedReason: String?
    public var resultSummary: String?
    public var verification: String?
    public var reviewNote: String?
    public var repoNote: String?
    public var resultPath: String?
    public var source: String?
    public var sourceKind: String?
    public var createdBy: String?
    public var dueAt: String?
    public var lastProgressAt: String?
    public var sortOrder: Int?
    public var legacyNo: String?
    public var legacyMeta: String?
    public var createdAt: String?
    public var updatedAt: String?
    public var completedAt: String?
    public var labels: [String]?
    public var subtasks: [WorkTask]?
    public var links: [TaskLink]?
    public var relations: [TaskRelation]?
    public var agentTasks: [TaskItem]?
    public var activity: [WorkTaskActivity]?

    public init(
        ok: Bool? = nil,
        taskId: String,
        projectId: String? = nil,
        parentTaskId: String? = nil,
        title: String,
        status: String,
        legacyStatus: String? = nil,
        priority: String = "normal",
        type: String? = nil,
        tracker: String? = nil,
        assignee: String? = nil,
        description: String? = nil,
        body: String? = nil,
        plan: String? = nil,
        scope: String? = nil,
        currentStep: String? = nil,
        nextStep: String? = nil,
        blockedReason: String? = nil,
        resultSummary: String? = nil,
        verification: String? = nil,
        reviewNote: String? = nil,
        repoNote: String? = nil,
        resultPath: String? = nil,
        source: String? = nil,
        sourceKind: String? = nil,
        createdBy: String? = nil,
        dueAt: String? = nil,
        lastProgressAt: String? = nil,
        sortOrder: Int? = nil,
        legacyNo: String? = nil,
        legacyMeta: String? = nil,
        createdAt: String? = nil,
        updatedAt: String? = nil,
        completedAt: String? = nil,
        labels: [String]? = nil,
        subtasks: [WorkTask]? = nil,
        links: [TaskLink]? = nil,
        relations: [TaskRelation]? = nil,
        agentTasks: [TaskItem]? = nil,
        activity: [WorkTaskActivity]? = nil
    ) {
        self.ok = ok
        self.taskId = taskId
        self.projectId = projectId
        self.parentTaskId = parentTaskId
        self.title = title
        self.status = status
        self.legacyStatus = legacyStatus
        self.priority = priority
        self.type = type
        self.tracker = tracker
        self.assignee = assignee
        self.description = description
        self.body = body
        self.plan = plan
        self.scope = scope
        self.currentStep = currentStep
        self.nextStep = nextStep
        self.blockedReason = blockedReason
        self.resultSummary = resultSummary
        self.verification = verification
        self.reviewNote = reviewNote
        self.repoNote = repoNote
        self.resultPath = resultPath
        self.source = source
        self.sourceKind = sourceKind
        self.createdBy = createdBy
        self.dueAt = dueAt
        self.lastProgressAt = lastProgressAt
        self.sortOrder = sortOrder
        self.legacyNo = legacyNo
        self.legacyMeta = legacyMeta
        self.createdAt = createdAt
        self.updatedAt = updatedAt
        self.completedAt = completedAt
        self.labels = labels
        self.subtasks = subtasks
        self.links = links
        self.relations = relations
        self.agentTasks = agentTasks
        self.activity = activity
    }

    public var isSubtask: Bool {
        guard let parentTaskId else { return false }
        return !parentTaskId.isEmpty
    }
}

public struct WorkTaskListResponse: Codable, Equatable, Sendable {
    public var ok: Bool
    public var tasks: [WorkTask]
    public var groups: [String: [WorkTask]]?
    public var groupBy: String?
}

public struct WorkTaskActivityListResponse: Codable, Equatable, Sendable {
    public var ok: Bool
    public var activity: [WorkTaskActivity]
}

public struct WorkTaskNoteResponse: Codable, Equatable, Sendable {
    public var ok: Bool
    public var activity: WorkTaskActivity
}

public struct WorkTaskDispatchResponse: Codable, Equatable, Sendable {
    public var ok: Bool?
    public var dryRun: Bool?
    public var taskId: String
    public var status: String?
    public var cli: String?
    public var model: String?
    public var worktreePath: String?
    public var workTaskId: String?
    public var workTask: WorkTask?
}

public struct ProjectHealthItem: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: String { projectId }
    public var projectId: String
    public var name: String
    public var status: String
    public var progress: Double
    public var doneTasks: Int
    public var nonCancelledTasks: Int
    public var activeAgentTasks: Int
}

public struct ReportsOverview: Codable, Equatable, Sendable {
    public var ok: Bool
    public var generatedAt: String?
    public var activeProjects: Int
    public var openTasks: Int
    public var completedThisWeek: Int
    public var overdue: Int
    public var blocked: Int
    public var staleOver7D: Int
    public var projectHealth: [ProjectHealthItem]
    public var agentTasksRunning: Int
    public var projectsByStatus: [String: Int]
    public var tasksByStatus: [String: Int]
}

public struct TrendPoint: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: String { date ?? weekStart ?? "trend" }
    public var date: String?
    public var weekStart: String?
    public var completed: Int
}

public struct ReportTaskRef: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: String { taskId }
    public var taskId: String
    public var title: String
    public var dueAt: String?
    public var lastProgressAt: String?
    public var status: String?
    public var blockedReason: String?
}

public struct WorkloadByProject: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: String { projectId }
    public var projectId: String
    public var name: String?
    public var openTasks: Int
}

public struct TasksReport: Codable, Equatable, Sendable {
    public var ok: Bool
    public var generatedAt: String?
    public var total: Int
    public var open: Int
    public var statusDistribution: [String: Int]
    public var priorityDistribution: [String: Int]
    public var dailyCompletionTrend: [TrendPoint]
    public var weeklyCompletionTrend: [TrendPoint]
    public var overdue: [ReportTaskRef]
    public var blocked: [ReportTaskRef]
    public var staleOver7D: [ReportTaskRef]
    public var workloadByProject: [WorkloadByProject]
}

public struct AgentMetricRow: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: String { key }
    public var key: String
    public var volume: Int
    public var done: Int
    public var failed: Int
    public var successRate: Double
    public var avgDurationSeconds: Double
}

public struct WorkloadByRepo: Codable, Equatable, Hashable, Identifiable, Sendable {
    public var id: String { repoPath }
    public var repoPath: String
    public var agentTasks: Int
}

public struct AgentTasksReport: Codable, Equatable, Sendable {
    public var ok: Bool
    public var generatedAt: String?
    public var volume: Int
    public var successRate: Double
    public var avgDurationSeconds: Double
    public var statusDistribution: [String: Int]
    public var byTool: [AgentMetricRow]
    public var byModel: [AgentMetricRow]
    public var workloadByRepo: [WorkloadByRepo]
}

public struct ReportExport: Codable, Equatable, Sendable {
    public var ok: Bool
    public var format: String
    public var period: String
    public var markdown: String
}
