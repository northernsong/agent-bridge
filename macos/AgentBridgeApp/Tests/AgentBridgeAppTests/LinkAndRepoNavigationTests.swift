import XCTest
@testable import AgentBridgeKit

final class LinkAndRepoNavigationTests: XCTestCase {
    func testResolveBrowserURLAddsHTTPSAndRejectsUnsupportedSchemes() {
        XCTAssertEqual(
            LinkLogic.resolveBrowserURL("https://example.com/prd")?.absoluteString,
            "https://example.com/prd"
        )
        XCTAssertEqual(
            LinkLogic.resolveBrowserURL("http://127.0.0.1:8766/health")?.host,
            "127.0.0.1"
        )
        XCTAssertEqual(
            LinkLogic.resolveBrowserURL("  notion.so/wiki/agent-bridge  ")?.absoluteString,
            "https://notion.so/wiki/agent-bridge"
        )
        XCTAssertEqual(
            LinkLogic.resolveBrowserURL("github.com/northernsong/agent-bridge/pull/9")?.host,
            "github.com"
        )
        XCTAssertNil(LinkLogic.resolveBrowserURL(""))
        XCTAssertNil(LinkLogic.resolveBrowserURL("   "))
        XCTAssertNil(LinkLogic.resolveBrowserURL("file:///tmp/secret"))
        XCTAssertNil(LinkLogic.resolveBrowserURL("javascript:alert(1)"))
        XCTAssertNil(LinkLogic.resolveBrowserURL("ftp://example.com/file"))
    }

    func testLinkDisplayTitleDomainKindAndGrouping() {
        let doc = TaskLink(linkId: 1, kind: "doc", title: "Product PRD", url: "https://www.notion.so/prd")
        let untitled = TaskLink(linkId: 2, kind: "mr", title: "  ", url: "https://github.com/northernsong/agent-bridge/pull/9")
        let wiki = TaskLink(linkId: 3, kind: "related_project", title: "Team wiki", url: "wiki.example.com/home")
        let other = TaskLink(linkId: 4, kind: "other", title: nil, url: "https://example.com/notes")

        XCTAssertEqual(LinkLogic.displayTitle(for: doc), "Product PRD")
        XCTAssertEqual(LinkLogic.displayTitle(for: untitled), "github.com/northernsong/agent-bridge/pull/9")
        XCTAssertEqual(LinkLogic.domain(for: doc.url), "notion.so")
        XCTAssertEqual(LinkLogic.domain(for: wiki.url), "wiki.example.com")
        XCTAssertEqual(LinkLogic.kindLabel("doc"), "PRD / Doc")
        XCTAssertEqual(LinkLogic.kindLabel("mr"), "MR / PR")
        XCTAssertEqual(LinkLogic.kindLabel("wiki"), "Wiki")
        XCTAssertEqual(LinkLogic.kindLabel("related_project"), "Wiki")
        XCTAssertEqual(LinkLogic.kindLabel("other"), "Link")
        XCTAssertEqual(LinkLogic.symbolName("doc"), "doc.text")
        XCTAssertEqual(LinkLogic.symbolName("mr"), "arrow.triangle.branch")
        XCTAssertEqual(LinkLogic.symbolName("wiki"), "book")
        XCTAssertEqual(LinkLogic.symbolName("other"), "link")

        let resolved = LinkLogic.resolve(untitled)
        XCTAssertEqual(resolved?.url.host, "github.com")
        XCTAssertEqual(resolved?.kindLabel, "MR / PR")
        XCTAssertNil(LinkLogic.resolve(TaskLink(linkId: 9, kind: "other", url: "file:///tmp/x")))

        let groups = LinkLogic.grouped([other, untitled, wiki, doc])
        XCTAssertEqual(groups.map(\.kind), ["doc", "mr", "related_project", "other"])
        XCTAssertEqual(groups.map(\.label), ["PRD / Doc", "MR / PR", "Wiki", "Link"])
        XCTAssertEqual(groups.first?.links.map(\.linkId), [1])
    }

    func testRepoMatchExactPathDirectoryNameAndCaseInsensitiveName() {
        let repos = [
            repo(name: "agent-bridge", path: "/Users/dev/project/agent-bridge"),
            repo(name: "Notes", path: "/Users/dev/dev/notes"),
            repo(name: "astro-blog", path: "/Users/dev/project/astro-blog"),
        ]

        XCTAssertEqual(
            RepoMatchLogic.match(repoRef: "/Users/dev/project/agent-bridge", in: repos)?.name,
            "agent-bridge"
        )
        XCTAssertEqual(
            RepoMatchLogic.match(repoRef: "agent-bridge", in: repos)?.path,
            "/Users/dev/project/agent-bridge"
        )
        XCTAssertEqual(
            RepoMatchLogic.match(repoRef: "/tmp/clones/agent-bridge", in: repos)?.name,
            "agent-bridge"
        )
        XCTAssertEqual(
            RepoMatchLogic.match(repoRef: "notes", in: repos)?.name,
            "Notes"
        )
        XCTAssertEqual(
            RepoMatchLogic.match(repoRef: "ASTRO-BLOG", in: repos)?.name,
            "astro-blog"
        )
        XCTAssertNil(RepoMatchLogic.match(repoRef: "missing-repo", in: repos))
        XCTAssertNil(RepoMatchLogic.match(repoRef: "  ", in: repos))
    }

    func testRepoNavigationTargetSelectsMatchOrFallsBackToSearchQuery() {
        let repos = [
            repo(name: "agent-bridge", path: "/Users/dev/project/agent-bridge"),
            repo(name: "notes", path: "/Users/dev/dev/notes"),
        ]

        let matched = RepoMatchLogic.navigationTarget(repoRef: "agent-bridge", in: repos)
        XCTAssertTrue(matched.didMatch)
        XCTAssertEqual(matched.matchedPath, "/Users/dev/project/agent-bridge")
        XCTAssertEqual(matched.searchQuery, "")
        XCTAssertEqual(matched.matchedName, "agent-bridge")

        let fallback = RepoMatchLogic.navigationTarget(
            repoRef: "/Users/dev/project/missing-wiki",
            in: repos
        )
        XCTAssertFalse(fallback.didMatch)
        XCTAssertNil(fallback.matchedPath)
        XCTAssertEqual(fallback.searchQuery, "missing-wiki")

        let namedFallback = RepoMatchLogic.navigationTarget(repoRef: "GhostRepo", in: repos)
        XCTAssertEqual(namedFallback.searchQuery, "GhostRepo")
        XCTAssertEqual(RepoMatchLogic.searchQuery(for: "  notes  "), "notes")
    }

    private func repo(name: String, path: String) -> RepoItem {
        RepoItem(
            name: name,
            group: "local",
            path: path,
            dirtyCount: 0,
            worktrees: []
        )
    }
}
