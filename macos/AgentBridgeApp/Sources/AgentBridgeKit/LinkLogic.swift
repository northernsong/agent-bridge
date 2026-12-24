import Foundation

public struct ResolvedBrowserLink: Equatable, Sendable {
    public var url: URL
    public var original: String
    public var title: String
    public var domain: String
    public var kind: String
    public var kindLabel: String
    public var symbolName: String

    public init(
        url: URL,
        original: String,
        title: String,
        domain: String,
        kind: String,
        kindLabel: String,
        symbolName: String
    ) {
        self.url = url
        self.original = original
        self.title = title
        self.domain = domain
        self.kind = kind
        self.kindLabel = kindLabel
        self.symbolName = symbolName
    }
}

public struct LinkKindGroup: Equatable, Identifiable, Sendable {
    public var id: String { kind }
    public var kind: String
    public var label: String
    public var symbolName: String
    public var links: [TaskLink]

    public init(kind: String, label: String, symbolName: String, links: [TaskLink]) {
        self.kind = kind
        self.label = label
        self.symbolName = symbolName
        self.links = links
    }
}

public enum LinkLogic {
    public static let kindOrder = [
        "doc", "delivery", "result", "source", "mr", "jira", "related_project", "wiki", "other",
    ]

    public static func resolveBrowserURL(_ raw: String) -> URL? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }

        if let url = URL(string: trimmed), let scheme = url.scheme?.lowercased() {
            if scheme == "http" || scheme == "https" {
                return url
            }
            return nil
        }

        if trimmed.contains("://") {
            return nil
        }

        let candidate = "https://\(trimmed)"
        guard let url = URL(string: candidate), url.host?.isEmpty == false else {
            return nil
        }
        return url
    }

    public static func displayTitle(for link: TaskLink) -> String {
        let title = (link.title ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if !title.isEmpty { return title }
        if let resolved = resolveBrowserURL(link.url) {
            if let host = resolved.host, !host.isEmpty {
                let path = resolved.path.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
                if path.isEmpty { return host }
                return "\(host)/\(path)"
            }
        }
        return link.url
    }

    public static func domain(for raw: String) -> String {
        guard let url = resolveBrowserURL(raw) else {
            return raw.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        if let host = url.host, !host.isEmpty {
            if host.hasPrefix("www.") {
                return String(host.dropFirst(4))
            }
            return host
        }
        return url.absoluteString
    }

    public static func kindLabel(_ kind: String) -> String {
        switch kind.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "doc", "delivery", "result", "source":
            return "PRD / Doc"
        case "mr":
            return "MR / PR"
        case "wiki", "related_project":
            return "Wiki"
        case "jira":
            return "Jira"
        default:
            return "Link"
        }
    }

    public static func symbolName(_ kind: String) -> String {
        switch kind.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "doc", "delivery", "result", "source":
            return "doc.text"
        case "mr":
            return "arrow.triangle.branch"
        case "wiki", "related_project":
            return "book"
        default:
            return "link"
        }
    }

    public static func resolve(_ link: TaskLink) -> ResolvedBrowserLink? {
        guard let url = resolveBrowserURL(link.url) else { return nil }
        return ResolvedBrowserLink(
            url: url,
            original: link.url,
            title: displayTitle(for: link),
            domain: domain(for: link.url),
            kind: link.kind,
            kindLabel: kindLabel(link.kind),
            symbolName: symbolName(link.kind)
        )
    }

    public static func grouped(_ links: [TaskLink]) -> [LinkKindGroup] {
        var buckets: [String: [TaskLink]] = [:]
        var extras: [String] = []
        for link in links {
            let key = link.kind.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            let normalized = key.isEmpty ? "other" : key
            if buckets[normalized] == nil, !kindOrder.contains(normalized) {
                extras.append(normalized)
            }
            buckets[normalized, default: []].append(link)
        }
        let order = kindOrder + extras
        return order.compactMap { kind in
            guard let items = buckets[kind], !items.isEmpty else { return nil }
            return LinkKindGroup(
                kind: kind,
                label: kindLabel(kind),
                symbolName: symbolName(kind),
                links: items
            )
        }
    }
}
