import SwiftUI
import AgentBridgeKit

struct WebhooksWorkspace: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                header
                if let error = model.webhookError, !error.isEmpty {
                    Text(error)
                        .font(.callout)
                        .foregroundStyle(.red)
                        .textSelection(.enabled)
                        .padding(12)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(Color.red.opacity(0.08), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                }
                fallbackCard
                botsCard
            }
            .padding(18)
        }
        .background(BridgeTheme.canvas)
        .navigationTitle("Webhooks")
        .task {
            await model.refreshBotWebhooks()
        }
    }

    private var header: some View {
        HStack(alignment: .firstTextBaseline) {
            VStack(alignment: .leading, spacing: 4) {
                Text("回调路由")
                    .font(.title2.weight(.semibold))
                Text("查看并编辑全局 fallback webhook，以及每个 owner_bot 的独立回调。密钥只显示是否已配置，不会回显明文。")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer()
            Button {
                Task { await model.refreshBotWebhooks() }
            } label: {
                Label("Refresh", systemImage: "arrow.clockwise")
            }
            .buttonStyle(.bordered)
            Button {
                model.startAddBotWebhook()
            } label: {
                Label("Add Bot", systemImage: "plus")
            }
            .buttonStyle(.borderedProminent)
        }
    }

    private var fallbackCard: some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    SectionHeader(title: "Global Fallback")
                    Spacer()
                    Button("Edit") {
                        model.startEditFallbackWebhook()
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                }
                if let fallback = model.botWebhooks?.fallback {
                    HStack(spacing: 8) {
                        Text(fallback.configured ? "已配置 URL" : "未配置 URL")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(fallback.configured ? Color.green : Color.secondary)
                        AuthBadge(hasAuth: fallback.hasAuth)
                    }
                    MetaRow(title: "URL", value: fallback.url.isEmpty ? "—" : fallback.url)
                } else {
                    HStack(spacing: 8) {
                        ProgressView().controlSize(.small)
                        Text("Loading fallback webhook…")
                            .foregroundStyle(.secondary)
                    }
                }
            }
        }
    }

    private var botsCard: some View {
        CardSurface {
            VStack(alignment: .leading, spacing: 12) {
                SectionHeader(title: "Registered Bots")
                if let bots = model.botWebhooks?.bots {
                    if bots.isEmpty {
                        EmptyHint(text: "还没有注册任何 bot webhook。未单独配置的 owner_bot 会走全局 fallback。")
                    } else {
                        VStack(spacing: 10) {
                            ForEach(bots) { bot in
                                BotWebhookRow(bot: bot)
                            }
                        }
                    }
                } else {
                    HStack(spacing: 8) {
                        ProgressView().controlSize(.small)
                        Text("Loading bot webhooks…")
                            .foregroundStyle(.secondary)
                    }
                }
            }
        }
    }
}

struct BotWebhookRow: View {
    @EnvironmentObject private var model: AppModel
    let bot: BotWebhookEntry
    @State private var hovering = false

    var body: some View {
        HStack(alignment: .center, spacing: 12) {
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 8) {
                    Text(bot.ownerBot)
                        .font(.body.weight(.semibold))
                        .lineLimit(1)
                    AuthBadge(hasAuth: bot.hasAuth)
                }
                Text(bot.url.isEmpty ? "—" : bot.url)
                    .font(.system(.caption, design: .monospaced))
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                    .textSelection(.enabled)
            }
            Spacer(minLength: 8)
            Button("Edit") {
                model.startEditBotWebhook(bot)
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            Button("Delete", role: .destructive) {
                model.webhookPendingDelete = bot
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
        }
        .padding(12)
        .background(SelectableRowBackground(selected: false, hovering: hovering))
        .onHover { hovering = $0 }
    }
}

struct AuthBadge: View {
    let hasAuth: Bool

    var body: some View {
        Text(BotWebhookLogic.authBadge(hasAuth: hasAuth))
            .font(.caption2.weight(.semibold))
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background((hasAuth ? Color.green : Color.secondary).opacity(0.14), in: Capsule())
            .foregroundStyle(hasAuth ? Color.green : Color.secondary)
    }
}

struct WebhookEditorSheet: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss

    @State private var ownerBot = ""
    @State private var url = ""
    @State private var auth = ""
    @State private var clearAuth = false
    @State private var localError: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text(title)
                .font(.title2.weight(.semibold))
            Form {
                if model.webhookEditorMode != .editFallback {
                    if model.webhookEditorMode == .editBot {
                        LabeledContent("owner_bot", value: ownerBot)
                    } else {
                        TextField("owner_bot", text: $ownerBot)
                    }
                }
                TextField("Webhook URL", text: $url)
                SecureField("Auth Token", text: $auth, prompt: Text(authPlaceholder))
                    .disabled(clearAuth)
                if model.webhookEditorMode != .createBot {
                    Toggle("清除现有密钥", isOn: $clearAuth)
                }
            }
            if let localError, !localError.isEmpty {
                Text(localError)
                    .font(.caption)
                    .foregroundStyle(.red)
            } else if let error = model.webhookError, !error.isEmpty {
                Text(error)
                    .font(.caption)
                    .foregroundStyle(.red)
            }
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }
                    .keyboardShortcut(.cancelAction)
                Button(model.webhookEditorMode == .createBot ? "Add" : "Save") {
                    Task { await save() }
                }
                .buttonStyle(.borderedProminent)
                .disabled(!canSubmit || model.webhookBusy)
            }
        }
        .padding(20)
        .frame(width: 500)
        .onAppear(perform: populate)
        .onChange(of: clearAuth) { _, enabled in
            if enabled { auth = "" }
        }
    }

    private var title: String {
        switch model.webhookEditorMode {
        case .createBot: return "Add Bot Webhook"
        case .editBot: return "Edit Bot Webhook"
        case .editFallback: return "Edit Fallback Webhook"
        }
    }

    private var authPlaceholder: String {
        model.webhookEditorMode == .createBot ? "可选" : "留空则保留现有密钥"
    }

    private var canSubmit: Bool {
        if model.webhookEditorMode != .editFallback && !BotWebhookLogic.isValidOwnerBot(ownerBot) {
            return false
        }
        let allowEmptyURL = model.webhookEditorMode == .editFallback
        return BotWebhookLogic.isValidWebhookURL(url, allowEmpty: allowEmptyURL)
    }

    private func populate() {
        localError = nil
        auth = ""
        clearAuth = false
        switch model.webhookEditorMode {
        case .createBot:
            ownerBot = ""
            url = ""
        case .editBot:
            ownerBot = model.webhookEditorOwnerBot
            url = model.botWebhooks?.bots.first(where: { $0.ownerBot == ownerBot })?.url ?? ""
        case .editFallback:
            ownerBot = ""
            url = model.botWebhooks?.fallback.url ?? ""
        }
    }

    private func save() async {
        localError = nil
        if model.webhookEditorMode != .editFallback && !BotWebhookLogic.isValidOwnerBot(ownerBot) {
            localError = "owner_bot 不能为空"
            return
        }
        let allowEmptyURL = model.webhookEditorMode == .editFallback
        if !BotWebhookLogic.isValidWebhookURL(url, allowEmpty: allowEmptyURL) {
            localError = "Webhook URL 必须以 http:// 或 https:// 开头"
            return
        }
        let ok = await model.saveWebhookEditor(
            ownerBot: ownerBot,
            url: url,
            auth: auth,
            clearAuth: clearAuth
        )
        if ok {
            dismiss()
        } else {
            localError = model.webhookError
        }
    }
}
