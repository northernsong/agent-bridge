import Foundation

public enum TerminalApp: String, CaseIterable, Identifiable, Sendable {
    case terminal
    case ghostty
    case iterm
    case warp
    case wezterm
    case kitty
    case alacritty

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .terminal: return "Terminal"
        case .ghostty: return "Ghostty"
        case .iterm: return "iTerm2"
        case .warp: return "Warp"
        case .wezterm: return "WezTerm"
        case .kitty: return "Kitty"
        case .alacritty: return "Alacritty"
        }
    }

    public var bundleIdentifiers: [String] {
        switch self {
        case .terminal: return ["com.apple.Terminal"]
        case .ghostty: return ["com.mitchellh.ghostty"]
        case .iterm: return ["com.googlecode.iterm2"]
        case .warp: return ["dev.warp.Warp-Stable", "dev.warp.Warp"]
        case .wezterm: return ["com.github.wez.wezterm"]
        case .kitty: return ["net.kovidgoyal.kitty"]
        case .alacritty: return ["org.alacritty", "io.alacritty"]
        }
    }

    public var appNames: [String] {
        switch self {
        case .terminal: return ["Terminal"]
        case .ghostty: return ["Ghostty"]
        case .iterm: return ["iTerm", "iTerm2"]
        case .warp: return ["Warp"]
        case .wezterm: return ["WezTerm"]
        case .kitty: return ["kitty", "Kitty"]
        case .alacritty: return ["Alacritty"]
        }
    }

    public var cliNames: [String] {
        switch self {
        case .terminal: return []
        case .ghostty: return ["ghostty"]
        case .iterm: return []
        case .warp: return []
        case .wezterm: return ["wezterm"]
        case .kitty: return ["kitty"]
        case .alacritty: return ["alacritty"]
        }
    }

    public static func parse(_ raw: String?) -> TerminalApp {
        guard let raw, let value = TerminalApp(rawValue: raw) else { return .terminal }
        return value
    }
}

public struct TerminalLaunchPlan: Equatable, Sendable {
    public enum Kind: String, Equatable, Sendable {
        case appleScript
        case process
        case warpLaunchConfig
        case openURL
    }

    public var kind: Kind
    public var appleScript: String?
    public var executable: String?
    public var arguments: [String]
    public var url: String?
    public var warpConfigName: String?
    public var warpConfigYAML: String?
    public var summary: String

    public init(
        kind: Kind,
        appleScript: String? = nil,
        executable: String? = nil,
        arguments: [String] = [],
        url: String? = nil,
        warpConfigName: String? = nil,
        warpConfigYAML: String? = nil,
        summary: String
    ) {
        self.kind = kind
        self.appleScript = appleScript
        self.executable = executable
        self.arguments = arguments
        self.url = url
        self.warpConfigName = warpConfigName
        self.warpConfigYAML = warpConfigYAML
        self.summary = summary
    }
}

public enum TerminalLaunch {
    public static let defaultsKey = "preferredTerminal"

    /// Order used when the user has not chosen a terminal, or the chosen one was uninstalled.
    public static let fallbackOrder: [TerminalApp] = [.ghostty, .iterm, .terminal]

    public static func resolvePreferred(
        stored: String?,
        isInstalled: (TerminalApp) -> Bool
    ) -> TerminalApp {
        if let stored, let preferred = TerminalApp(rawValue: stored) {
            if preferred == .terminal || isInstalled(preferred) {
                return preferred
            }
        }
        // Nothing chosen yet, or the stored choice is gone: Ghostty → iTerm2 → Terminal.
        for app in fallbackOrder where app == .terminal || isInstalled(app) {
            return app
        }
        return TerminalApp.allCases.first(where: isInstalled) ?? .terminal
    }

