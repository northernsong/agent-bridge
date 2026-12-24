import Foundation

public struct StatusTransition: Equatable, Sendable {
    public var taskId: String
    public var purpose: String
    public var from: String?
    public var to: String

    public init(taskId: String, purpose: String, from: String?, to: String) {
        self.taskId = taskId
        self.purpose = purpose
        self.from = from
        self.to = to
    }
}

public enum TaskLogic {
    public static func filter(_ tasks: [TaskItem], by filter: TaskFilter) -> [TaskItem] {
        tasks.filter { filter.matches($0.status) }
            .sorted { lhs, rhs in
                (lhs.updatedAt ?? lhs.createdAt ?? "") > (rhs.updatedAt ?? rhs.createdAt ?? "")
            }
    }

    public static func filterCount(_ tasks: [TaskItem], by filter: TaskFilter) -> Int {
        tasks.filter { filter.matches($0.status) }.count
    }

    public static func runningCount(_ tasks: [TaskItem]) -> Int {
        tasks.filter { $0.status == TaskStatus.running.rawValue || $0.status == TaskStatus.registered.rawValue }.count
    }

    public static func waitingCount(_ tasks: [TaskItem]) -> Int {
        tasks.filter { $0.status == TaskStatus.waitingInput.rawValue }.count
    }

    public static func activeTasks(_ tasks: [TaskItem]) -> [TaskItem] {
        tasks.filter { TaskStatus(rawValue: $0.status)?.isActive == true }
            .sorted { lhs, rhs in
                if lhs.status == TaskStatus.waitingInput.rawValue && rhs.status != TaskStatus.waitingInput.rawValue {
                    return true
                }
                if rhs.status == TaskStatus.waitingInput.rawValue && lhs.status != TaskStatus.waitingInput.rawValue {
                    return false
                }
                return (lhs.updatedAt ?? "") > (rhs.updatedAt ?? "")
            }
    }

    public static func groupedRepos(_ repos: [RepoItem], query: String) -> [RepoGroup] {
        let needle = query.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let filtered: [RepoItem]
        if needle.isEmpty {
            filtered = repos
        } else {
            filtered = repos.filter { repo in
                if repo.name.lowercased().contains(needle) { return true }
                if repo.group.lowercased().contains(needle) { return true }
                if (repo.branch ?? "").lowercased().contains(needle) { return true }
                if repo.path.lowercased().contains(needle) { return true }
                return repo.worktrees.contains { worktree in
                    worktree.name.lowercased().contains(needle)
                        || (worktree.branch ?? "").lowercased().contains(needle)
                        || worktree.path.lowercased().contains(needle)
                }
            }
        }
        let grouped = Dictionary(grouping: filtered, by: { $0.group.isEmpty ? "ungrouped" : $0.group })
        return grouped.keys.sorted { $0.localizedCaseInsensitiveCompare($1) == .orderedAscending }.map { key in
            RepoGroup(name: key, repos: grouped[key, default: []].sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending })
        }
    }

    public static func newlyNotifiableTransitions(
        previous: [String: String],
        current: [TaskItem]
    ) -> [StatusTransition] {
        var transitions: [StatusTransition] = []
        for task in current {
            let old = previous[task.taskId]
            if old == task.status {
                continue
            }
            let enteredWaiting = task.status == TaskStatus.waitingInput.rawValue && old != TaskStatus.waitingInput.rawValue
            let finished = (task.status == TaskStatus.done.rawValue || task.status == TaskStatus.failed.rawValue)
                && old != task.status
                && old != nil
            if enteredWaiting || finished {
                transitions.append(
                    StatusTransition(
                        taskId: task.taskId,
                        purpose: task.purpose ?? task.taskId,
                        from: old,
                        to: task.status
                    )
                )
            }
        }
        return transitions
    }

    public static func statusMap(_ tasks: [TaskItem]) -> [String: String] {
        Dictionary(uniqueKeysWithValues: tasks.map { ($0.taskId, $0.status) })
    }

    public static func isAttachable(_ task: TaskItem) -> Bool {
        isAttachable(status: task.status, tmuxAlive: task.tmuxAlive)
    }

    public static func isAttachable(status: String, tmuxAlive: Bool?) -> Bool {
        if tmuxAlive == true {
            return true
        }
        if let parsed = TaskStatus(rawValue: status) {
            return parsed.isActive
        }
        return ["starting", "running", "waiting_input", "registered"].contains(status)
    }

    public static func isFinished(status: String) -> Bool {
        if let parsed = TaskStatus(rawValue: status) {
            return !parsed.isActive
        }
        return ["done", "failed", "stopped", "cancelled", "lost"].contains(status)
    }

    public static func canResume(_ task: TaskItem) -> Bool {
        canResume(status: task.status, sessionId: task.sessionId, tmuxAlive: task.tmuxAlive)
    }

    public static func canResume(status: String, sessionId: String?, tmuxAlive: Bool?) -> Bool {
        guard isFinished(status: status) else { return false }
        guard isAttachable(status: status, tmuxAlive: tmuxAlive) == false else { return false }
        let session = sessionId?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        return !session.isEmpty
    }

    public static func completedAt(for task: TaskItem) -> String? {
        guard isFinished(status: task.status) else { return nil }
        if let updated = task.updatedAt, !updated.isEmpty {
            return updated
        }
        return task.createdAt
    }
}

