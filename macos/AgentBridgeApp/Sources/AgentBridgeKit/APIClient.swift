import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

public enum APIClientError: LocalizedError, Equatable {
    case invalidURL
    case http(Int, String)
    case decoding(String)
    case transport(String)

    public var errorDescription: String? {
        switch self {
        case .invalidURL:
            return "Invalid server URL"
        case .http(_, let message):
            return message
        case .decoding(let message):
            return message
        case .transport(let message):
            return message
        }
    }
}

public actor APIClient {
    public var baseURL: URL
    private let session: URLSession

    public init(baseURL: URL, session: URLSession = .shared) {
        self.baseURL = baseURL
        self.session = session
    }

    public func updateBaseURL(_ url: URL) {
        baseURL = url
    }

    public func health() async throws -> HealthResponse {
        try await get("/health")
    }

    public func publicConfig() async throws -> PublicConfig {
        try await get("/config")
    }

    public func tasks() async throws -> [TaskItem] {
        let payload: TaskListResponse = try await get("/tasks")
        return payload.tasks
    }

    public func task(id: String, tail: Int = 0) async throws -> TaskItem {
        var path = "/tasks/\(id)"
        if tail > 0 {
            path += "?tail=\(tail)"
        }
        return try await get(path)
    }

    public func logs(id: String, tail: Int = 200) async throws -> [String] {
        let payload: TaskLogsResponse = try await get("/tasks/\(id)/logs?follow=0&tail=\(tail)")
        return payload.logTail ?? []
    }

    public func events(id: String) async throws -> [TaskEvent] {
        let payload: TaskEventsResponse = try await get("/tasks/\(id)/events")
        return payload.events
    }

    public func repos(refresh: Bool = false, query: String = "") async throws -> RepoInventory {
        var parts: [String] = []
        if refresh { parts.append("refresh=1") }
        if !query.isEmpty {
            let encoded = query.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? query
            parts.append("q=\(encoded)")
        }
        let suffix = parts.isEmpty ? "" : "?\(parts.joined(separator: "&"))"
        return try await get("/repos\(suffix)")
    }

    public func stop(id: String, force: Bool = false) async throws -> MutationResponse {
        try await post("/tasks/\(id)/stop", body: ["force": force])
    }

    public func reply(id: String, action: String, answer: String = "") async throws -> MutationResponse {
        try await post("/tasks/\(id)/reply", body: ["action": action, "answer": answer])
    }

    public func resume(id: String, prompt: String, model: String = "", approvalPolicy: String = "") async throws -> TaskItem {
        try await post(
            "/tasks/\(id)/resume",
            body: [
                "prompt": prompt,
                "model": model,
                "approval_policy": approvalPolicy,
            ]
        )
    }

    public func removeWorktree(repoPath: String, worktreePath: String, force: Bool = false) async throws -> MutationResponse {
        try await post(
            "/repos/worktrees/remove",
            body: [
                "repo_path": repoPath,
                "worktree_path": worktreePath,
                "force": force,
            ]
        )
    }

    public func pruneWorktrees(repoPath: String) async throws -> MutationResponse {
        try await post("/repos/worktrees/prune", body: ["repo_path": repoPath])
    }

    public func projects(status: String = "", owner: String = "", query: String = "") async throws -> [ProjectItem] {
        let payload: ProjectListResponse = try await get(Self.path("/projects", query: [
            "status": status,
            "owner": owner,
            "q": query,
        ]))
        return payload.projects
    }

    public func project(id: String) async throws -> ProjectItem {
        try await get("/projects/\(Self.encodePath(id))")
    }

    public func createProject(_ body: [String: Any]) async throws -> ProjectItem {
        try await post("/projects", body: body)
    }

    public func updateProject(id: String, _ body: [String: Any]) async throws -> ProjectItem {
        try await patch("/projects/\(Self.encodePath(id))", body: body)
    }

    public func workTasks(
        projectId: String = "",
        status: String = "",
        priority: String = "",
        sourceKind: String = "",
        query: String = "",
        unassignedProject: Bool = false
    ) async throws -> [WorkTask] {
        var items: [String: String] = [
            "project_id": projectId,
            "status": status,
            "priority": priority,
            "source_kind": sourceKind,
            "q": query,
        ]
        if unassignedProject {
            items["unassigned_project"] = "1"
        }
        let payload: WorkTaskListResponse = try await get(Self.path("/work-tasks", query: items))
        return payload.tasks
    }

    public func workTask(id: String) async throws -> WorkTask {
        try await get("/work-tasks/\(Self.encodePath(id))")
    }

    public func createWorkTask(_ body: [String: Any]) async throws -> WorkTask {
        try await post("/work-tasks", body: body)
    }

    public func updateWorkTask(id: String, _ body: [String: Any]) async throws -> WorkTask {
        try await patch("/work-tasks/\(Self.encodePath(id))", body: body)
    }

    public func workTaskActivity(id: String) async throws -> [WorkTaskActivity] {
        let payload: WorkTaskActivityListResponse = try await get("/work-tasks/\(Self.encodePath(id))/activity")
        return payload.activity
    }

    public func addWorkTaskNote(id: String, note: String, actor: String = "") async throws -> WorkTaskNoteResponse {
        var body: [String: Any] = ["note": note]
        if !actor.isEmpty { body["actor"] = actor }
        return try await post("/work-tasks/\(Self.encodePath(id))/activity", body: body)
    }

    public func dispatchWorkTask(id: String, body: [String: Any]) async throws -> WorkTaskDispatchResponse {
        try await post("/work-tasks/\(Self.encodePath(id))/dispatch", body: body)
    }

    public func linkAgentTask(workTaskId: String, agentTaskId: String, actor: String = "") async throws -> WorkTask {
        var body: [String: Any] = [:]
        if !actor.isEmpty { body["actor"] = actor }
        return try await post(
            "/work-tasks/\(Self.encodePath(workTaskId))/agent-tasks/\(Self.encodePath(agentTaskId))",
            body: body
        )
    }

    public func unlinkAgentTask(workTaskId: String, agentTaskId: String) async throws -> WorkTask {
        try await delete("/work-tasks/\(Self.encodePath(workTaskId))/agent-tasks/\(Self.encodePath(agentTaskId))")
    }

    public func reportsOverview() async throws -> ReportsOverview {
        try await get("/reports/overview")
    }

    public func reportsTasks() async throws -> TasksReport {
        try await get("/reports/tasks")
    }

    public func reportsAgentTasks() async throws -> AgentTasksReport {
        try await get("/reports/agent-tasks")
    }

    public func botWebhooks() async throws -> BotWebhooksResponse {
        try await get("/bot-webhooks")
    }

    public func upsertBotWebhook(
        ownerBot: String,
        url: String,
        auth: String? = nil,
        keepExistingAuth: Bool = true,
        clearAuth: Bool = false
    ) async throws -> BotWebhookMutationResponse {
        var body: [String: Any] = [
            "owner_bot": ownerBot,
            "url": url,
            "keep_existing_auth": keepExistingAuth,
            "clear_auth": clearAuth,
        ]
        if let auth, !auth.isEmpty {
            body["auth"] = auth
        }
        return try await put("/bot-webhooks", body: body)
    }

    public func updateFallbackWebhook(
        url: String,
        auth: String? = nil,
        keepExistingAuth: Bool = true,
        clearAuth: Bool = false
    ) async throws -> BotWebhookMutationResponse {
        var body: [String: Any] = [
            "url": url,
            "keep_existing_auth": keepExistingAuth,
            "clear_auth": clearAuth,
        ]
        if let auth, !auth.isEmpty {
            body["auth"] = auth
        }
        return try await put("/bot-webhooks/fallback", body: body)
    }

    public func deleteBotWebhook(ownerBot: String) async throws -> BotWebhookMutationResponse {
        try await delete("/bot-webhooks/\(Self.encodePath(ownerBot))")
    }

    public func reportsExport(period: String = "week") async throws -> ReportExport {
        try await get(Self.path("/reports/export", query: [
            "format": "markdown",
            "period": period,
        ]))
    }

    public func agentTasks() async throws -> [TaskItem] {
        let payload: TaskListResponse = try await get("/agent-tasks")
        return payload.tasks
    }

    static func path(_ path: String, query: [String: String]) -> String {
        let items = query
            .filter { !$0.value.isEmpty }
            .sorted { $0.key < $1.key }
            .map { key, value in
                let encoded = value.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? value
                return "\(key)=\(encoded)"
            }
        if items.isEmpty { return path }
        return path + "?" + items.joined(separator: "&")
    }

    static func encodePath(_ value: String) -> String {
        value.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? value
    }

    private func get<T: Decodable>(_ path: String) async throws -> T {
        try await send(path: path, method: "GET", body: nil)
    }

    private func post<T: Decodable>(_ path: String, body: [String: Any]) async throws -> T {
        let data = try JSONSerialization.data(withJSONObject: body, options: [])
        return try await send(path: path, method: "POST", body: data)
    }

    private func patch<T: Decodable>(_ path: String, body: [String: Any]) async throws -> T {
        let data = try JSONSerialization.data(withJSONObject: body, options: [])
        return try await send(path: path, method: "PATCH", body: data)
    }

    private func put<T: Decodable>(_ path: String, body: [String: Any]) async throws -> T {
        let data = try JSONSerialization.data(withJSONObject: body, options: [])
        return try await send(path: path, method: "PUT", body: data)
    }

    private func delete<T: Decodable>(_ path: String) async throws -> T {
        try await send(path: path, method: "DELETE", body: nil)
    }

    private func send<T: Decodable>(path: String, method: String, body: Data?) async throws -> T {
        guard let url = URL(string: path, relativeTo: baseURL)?.absoluteURL else {
            throw APIClientError.invalidURL
        }
        var request = URLRequest(url: url)
        request.httpMethod = method
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.timeoutInterval = 20
        if let body {
            request.httpBody = body
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await session.data(for: request)
        } catch {
            throw APIClientError.transport(error.localizedDescription)
        }
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        if status >= 400 {
            if let payload = try? JSONCoding.decoder.decode(APIErrorPayload.self, from: data) {
                throw APIClientError.http(status, payload.message ?? payload.error ?? "HTTP \(status)")
            }
            throw APIClientError.http(status, "HTTP \(status)")
        }
        do {
            return try JSONCoding.decoder.decode(T.self, from: data)
        } catch {
            throw APIClientError.decoding(error.localizedDescription)
        }
    }
}
