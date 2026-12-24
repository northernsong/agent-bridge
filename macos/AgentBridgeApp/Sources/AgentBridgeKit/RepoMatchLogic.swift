import Foundation

public struct RepoNavigationTarget: Equatable, Sendable {
    public var matchedPath: String?
    public var searchQuery: String
    public var matchedName: String?

    public init(matchedPath: String? = nil, searchQuery: String, matchedName: String? = nil) {
        self.matchedPath = matchedPath
        self.searchQuery = searchQuery
        self.matchedName = matchedName
    }

    public var didMatch: Bool { matchedPath != nil }
}

public enum RepoMatchLogic {
    public static func cleaned(_ raw: String) -> String {
        raw.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    public static func directoryName(_ raw: String) -> String {
        let value = cleaned(raw)
        guard !value.isEmpty else { return "" }
        if value.contains("/") {
            return URL(fileURLWithPath: value).lastPathComponent
        }
        return value
    }

    public static func searchQuery(for raw: String) -> String {
        let name = directoryName(raw)
        return name.isEmpty ? cleaned(raw) : name
    }

    public static func match(repoRef: String, in repos: [RepoItem]) -> RepoItem? {
        let ref = cleaned(repoRef)
        guard !ref.isEmpty else { return nil }

        if let exactPath = repos.first(where: { $0.path == ref }) {
            return exactPath
        }

        let refDirectory = directoryName(ref)
        if let directoryMatch = repos.first(where: { repo in
            URL(fileURLWithPath: repo.path).lastPathComponent == refDirectory
                || repo.name == ref
                || repo.name == refDirectory
        }) {
            return directoryMatch
        }

        let lowered = ref.lowercased()
        let loweredDirectory = refDirectory.lowercased()
        return repos.first { repo in
            repo.path.lowercased() == lowered
                || repo.name.lowercased() == lowered
                || repo.name.lowercased() == loweredDirectory
                || URL(fileURLWithPath: repo.path).lastPathComponent.lowercased() == loweredDirectory
        }
    }

    public static func navigationTarget(repoRef: String, in repos: [RepoItem]) -> RepoNavigationTarget {
        let query = searchQuery(for: repoRef)
        if let matched = match(repoRef: repoRef, in: repos) {
            return RepoNavigationTarget(
                matchedPath: matched.path,
                searchQuery: "",
                matchedName: matched.name
            )
        }
        return RepoNavigationTarget(matchedPath: nil, searchQuery: query, matchedName: nil)
    }
}
