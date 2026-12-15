// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "FlowTypeCore",
    platforms: [.macOS("15.0"), .iOS(.v16)],
    products: [.library(name: "FlowTypeCore", targets: ["FlowTypeCore"])],
    targets: [
        .target(name: "FlowTypeCore"),
        .executableTarget(name: "CoreChecks", dependencies: ["FlowTypeCore"], path: "Tests/FlowTypeCoreTests")
    ]
)
