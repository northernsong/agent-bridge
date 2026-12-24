// swift-tools-version: 5.9
import PackageDescription

var products: [Product] = [
    .library(name: "AgentBridgeKit", targets: ["AgentBridgeKit"]),
]
var targets: [Target] = [
    .target(
        name: "AgentBridgeKit",
        path: "Sources/AgentBridgeKit"
    ),
    .testTarget(
        name: "AgentBridgeAppTests",
        dependencies: ["AgentBridgeKit"],
        path: "Tests/AgentBridgeAppTests"
    ),
]

#if !os(Linux)
products.insert(.executable(name: "AgentBridgeApp", targets: ["AgentBridgeApp"]), at: 0)
targets.insert(
    .executableTarget(
        name: "AgentBridgeApp",
        dependencies: ["AgentBridgeKit"],
        path: "Sources/AgentBridgeApp"
    ),
    at: 1
)
#endif

let package = Package(
    name: "AgentBridgeApp",
    platforms: [
        .macOS(.v14)
    ],
    products: products,
    targets: targets
)
