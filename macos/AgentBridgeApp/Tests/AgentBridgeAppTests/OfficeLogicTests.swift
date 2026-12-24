import XCTest
@testable import AgentBridgeKit

final class OfficeLogicTests: XCTestCase {
    func testOfficeURLAppendsPathAndTrimsTrailingSlash() {
        XCTAssertEqual(
            OfficeLogic.officeURL(from: "http://127.0.0.1:8766")?.absoluteString,
            "http://127.0.0.1:8766/office"
        )
        XCTAssertEqual(
            OfficeLogic.officeURL(from: "http://127.0.0.1:8766/")?.absoluteString,
            "http://127.0.0.1:8766/office"
        )
        XCTAssertEqual(
            OfficeLogic.officeURL(from: "  https://localhost:9000  ")?.host,
            "localhost"
        )
    }

    func testOfficeURLRejectsEmptyAndNonHTTP() {
        XCTAssertNil(OfficeLogic.officeURL(from: ""))
        XCTAssertNil(OfficeLogic.officeURL(from: "   "))
        XCTAssertNil(OfficeLogic.officeURL(from: "file:///tmp/office"))
        XCTAssertNil(OfficeLogic.officeURL(from: "ftp://example.com"))
    }

    func testSectionMetadata() {
        XCTAssertEqual(OfficeLogic.sectionRawValue, "office")
        XCTAssertEqual(OfficeLogic.sectionTitle, "办公室")
        XCTAssertEqual(OfficeLogic.sectionSymbol, "building.2")
        XCTAssertEqual(OfficeLogic.openInBrowserTitle, "在浏览器打开")
        XCTAssertTrue(OfficeLogic.usesFullDetailLayout(sectionRawValue: "office"))
        XCTAssertTrue(OfficeLogic.usesFullDetailLayout(sectionRawValue: "webhooks"))
        XCTAssertFalse(OfficeLogic.usesFullDetailLayout(sectionRawValue: "projects"))
    }
}
