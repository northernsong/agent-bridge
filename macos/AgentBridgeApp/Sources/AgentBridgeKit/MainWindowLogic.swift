import Foundation

/// Pure helpers for identifying the SwiftUI main window among AppKit windows.
/// Kept free of AppKit types so unit tests can cover the matching rules.
public enum MainWindowLogic: Sendable {
    public static let windowID = "main"
    public static let windowTitle = "Agent Bridge"
    /// Menu bar extras / popovers are ~340pt; the real main window is much wider.
    public static let minimumWidth: CGFloat = 400
    /// `NSWindow.Level.normal.rawValue`
    public static let normalLevelRawValue = 0

    public static func isMainWindowCandidate(
        title: String,
        levelRawValue: Int,
        isPanel: Bool,
        width: CGFloat
    ) -> Bool {
        title == windowTitle
            && levelRawValue == normalLevelRawValue
            && !isPanel
            && width > minimumWidth
    }
}
