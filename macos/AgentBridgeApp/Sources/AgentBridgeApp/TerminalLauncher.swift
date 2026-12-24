import AppKit
import Foundation
import AgentBridgeKit

enum TerminalLauncher {
    static func isInstalled(_ app: TerminalApp) -> Bool {
        if app == .terminal {
            return true
        }
        for identifier in app.bundleIdentifiers {
            if NSWorkspace.shared.urlForApplication(withBundleIdentifier: identifier) != nil {
                return true
            }
        }
        if firstExistingApp(TerminalLaunch.candidateAppPaths(for: app, home: NSHomeDirectory())) != nil {
            return true
        }
        for cli in app.cliNames where which(cli) != nil {
            return true
        }
        return false
    }

    static func resolvedApp() -> TerminalApp {
        let stored = UserDefaults.standard.string(forKey: TerminalLaunch.defaultsKey)
        return TerminalLaunch.resolvePreferred(stored: stored, isInstalled: isInstalled)
    }

    static func openDirectory(_ path: String) {
        execute(TerminalLaunch.openDirectoryPlan(app: resolvedApp(), path: path), request: .directory(path))
    }

    static func runCommand(_ command: String, cwd: String?) {
        execute(TerminalLaunch.runCommandPlan(app: resolvedApp(), command: command, cwd: cwd), request: .command(command, cwd: cwd))
    }

    static func firstExistingApp(_ paths: [String]) -> String? {
        paths.first { FileManager.default.fileExists(atPath: $0) }
    }

    static func which(_ name: String) -> String? {
        // PATH scan only. Spawning `/usr/bin/which` and calling waitUntilExit()
        // on the main thread crashes SwiftUI when the Settings picker opens.
        let path = ProcessInfo.processInfo.environment["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"
        for directory in path.split(separator: ":") where !directory.isEmpty {
            let candidate = (String(directory) as NSString).appendingPathComponent(name)
            if FileManager.default.isExecutableFile(atPath: candidate) {
                return candidate
            }
        }
        return nil
    }

    static func findToolboxIDEA() -> String? {
        let fm = FileManager.default
        for root in IntelliJLocator.toolboxSearchRoots(home: NSHomeDirectory()) {
            guard let enumerator = fm.enumerator(atPath: root) else { continue }
            while let relative = enumerator.nextObject() as? String {
                if relative.hasSuffix(".app"), IntelliJLocator.looksLikeIDEAApp(relative) {
                    return (root as NSString).appendingPathComponent(relative)
                }
                if relative.split(separator: "/").count > 6 {
                    enumerator.skipDescendants()
                }
            }
        }
        return nil
    }

    private enum LaunchRequest {
        case directory(String)
        case command(String, cwd: String?)
    }

    private static func execute(_ plan: TerminalLaunchPlan, request: LaunchRequest) {
        switch plan.kind {
        case .appleScript:
            if let script = plan.appleScript, runAppleScript(script) {
                return
            }
            if let executable = plan.executable, runProcess(executable, plan.arguments) {
                return
            }
        case .process:
            if let executable = plan.executable, runProcess(executable, plan.arguments) {
                return
            }
        case .openURL:
            // Only reached when the chosen terminal is Warp and Warp is installed
            // (resolvePreferred never picks an uninstalled app).
            if let url = plan.url, url.hasPrefix("warp://"), isInstalled(.warp) {
                openURL(url)
                return
            }
        case .warpLaunchConfig:
            if isInstalled(.warp), writeWarpConfig(plan), let url = plan.url, url.hasPrefix("warp://") {
                openURL(url)
                return
            }
        }
        // Last resort: built-in Terminal via LaunchServices, never another third-party app.
        openWithBuiltInTerminal(request)
    }

    private static func openWithBuiltInTerminal(_ request: LaunchRequest) {
        switch request {
        case .directory(let path):
            runProcess("/usr/bin/open", TerminalLaunch.terminalOpenDirectoryArguments(path: path))
        case .command(let command, let cwd):
            let file = FileManager.default.temporaryDirectory
                .appendingPathComponent(TerminalLaunch.commandScriptName())
            let contents = TerminalLaunch.commandScriptContents(command: command, cwd: cwd)
            do {
                try contents.write(to: file, atomically: true, encoding: .utf8)
                try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: file.path)
            } catch {
                if let cwd, !cwd.isEmpty {
                    runProcess("/usr/bin/open", TerminalLaunch.terminalOpenDirectoryArguments(path: cwd))
                }
                return
            }
            runProcess("/usr/bin/open", TerminalLaunch.terminalRunScriptArguments(scriptPath: file.path))
        }
    }

    @discardableResult
    private static func runAppleScript(_ source: String) -> Bool {
        var error: NSDictionary?
        NSAppleScript(source: source)?.executeAndReturnError(&error)
        return error == nil
    }

    /// Runs the process and waits for it (used for /usr/bin/open, which exits quickly).
    @discardableResult
    private static func runProcess(_ executable: String, _ arguments: [String]) -> Bool {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: executable)
        process.arguments = arguments
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        do {
            try process.run()
        } catch {
            return false
        }
        process.waitUntilExit()
        return process.terminationStatus == 0
    }

    private static func openURL(_ raw: String) {
        guard let url = URL(string: raw) else { return }
        NSWorkspace.shared.open(url)
    }

    private static func writeWarpConfig(_ plan: TerminalLaunchPlan) -> Bool {
        guard let yaml = plan.warpConfigYAML, let name = plan.warpConfigName else { return false }
        let directory = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent(".warp/launch_configurations", isDirectory: true)
        do {
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
            let file = directory.appendingPathComponent("agent-bridge-attach.yaml")
            try yaml.write(to: file, atomically: true, encoding: .utf8)
            _ = name
            return true
        } catch {
            return false
        }
    }
}
