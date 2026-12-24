import Darwin
import Foundation
import AgentBridgeKit

enum LaunchdController {
    static var uid: UInt32 { getuid() }

    static func plistURL() -> URL {
        LaunchdSupport.plistURL()
    }

    static func status() -> LaunchdRuntimeStatus {
        let result = runLaunchctl(LaunchdSupport.printArguments(uid: uid))
        if result.status != 0 {
            return LaunchdRuntimeStatus(running: false, pid: nil, state: "stopped")
        }
        return LaunchdSupport.parsePrintOutput(result.output)
    }

    static func readRunAtLoad() throws -> Bool {
        let url = plistURL()
        guard FileManager.default.fileExists(atPath: url.path) else {
            throw LaunchdSupportError.missingPlist(url.path)
        }
        let data = try Data(contentsOf: url)
        return try LaunchdSupport.readRunAtLoad(from: data)
    }

    static func writeRunAtLoad(_ enabled: Bool) throws {
        let url = plistURL()
        guard FileManager.default.fileExists(atPath: url.path) else {
            throw LaunchdSupportError.missingPlist(url.path)
        }
        let data = try Data(contentsOf: url)
        let updated = try LaunchdSupport.writeRunAtLoad(enabled, into: data)
        try updated.write(to: url, options: .atomic)
    }

    static func start() throws {
        let url = plistURL()
        guard FileManager.default.fileExists(atPath: url.path) else {
            throw LaunchdSupportError.missingPlist(url.path)
        }
        let boot = runLaunchctl(LaunchdSupport.startArguments(uid: uid, plistPath: url.path))
        if boot.status != 0 {
            let kick = runLaunchctl(["kickstart", LaunchdSupport.serviceTarget(uid: uid)])
            if kick.status != 0 {
                throw LaunchdSupportError.commandFailed(boot.output.isEmpty ? kick.output : boot.output)
            }
        }
    }

    static func stop() throws {
        let result = runLaunchctl(LaunchdSupport.stopArguments(uid: uid))
        if result.status != 0 && !result.output.localizedCaseInsensitiveContains("No such process")
            && !result.output.localizedCaseInsensitiveContains("Could not find") {
            throw LaunchdSupportError.commandFailed(result.output.isEmpty ? "Failed to stop com.agent-bridge" : result.output)
        }
    }

    static func restart() throws {
        let url = plistURL()
        guard FileManager.default.fileExists(atPath: url.path) else {
            throw LaunchdSupportError.missingPlist(url.path)
        }
        let kick = runLaunchctl(LaunchdSupport.restartArguments(uid: uid))
        if kick.status != 0 {
            try start()
        }
    }

    private static func runLaunchctl(_ arguments: [String]) -> (status: Int32, output: String) {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/bin/launchctl")
        process.arguments = arguments
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        do {
            try process.run()
            process.waitUntilExit()
        } catch {
            return (1, error.localizedDescription)
        }
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        let output = String(data: data, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        return (process.terminationStatus, output)
    }
}