    public static func candidateAppPaths(for app: TerminalApp, home: String) -> [String] {
        var paths: [String] = []
        for name in app.appNames {
            paths.append("/Applications/\(name).app")
            paths.append("\(home)/Applications/\(name).app")
        }
        if app == .iterm {
            paths.append("/Applications/iTerm.app")
            paths.append("\(home)/Applications/iTerm.app")
        }
        return paths
    }

    public static func shellQuote(_ value: String) -> String {
        "'" + value.replacingOccurrences(of: "'", with: "'\\''") + "'"
    }

    public static func appleScriptEscape(_ value: String) -> String {
        value
            .replacingOccurrences(of: "\\", with: "\\\\")
            .replacingOccurrences(of: "\"", with: "\\\"")
    }

    public static func directoryCommand(path: String) -> String {
        "cd \(shellQuote(path))"
    }

    public static func openDirectoryPlan(app: TerminalApp, path: String) -> TerminalLaunchPlan {
        switch app {
        case .terminal:
            let escaped = appleScriptEscape(directoryCommand(path: path))
            return TerminalLaunchPlan(
                kind: .appleScript,
                appleScript: """
                tell application "Terminal"
                  activate
                  do script "\(escaped)"
                end tell
                """,
                summary: "Terminal cd \(path)"
            )
        case .iterm:
            let escaped = appleScriptEscape(directoryCommand(path: path))
            return TerminalLaunchPlan(
                kind: .appleScript,
                appleScript: """
                tell application "iTerm"
                  activate
                  set newWindow to (create window with default profile)
                  tell current session of newWindow
                    write text "\(escaped)"
                  end tell
                end tell
                """,
                summary: "iTerm2 cd \(path)"
            )
        case .ghostty:
            // LaunchServices launch: no AppleScript / Automation permission involved.
            return TerminalLaunchPlan(
                kind: .process,
                executable: "/usr/bin/open",
                arguments: ["-na", "Ghostty.app", "--args", "--working-directory=\(path)"],
                summary: "Ghostty \(path)"
            )
        case .warp:
            let encoded = path.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? path
            return TerminalLaunchPlan(
                kind: .openURL,
                url: "warp://action/new_window?path=\(encoded)",
                summary: "Warp \(path)"
            )
        case .wezterm:
            return TerminalLaunchPlan(
                kind: .process,
                executable: "/usr/bin/open",
                arguments: ["-na", "WezTerm.app", "--args", "start", "--cwd", path],
                summary: "WezTerm \(path)"
            )
        case .kitty:
            return TerminalLaunchPlan(
                kind: .process,
                executable: "/usr/bin/open",
                arguments: ["-na", "kitty.app", "--args", "--directory", path],
                summary: "Kitty \(path)"
            )
        case .alacritty:
            return TerminalLaunchPlan(
                kind: .process,
                executable: "/usr/bin/open",
                arguments: ["-na", "Alacritty.app", "--args", "--working-directory", path],
                summary: "Alacritty \(path)"
            )
        }
    }

