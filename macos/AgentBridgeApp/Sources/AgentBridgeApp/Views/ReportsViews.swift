import AppKit
import Charts
import SwiftUI
import UniformTypeIdentifiers
import AgentBridgeKit

private struct ReportChartRow: Identifiable {
    var id: String { key }
    var key: String
    var label: String
    var value: Int
}

struct ReportsFilterColumn: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Period")
                .font(.caption.weight(.semibold))
                .foregroundStyle(.secondary)
            Picker("Period", selection: $model.reportPeriod) {
                ForEach(ReportPeriod.allCases) { period in
                    Text(period.label).tag(period)
                }
            }
            .pickerStyle(.segmented)
            Text("Live project, work task, and agent metrics. Export uses the selected day or week window.")
                .font(.caption)
                .foregroundStyle(.secondary)
            Button("Refresh Reports") {
                Task { await model.refreshReports() }
            }
            .buttonStyle(.bordered)
            Spacer()
        }
        .padding(16)
        .background(BridgeTheme.canvas)
        .navigationTitle("Reports")
        .task {
            await model.refreshReports()
        }
    }
}

struct ReportsDetailView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                header
                if let overview = model.reportsOverview {
                    kpiGrid(overview)
                    statusChart(overview)
                    projectHealth(overview)
                } else {
                    HStack(spacing: 8) {
                        ProgressView()
                            .controlSize(.small)
                        emptyState("Loading reports…")
                    }
                }
                if let tasks = model.reportsTasks {
                    tasksCharts(tasks)
                }
                if let agents = model.reportsAgentTasks {
                    agentCharts(agents)
                }
            }
            .padding(18)
        }
        .background(BridgeTheme.canvas)
    }

    private var header: some View {
        HStack {
            VStack(alignment: .leading, spacing: 4) {
                Text("Reports")
                    .font(.title2.weight(.semibold))
                if let generated = model.reportsOverview?.generatedAt {
                    Text("Generated \(generated)")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }
            Spacer()
            Button {
                Task { await exportReport() }
            } label: {
                Label("Export Markdown", systemImage: "square.and.arrow.up")
            }
            .buttonStyle(.borderedProminent)
        }
    }

    private func kpiGrid(_ overview: ReportsOverview) -> some View {
        let tasks = model.reportsTasks
        let agents = model.reportsAgentTasks
        let done = overview.tasksByStatus["done"] ?? 0
        let total = overview.tasksByStatus.values.reduce(0, +)
        return LazyVGrid(columns: [GridItem(.adaptive(minimum: 150), spacing: 10)], spacing: 10) {
            kpi("Active Projects", "\(overview.activeProjects)", "folder")
            kpi("Open Tasks", "\(overview.openTasks)", "checklist")
            kpi("Completed This Week", "\(overview.completedThisWeek)", "checkmark.circle")
            kpi("Completion Rate", ReportLogic.percent(ReportLogic.completionRate(done: done, total: total)), "chart.pie")
            kpi("Overdue", "\(overview.overdue)", "clock.badge.exclamationmark")
            kpi("Blocked", "\(overview.blocked)", "hand.raised")
            kpi("Agent Tasks", "\(agents?.volume ?? 0)", "bolt.horizontal")
            kpi("Success Rate", ReportLogic.percent(agents?.successRate ?? 0), "chart.line.uptrend.xyaxis")
            kpi("Avg Duration", ReportLogic.duration(agents?.avgDurationSeconds ?? 0), "timer")
            kpi("Running Agents", "\(overview.agentTasksRunning)", "play.circle")
            if let tasks {
                kpi("Total Work Tasks", "\(tasks.total)", "square.stack")
            }
        }
    }

    private func kpi(_ title: String, _ value: String, _ symbol: String) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Image(systemName: symbol)
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(.secondary)
                    Text(title)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
                Text(value)
                    .font(.title2.weight(.semibold).monospacedDigit())
            }
        }
    }

    private func statusChart(_ overview: ReportsOverview) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(title: "Task Status")
                let rows = chartRows(overview.tasksByStatus, order: WorkTaskStatus.allCases.map(\.rawValue), labels: { WorkTaskStatus(rawValue: $0)?.label ?? $0 })
                if rows.allSatisfy({ $0.value == 0 }) {
                    emptyState("No work tasks to chart.")
                } else {
                    Chart(rows) { row in
                        BarMark(
                            x: .value("Status", row.label),
                            y: .value("Count", row.value)
                        )
                        .foregroundStyle(BridgeTheme.statusColor(row.key))
                        .cornerRadius(5)
                    }
                    .chartLegend(.hidden)
                    .frame(height: 180)
                    Chart(rows.filter { $0.value > 0 }) { row in
                        SectorMark(
                            angle: .value("Count", row.value),
                            innerRadius: .ratio(0.58)
                        )
                        .foregroundStyle(by: .value("Status", row.label))
                    }
                    .chartForegroundStyleScale(
                        domain: rows.filter { $0.value > 0 }.map(\.label),
                        range: rows.filter { $0.value > 0 }.map { BridgeTheme.statusColor($0.key) }
                    )
                    .chartLegend(position: .bottom, alignment: .leading)
                    .frame(height: 210)
                }
            }
        }
    }

    private func projectHealth(_ overview: ReportsOverview) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(title: "Project Health")
                if overview.projectHealth.isEmpty {
                    emptyState("No projects yet.")
                } else {
                    Chart(overview.projectHealth) { item in
                        BarMark(
                            x: .value("Progress", item.progress),
                            y: .value("Project", item.name)
                        )
                        .foregroundStyle(Color.accentColor.gradient)
                        .cornerRadius(5)
                        .annotation(position: .trailing, alignment: .leading) {
                            Text(ReportLogic.percent(item.progress))
                                .font(.caption2)
                                .foregroundStyle(.secondary)
                                .monospacedDigit()
                        }
                    }
                    .chartXScale(domain: 0...1.18)
                    .chartXAxis {
                        AxisMarks(values: [0, 0.25, 0.5, 0.75, 1]) { value in
                            AxisGridLine()
                            AxisValueLabel {
                                if let progress = value.as(Double.self) {
                                    Text(ReportLogic.percent(progress))
                                }
                            }
                        }
                    }
                    .frame(height: CGFloat(max(120, overview.projectHealth.count * 36)))
                    ForEach(overview.projectHealth) { item in
                        HStack {
                            Text(item.name)
                            Spacer()
                            Text("\(item.doneTasks)/\(item.nonCancelledTasks)")
                                .foregroundStyle(.secondary)
                                .monospacedDigit()
                            StatusPill(status: item.status)
                        }
                        .font(.caption)
                    }
                }
            }
        }
    }

    private func tasksCharts(_ report: TasksReport) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(title: "Tasks by Project")
                if report.workloadByProject.isEmpty {
                    emptyState("No open task workload.")
                } else {
                    Chart(report.workloadByProject) { row in
                        BarMark(
                            x: .value("Open", row.openTasks),
                            y: .value("Project", row.name ?? row.projectId)
                        )
                        .foregroundStyle(Color.accentColor.gradient)
                        .cornerRadius(5)
                    }
                    .chartXScale(domain: 0...(max(1, report.workloadByProject.map(\.openTasks).max() ?? 1) + 1))
                    .frame(height: CGFloat(max(120, report.workloadByProject.count * 28)))
                }
                SectionHeader(title: "Daily Completions")
                if report.dailyCompletionTrend.allSatisfy({ $0.completed == 0 }) {
                    emptyState("No completions in the last 14 days.")
                } else {
                    Chart(report.dailyCompletionTrend) { point in
                        LineMark(
                            x: .value("Date", shortDate(point.date)),
                            y: .value("Completed", point.completed)
                        )
                        .interpolationMethod(.linear)
                        PointMark(
                            x: .value("Date", shortDate(point.date)),
                            y: .value("Completed", point.completed)
                        )
                    }
                    .chartYScale(domain: 0...max(1, (report.dailyCompletionTrend.map(\.completed).max() ?? 1)))
                    .frame(height: 160)
                }
            }
        }
    }

    private func agentCharts(_ report: AgentTasksReport) -> some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(title: "Agent Task Outcomes")
                let rows = chartRows(report.statusDistribution, order: TaskStatus.allCases.map(\.rawValue), labels: { TaskStatus(rawValue: $0)?.label ?? $0 })
                if report.volume == 0 {
                    emptyState("No agent tasks yet.")
                } else {
                    Chart(rows) { row in
                        BarMark(
                            x: .value("Status", row.label),
                            y: .value("Count", row.value)
                        )
                        .foregroundStyle(BridgeTheme.statusColor(row.key))
                        .cornerRadius(5)
                    }
                    .chartLegend(.hidden)
                    .frame(height: 180)
                    if !report.byTool.isEmpty {
                        SectionHeader(title: "By Tool")
                        Chart(report.byTool) { row in
                            BarMark(
                                x: .value("Tool", row.key),
                                y: .value("Volume", row.volume)
                            )
                            .foregroundStyle(Color.accentColor.gradient)
                            .cornerRadius(5)
                        }
                        .frame(height: 140)
                    }
                }
            }
        }
    }

    private func chartRows(
        _ counts: [String: Int],
        order: [String],
        labels: (String) -> String
    ) -> [ReportChartRow] {
        ReportLogic.nonzeroCounts(counts, order: order).map { row in
            ReportChartRow(key: row.key, label: labels(row.key), value: row.value)
        }
    }

    private func shortDate(_ raw: String?) -> String {
        guard let raw, raw.count >= 10 else { return raw ?? "" }
        let parts = raw.split(separator: "-")
        if parts.count == 3 {
            return "\(parts[1])/\(parts[2])"
        }
        return raw
    }

    private func emptyState(_ text: String) -> some View {
        Text(text)
            .font(.callout)
            .foregroundStyle(.secondary)
            .frame(maxWidth: .infinity, minHeight: 64, alignment: .leading)
    }

    private func exportReport() async {
        await model.exportReport()
        let markdown = model.exportedMarkdown
        guard !markdown.isEmpty else { return }
        WorkspaceActions.copy(markdown)
        let panel = NSSavePanel()
        panel.canCreateDirectories = true
        panel.nameFieldStringValue = "agent-bridge-\(model.reportPeriod.rawValue)-report.md"
        panel.allowedContentTypes = [UTType(filenameExtension: "md") ?? .plainText]
        if panel.runModal() == .OK, let url = panel.url {
            try? markdown.write(to: url, atomically: true, encoding: .utf8)
        }
    }
}
