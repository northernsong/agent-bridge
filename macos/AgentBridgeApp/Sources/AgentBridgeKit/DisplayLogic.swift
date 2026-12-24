import Foundation

public struct LogMergeResult: Equatable, Sendable {
    public var lines: [String]
    public var appended: Bool
    public var changed: Bool

    public init(lines: [String], appended: Bool, changed: Bool) {
        self.lines = lines
        self.appended = appended
        self.changed = changed
    }
}

public enum PathDisplay {
    public static func cleaned(_ path: String?) -> String? {
        guard let path else { return nil }
        let trimmed = path.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? nil : trimmed
    }

    public static func sameLocation(repo: String?, worktree: String?) -> Bool {
        guard let repo = cleaned(repo), let worktree = cleaned(worktree) else { return false }
        return standardized(repo) == standardized(worktree)
    }

    public static func display(_ path: String?) -> String {
        cleaned(path) ?? "—"
    }

    public static func abbreviatedHome(_ path: String?) -> String {
        guard let path = cleaned(path) else { return "—" }
        let home = NSHomeDirectory()
        if path == home { return "~" }
        if path.hasPrefix(home + "/") {
            return "~" + path.dropFirst(home.count)
        }
        return path
    }

    private static func standardized(_ path: String) -> String {
        URL(fileURLWithPath: path).standardizedFileURL.path
    }
}

public enum LogLogic {
    public static func merge(existing: [String], incoming: [String]) -> LogMergeResult {
        if existing == incoming {
            return LogMergeResult(lines: existing, appended: false, changed: false)
        }
        if existing.isEmpty {
            return LogMergeResult(lines: incoming, appended: !incoming.isEmpty, changed: true)
        }
        if incoming.count >= existing.count, Array(incoming.prefix(existing.count)) == existing {
            return LogMergeResult(lines: incoming, appended: incoming.count > existing.count, changed: true)
        }
        if incoming.count > existing.count, Array(incoming.suffix(existing.count)) == existing {
            return LogMergeResult(lines: incoming, appended: true, changed: true)
        }
        return LogMergeResult(lines: incoming, appended: incoming.last != existing.last, changed: true)
    }
}

public enum EventLogic {
    public static func merge(existing: [TaskEvent], incoming: [TaskEvent]) -> (events: [TaskEvent], changed: Bool) {
        if existing == incoming {
            return (existing, false)
        }
        return (incoming, true)
    }
}
