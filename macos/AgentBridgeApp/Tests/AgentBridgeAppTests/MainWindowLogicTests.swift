import XCTest
@testable import AgentBridgeKit

final class MainWindowLogicTests: XCTestCase {
    func testMatchesRealMainWindow() {
        XCTAssertTrue(
            MainWindowLogic.isMainWindowCandidate(
                title: "Agent Bridge",
                levelRawValue: MainWindowLogic.normalLevelRawValue,
                isPanel: false,
                width: 1240
            )
        )
    }

    func testRejectsMenuBarSizedWindow() {
        XCTAssertFalse(
            MainWindowLogic.isMainWindowCandidate(
                title: "Agent Bridge",
                levelRawValue: MainWindowLogic.normalLevelRawValue,
                isPanel: false,
                width: 340
            )
        )
    }

    func testRejectsPanelAndWrongTitleOrLevel() {
        XCTAssertFalse(
            MainWindowLogic.isMainWindowCandidate(
                title: "Agent Bridge",
                levelRawValue: MainWindowLogic.normalLevelRawValue,
                isPanel: true,
                width: 800
            )
        )
        XCTAssertFalse(
            MainWindowLogic.isMainWindowCandidate(
                title: "Settings",
                levelRawValue: MainWindowLogic.normalLevelRawValue,
                isPanel: false,
                width: 800
            )
        )
        XCTAssertFalse(
            MainWindowLogic.isMainWindowCandidate(
                title: "Agent Bridge",
                levelRawValue: 3,
                isPanel: false,
                width: 800
            )
        )
    }

    func testWindowConstants() {
        XCTAssertEqual(MainWindowLogic.windowID, "main")
        XCTAssertEqual(MainWindowLogic.windowTitle, "Agent Bridge")
        XCTAssertEqual(MainWindowLogic.minimumWidth, 400)
        XCTAssertEqual(MainWindowLogic.normalLevelRawValue, 0)
    }
}