    public static func runCommandPlan(app: TerminalApp, command: String, cwd: String?) -> TerminalLaunchPlan {
        let trimmed = command.trimmingCharacters(in: .whitespacesAndNewlines)
        switch app {
        case .terminal:
            let escaped = appleScriptEscape(trimmed)
            return TerminalLaunchPlan(
                kind: .appleScript,
                appleScript: """
                tell application "Terminal"
                  activate
                  do script "\(escaped)"
                end tell
                """,
                summary: "Terminal run \(trimmed)"
            )
        case .iterm:
            let escaped = appleScriptEscape(trimmed)
            return TerminalLaunchPlan(
                kind: .appleScript,
                appleScript: """
                tell application "iTerm"
                  activate
                  set newWindow to (create window with default profile)
                  tell current session of newWindow
                    write text "\(escaped)"
                  end tell
                end tell
                """,
                summary: "iTerm2 run \(trimmed)"
            )
        case .ghostty:
            var args = ["-na", "Ghostty.app", "--args"]
            if let cwd, !cwd.isEmpty {
                args.append("--working-directory=\(cwd)")
            }
            // On macOS, open --args ... -e ... is ignored by Ghostty; --initial-command= is honored.
            args.append("--initial-command=/bin/zsh -lc \(shellQuote(trimmed))")
            return TerminalLaunchPlan(
                kind: .process,
                executable: "/usr/bin/open",
                arguments: args,
                summary: "Ghostty run \(trimmed)"
            )
        case .warp:
            let name = "Agent Bridge Attach"
            let yaml = warpLaunchYAML(name: name, command: trimmed, cwd: cwd)
            let encoded = name.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? name
            return TerminalLaunchPlan(
                kind: .warpLaunchConfig,
                url: "warp://launch/\(encoded)",
                warpConfigName: name,
                warpConfigYAML: yaml,
                summary: "Warp run \(trimmed)"
            )
        case .wezterm:
            var args = ["-na", "WezTerm.app", "--args", "start"]
            if let cwd, !cwd.isEmpty {
                args += ["--cwd", cwd]
            }
            args += ["--", "/bin/zsh", "-lc", trimmed]
            return TerminalLaunchPlan(
                kind: .process,
                executable: "/usr/bin/open",
                arguments: args,
                summary: "WezTerm run \(trimmed)"
            )
        case .kitty:
            var args = ["-na", "kitty.app", "--args"]
            if let cwd, !cwd.isEmpty {
                args += ["--directory", cwd]
            }
            args += ["/bin/zsh", "-lc", trimmed]
            return TerminalLaunchPlan(
                kind: .process,
                executable: "/usr/bin/open",
                arguments: args,
                summary: "Kitty run \(trimmed)"
            )
        case .alacritty:
            var args = ["-na", "Alacritty.app", "--args"]
            if let cwd, !cwd.isEmpty {
                args += ["--working-directory", cwd]
            }
            args += ["-e", "/bin/zsh", "-lc", trimmed]
            return TerminalLaunchPlan(
                kind: .process,
                executable: "/usr/bin/open",
                arguments: args,
                summary: "Alacritty run \(trimmed)"
            )
        }
    }

    public static func warpLaunchYAML(name: String, command: String, cwd: String?) -> String {
        let directory = (cwd?.isEmpty == false) ? cwd! : NSHomeDirectory()
        let quotedCommand = command.replacingOccurrences(of: "\"", with: "\\\"")
        return """
        ---
        name: \(name)
        windows:
          - tabs:
              - title: Agent Bridge
                layout:
                  cwd: \(directory)
                  commands:
                    - exec: "\(quotedCommand)"
        """
    }

    // MARK: - Built-in Terminal fallback (no Automation permission needed)

    /// `open -a Terminal <dir>` opens a new Terminal window at the directory.
    public static func terminalOpenDirectoryArguments(path: String) -> [String] {
        ["-a", "Terminal", path.isEmpty ? NSHomeDirectory() : path]
    }

    /// `open -a Terminal <file.command>` runs an executable .command script in Terminal.
    public static func terminalRunScriptArguments(scriptPath: String) -> [String] {
        ["-a", "Terminal", scriptPath]
    }

    public static func commandScriptName(unique: String = UUID().uuidString) -> String {
        "agent-bridge-term-\(unique).command"
    }

    /// Contents of the temporary .command script: cd to cwd, run the command, then keep an interactive shell.
    public static func commandScriptContents(command: String, cwd: String?) -> String {
        var lines = [
            "#!/bin/zsh",
            "# Generated by Agent Bridge. Safe to delete.",
        ]
        if let cwd, !cwd.isEmpty {
            lines.append("cd \(shellQuote(cwd)) || true")
        }
        lines.append(command.trimmingCharacters(in: .whitespacesAndNewlines))
        lines.append("exec /bin/zsh -l")
        return lines.joined(separator: "\n") + "\n"
    }
}
