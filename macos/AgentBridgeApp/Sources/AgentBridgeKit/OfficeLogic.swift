import Foundation

/// Helpers for the native Office (像素办公室) section that embeds `/office`.
public enum OfficeLogic: Sendable {
    public static let sectionRawValue = "office"
    public static let sectionTitle = "办公室"
    public static let sectionSymbol = "building.2"
    public static let openInBrowserTitle = "在浏览器打开"
    public static let refreshTitle = "Refresh"

    /// Build `<serverURL>/office`, preserving host/port/path prefix.
    public static func officeURL(from serverURLString: String) -> URL? {
        let trimmed = serverURLString.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        var base = trimmed
        while base.hasSuffix("/") {
            base.removeLast()
        }
        guard let url = URL(string: base + "/office") else { return nil }
        guard let scheme = url.scheme?.lowercased(), scheme == "http" || scheme == "https" else {
            return nil
        }
        return url
    }

    public static func officeURL(from serverURL: URL) -> URL? {
        officeURL(from: serverURL.absoluteString)
    }

    /// Sidebar sections that should use a single full-width detail column (no middle list).
    public static func usesFullDetailLayout(sectionRawValue: String) -> Bool {
        sectionRawValue == Self.sectionRawValue || sectionRawValue == "webhooks"
    }
}
