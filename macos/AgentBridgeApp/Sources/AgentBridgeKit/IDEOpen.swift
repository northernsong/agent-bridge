import Foundation

public enum IntelliJLocator {
    public static let appNames = [
        "IntelliJ IDEA",
        "IntelliJ IDEA CE",
        "IntelliJ IDEA Ultimate",
        "IntelliJ IDEA Community Edition",
        "IntelliJ IDEA Educational",
    ]

    public static let cliNames = ["idea", "idea-ultimate", "idea-ce"]

    public static func candidateAppPaths(home: String) -> [String] {
        var paths: [String] = []
        for name in appNames {
            paths.append("/Applications/\(name).app")
            paths.append("\(home)/Applications/\(name).app")
            paths.append("/Applications/JetBrains/\(name).app")
            paths.append("\(home)/Applications/JetBrains/\(name).app")
        }
        return paths
    }

    public static func toolboxSearchRoots(home: String) -> [String] {
        [
            "\(home)/Library/Application Support/JetBrains/Toolbox/apps",
            "/Applications/JetBrains Toolbox",
            "\(home)/Applications/JetBrains Toolbox",
        ]
    }

    public static func looksLikeIDEAApp(_ path: String) -> Bool {
        let name = URL(fileURLWithPath: path).deletingPathExtension().lastPathComponent.lowercased()
        return name.contains("intellij idea") || name == "idea"
    }
}
