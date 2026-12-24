import Foundation

public enum LaunchdSupport {
    public static let label = "com.agent-bridge"

    public static func plistURL(home: URL = FileManager.default.homeDirectoryForCurrentUser) -> URL {
        home.appendingPathComponent("Library/LaunchAgents/\(label).plist")
    }

    public static func serviceTarget(uid: UInt32) -> String {
        "gui/\(uid)/\(label)"
    }

    public static func domainTarget(uid: UInt32) -> String {
        "gui/\(uid)"
    }

    public static func startArguments(uid: UInt32, plistPath: String) -> [String] {
        ["bootstrap", domainTarget(uid: uid), plistPath]
    }

    public static func stopArguments(uid: UInt32) -> [String] {
        ["bootout", serviceTarget(uid: uid)]
    }

    public static func restartArguments(uid: UInt32) -> [String] {
        ["kickstart", "-k", serviceTarget(uid: uid)]
    }

    public static func printArguments(uid: UInt32) -> [String] {
        ["print", serviceTarget(uid: uid)]
    }

    public static func readRunAtLoad(from data: Data) throws -> Bool {
        let object = try PropertyListSerialization.propertyList(from: data, options: [], format: nil)
        guard let dict = object as? [String: Any] else {
            throw LaunchdSupportError.invalidPlist
        }
        if let flag = dict["RunAtLoad"] as? Bool {
            return flag
        }
        if let number = dict["RunAtLoad"] as? NSNumber {
            return number.boolValue
        }
        return false
    }

    public static func writeRunAtLoad(_ enabled: Bool, into data: Data) throws -> Data {
        var format = PropertyListSerialization.PropertyListFormat.xml
        let object = try PropertyListSerialization.propertyList(from: data, options: [.mutableContainersAndLeaves], format: &format)
        guard var dict = object as? [String: Any] else {
            throw LaunchdSupportError.invalidPlist
        }
        dict["RunAtLoad"] = enabled
        return try PropertyListSerialization.data(fromPropertyList: dict, format: format, options: 0)
    }

    public static func parsePrintOutput(_ output: String) -> LaunchdRuntimeStatus {
        var pid: Int?
        var state: String?
        for rawLine in output.split(whereSeparator: \.isNewline) {
            let line = rawLine.trimmingCharacters(in: .whitespaces)
            if line.hasPrefix("pid =") {
                pid = Int(line.split(separator: "=").last?.trimmingCharacters(in: .whitespaces) ?? "")
            } else if line.hasPrefix("state =") {
                state = line.split(separator: "=").last?.trimmingCharacters(in: .whitespaces)
            }
        }
        let running = (state?.localizedCaseInsensitiveContains("running") == true) || pid != nil
        return LaunchdRuntimeStatus(running: running, pid: pid, state: state)
    }
}

public struct LaunchdRuntimeStatus: Equatable, Sendable {
    public var running: Bool
    public var pid: Int?
    public var state: String?

    public init(running: Bool, pid: Int?, state: String?) {
        self.running = running
        self.pid = pid
        self.state = state
    }
}

public enum LaunchdSupportError: LocalizedError, Equatable {
    case invalidPlist
    case missingPlist(String)
    case commandFailed(String)

    public var errorDescription: String? {
        switch self {
        case .invalidPlist:
            return "LaunchAgent plist is invalid"
        case .missingPlist(let path):
            return "LaunchAgent plist not found at \(path). Run `agent-bridge init` first."
        case .commandFailed(let message):
            return message
        }
    }
}