public enum DateParsing {
    public static func parse(_ raw: String?) -> Date? {
        guard let raw, !raw.isEmpty else { return nil }
        let iso = ISO8601DateFormatter()
        iso.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let date = iso.date(from: raw) {
            return date
        }
        iso.formatOptions = [.withInternetDateTime]
        if let date = iso.date(from: raw) {
            return date
        }
        let local = DateFormatter()
        local.locale = Locale(identifier: "en_US_POSIX")
        local.dateFormat = "yyyy-MM-dd HH:mm:ss"
        return local.date(from: raw)
    }

    public static func relative(_ raw: String?, now: Date = Date()) -> String {
        guard let date = parse(raw) else { return raw ?? "—" }
        #if canImport(Darwin)
        let formatter = RelativeDateTimeFormatter()
        formatter.unitsStyle = .short
        return formatter.localizedString(for: date, relativeTo: now)
        #else
        let seconds = Int(now.timeIntervalSince(date))
        let absSeconds = abs(seconds)
        let suffix = seconds >= 0 ? "ago" : "from now"
        if absSeconds < 60 { return "\(absSeconds)s \(suffix)" }
        if absSeconds < 3600 { return "\(absSeconds / 60)m \(suffix)" }
        if absSeconds < 86400 { return "\(absSeconds / 3600)h \(suffix)" }
        return "\(absSeconds / 86400)d \(suffix)"
        #endif
    }

    public static func elapsed(from raw: String?, now: Date = Date()) -> String {
        guard let date = parse(raw) else { return "—" }
        let seconds = max(0, Int(now.timeIntervalSince(date)))
        if seconds < 60 { return "\(seconds)s" }
        if seconds < 3600 { return "\(seconds / 60)m" }
        if seconds < 86400 { return "\(seconds / 3600)h \((seconds % 3600) / 60)m" }
        return "\(seconds / 86400)d"
    }

    public static func clockTime(
        _ raw: String?,
        now: Date = Date(),
        calendar: Calendar = .current
    ) -> String {
        guard let date = parse(raw) else { return raw?.isEmpty == false ? raw! : "—" }
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.calendar = calendar
        formatter.timeZone = calendar.timeZone
        if calendar.isDate(date, inSameDayAs: now) {
            formatter.dateFormat = "HH:mm"
        } else if calendar.component(.year, from: date) == calendar.component(.year, from: now) {
            formatter.dateFormat = "MMM d HH:mm"
        } else {
            formatter.dateFormat = "yyyy-MM-dd HH:mm"
        }
        return formatter.string(from: date)
    }

    public static func taskListTimestamp(
        createdAt: String?,
        completedAt: String?,
        isFinished: Bool,
        now: Date = Date(),
        calendar: Calendar = .current
    ) -> String {
        let created = clockTime(createdAt, now: now, calendar: calendar)
        if isFinished {
            let completed = clockTime(completedAt ?? createdAt, now: now, calendar: calendar)
            if created == "—" && completed == "—" {
                return "—"
            }
            return "Created \(created) · Done \(completed)"
        }
        if created == "—" {
            return "—"
        }
        return "Created \(created)"
    }

    public static func taskListTimestamp(
        for task: TaskItem,
        now: Date = Date(),
        calendar: Calendar = .current
    ) -> String {
        taskListTimestamp(
            createdAt: task.createdAt,
            completedAt: TaskLogic.completedAt(for: task),
            isFinished: TaskLogic.isFinished(status: task.status),
            now: now,
            calendar: calendar
        )
    }
}
