import Foundation

public enum WorkTaskViewMode: String, CaseIterable, Identifiable, Sendable {
    case list
    case kanban

    public var id: String { rawValue }

    public var title: String {
        switch self {
        case .list: return "List"
        case .kanban: return "Kanban"
        }
    }
}

public struct WorkTaskFilter: Equatable, Sendable {
    public var projectId: String
    public var status: String
    public var priority: String
    public var sourceKind: String
    public var query: String
    public var includeSubtasks: Bool
    public var includeCancelled: Bool

    public init(
        projectId: String = "",
        status: String = "",
        priority: String = "",
        sourceKind: String = "",
        query: String = "",
        includeSubtasks: Bool = true,
        includeCancelled: Bool = false
    ) {
        self.projectId = projectId
        self.status = status
        self.priority = priority
        self.sourceKind = sourceKind
        self.query = query
        self.includeSubtasks = includeSubtasks
        self.includeCancelled = includeCancelled
    }
}

public struct KanbanColumn: Equatable, Identifiable, Sendable {
    public var id: String { status.rawValue }
    public var status: WorkTaskStatus
    public var tasks: [WorkTask]

    public init(status: WorkTaskStatus, tasks: [WorkTask]) {
        self.status = status
        self.tasks = tasks
    }
}

public enum WorkTaskLogic {
    public static let kanbanStatuses: [WorkTaskStatus] = [
        .todo, .inProgress, .blocked, .review, .onHold, .done, .cancelled,
    ]

    public static func filter(_ tasks: [WorkTask], with filter: WorkTaskFilter) -> [WorkTask] {
        let needle = filter.query.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return tasks.filter { task in
            if !filter.includeSubtasks && task.isSubtask { return false }
            if !filter.includeCancelled && task.status == WorkTaskStatus.cancelled.rawValue {
                if filter.status != WorkTaskStatus.cancelled.rawValue {
                    return false
                }
            }
            if filter.projectId == "__unassigned__" {
                if task.projectId != nil && !(task.projectId ?? "").isEmpty { return false }
            } else if !filter.projectId.isEmpty, task.projectId != filter.projectId {
                return false
            }
            if !filter.status.isEmpty, task.status != filter.status { return false }
            if !filter.priority.isEmpty, task.priority != filter.priority { return false }
            if !filter.sourceKind.isEmpty, (task.sourceKind ?? "") != filter.sourceKind { return false }
            if needle.isEmpty { return true }
            if task.taskId.lowercased().contains(needle) { return true }
            if task.title.lowercased().contains(needle) { return true }
            if (task.description ?? "").lowercased().contains(needle) { return true }
            if (task.assignee ?? "").lowercased().contains(needle) { return true }
            if (task.labels ?? []).contains(where: { $0.lowercased().contains(needle) }) { return true }
            return false
        }
        .sorted { lhs, rhs in
            let left = lhs.sortOrder ?? 0
            let right = rhs.sortOrder ?? 0
            if left != right { return left < right }
            return lhs.taskId.localizedStandardCompare(rhs.taskId) == .orderedAscending
        }
    }

    public static func kanbanColumns(
        _ tasks: [WorkTask],
        includeCancelled: Bool
    ) -> [KanbanColumn] {
        let statuses = includeCancelled ? kanbanStatuses : kanbanStatuses.filter { $0 != .cancelled }
        return statuses.map { status in
            KanbanColumn(
                status: status,
                tasks: tasks.filter { $0.status == status.rawValue }
            )
        }
    }

    public static func sourceKinds(in tasks: [WorkTask]) -> [String] {
        Array(Set(tasks.compactMap { value in
            let trimmed = (value.sourceKind ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            return trimmed.isEmpty ? nil : trimmed
        })).sorted()
    }

    public static func relatedTaskIDs(for task: WorkTask) -> [String] {
        var ids: [String] = []
        for relation in task.relations ?? [] {
            if relation.taskId == task.taskId {
                ids.append(relation.relatedTaskId)
            } else if relation.relatedTaskId == task.taskId {
                ids.append(relation.taskId)
            }
        }
        var seen = Set<String>()
        return ids.filter { seen.insert($0).inserted }
    }

    public static func defaultDispatchPrompt(for task: WorkTask) -> String {
        let title = task.title.trimmingCharacters(in: .whitespacesAndNewlines)
        let description = (task.description ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if description.isEmpty { return title }
        if title.isEmpty { return description }
        return "\(title)\n\n\(description)"
    }

    public static func openCount(_ tasks: [WorkTask]) -> Int {
        tasks.filter { WorkTaskStatus(rawValue: $0.status)?.isOpen == true }.count
    }
}

public enum ReportLogic {
    public static func percent(_ value: Double) -> String {
        String(format: "%.0f%%", value * 100)
    }

    public static func duration(_ seconds: Double) -> String {
        let total = max(0, Int(seconds.rounded()))
        if total < 60 { return "\(total)s" }
        if total < 3600 { return "\(total / 60)m \(total % 60)s" }
        let hours = total / 3600
        let minutes = (total % 3600) / 60
        return "\(hours)h \(minutes)m"
    }

    public static func completionRate(done: Int, total: Int) -> Double {
        guard total > 0 else { return 0 }
        return Double(done) / Double(total)
    }

    public static func isEmptyOverview(_ overview: ReportsOverview) -> Bool {
        overview.activeProjects == 0
            && overview.openTasks == 0
            && overview.completedThisWeek == 0
            && overview.projectHealth.isEmpty
            && overview.agentTasksRunning == 0
            && overview.staleOver7D == 0
            && overview.tasksByStatus.values.allSatisfy { $0 == 0 }
    }

    public static func nonzeroCounts(_ counts: [String: Int], order: [String]) -> [(key: String, value: Int)] {
        var rows: [(key: String, value: Int)] = []
        var seen = Set<String>()
        for key in order {
            rows.append((key, counts[key] ?? 0))
            seen.insert(key)
        }
        for key in counts.keys.sorted() where !seen.contains(key) {
            rows.append((key, counts[key] ?? 0))
        }
        return rows
    }
}
