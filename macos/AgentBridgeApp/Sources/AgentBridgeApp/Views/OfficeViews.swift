import AppKit
import SwiftUI
import WebKit
import AgentBridgeKit

struct OfficeWorkspace: View {
    @EnvironmentObject private var model: AppModel
    @State private var reloadToken = 0
    @State private var loadFailed = false
    @State private var isLoading = true

    private var officeURL: URL? {
        OfficeLogic.officeURL(from: model.serverURLString)
    }

    var body: some View {
        VStack(spacing: 0) {
            toolbar
            Divider()
            ZStack {
                if let officeURL {
                    OfficeWebView(
                        url: officeURL,
                        reloadToken: reloadToken,
                        isLoading: $isLoading,
                        loadFailed: $loadFailed
                    )
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    ContentUnavailableView(
                        "无法打开办公室",
                        systemImage: "exclamationmark.triangle",
                        description: Text("请在 Settings 中检查 Server URL。")
                    )
                }

                if isLoading && !loadFailed {
                    ProgressView("加载办公室…")
                        .padding(16)
                        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                }

                if loadFailed {
                    VStack(spacing: 12) {
                        Image(systemName: "wifi.exclamationmark")
                            .font(.largeTitle)
                            .foregroundStyle(.secondary)
                        Text("办公室页面加载失败")
                            .font(.headline)
                        Text("确认 agent-bridge 正在运行，且 /office 可访问。")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            .multilineTextAlignment(.center)
                        Button("重试") {
                            loadFailed = false
                            isLoading = true
                            reloadToken += 1
                        }
                        .buttonStyle(.borderedProminent)
                    }
                    .padding(24)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .background(BridgeTheme.cardFill)
                }
            }
        }
        .navigationTitle(OfficeLogic.sectionTitle)
    }

    private var toolbar: some View {
        HStack(spacing: 10) {
            Label(OfficeLogic.sectionTitle, systemImage: OfficeLogic.sectionSymbol)
                .font(.headline)
            Spacer(minLength: 0)
            Button {
                reloadToken += 1
                loadFailed = false
                isLoading = true
            } label: {
                Label(OfficeLogic.refreshTitle, systemImage: "arrow.clockwise")
            }
            .help(OfficeLogic.refreshTitle)

            Button {
                if let officeURL {
                    NSWorkspace.shared.open(officeURL)
                }
            } label: {
                Label(OfficeLogic.openInBrowserTitle, systemImage: "safari")
            }
            .help(OfficeLogic.openInBrowserTitle)
            .disabled(officeURL == nil)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 10)
        .background(.ultraThinMaterial)
    }
}

struct OfficeWebView: NSViewRepresentable {
    let url: URL
    let reloadToken: Int
    @Binding var isLoading: Bool
    @Binding var loadFailed: Bool

    func makeCoordinator() -> Coordinator {
        Coordinator(isLoading: $isLoading, loadFailed: $loadFailed)
    }

    func makeNSView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.defaultWebpagePreferences.allowsContentJavaScript = true
        let view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = context.coordinator
        view.setValue(false, forKey: "drawsBackground")
        view.load(URLRequest(url: url))
        return view
    }

    func updateNSView(_ nsView: WKWebView, context: Context) {
        if context.coordinator.lastReloadToken != reloadToken {
            context.coordinator.lastReloadToken = reloadToken
            nsView.load(URLRequest(url: url))
        } else if nsView.url?.absoluteString != url.absoluteString {
            nsView.load(URLRequest(url: url))
        }
    }

    final class Coordinator: NSObject, WKNavigationDelegate {
        var lastReloadToken = -1
        private var isLoading: Binding<Bool>
        private var loadFailed: Binding<Bool>

        init(isLoading: Binding<Bool>, loadFailed: Binding<Bool>) {
            self.isLoading = isLoading
            self.loadFailed = loadFailed
        }

        func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
            isLoading.wrappedValue = true
            loadFailed.wrappedValue = false
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            isLoading.wrappedValue = false
            loadFailed.wrappedValue = false
        }

        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
            isLoading.wrappedValue = false
            loadFailed.wrappedValue = true
        }

        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
            isLoading.wrappedValue = false
            loadFailed.wrappedValue = true
        }
    }
}
