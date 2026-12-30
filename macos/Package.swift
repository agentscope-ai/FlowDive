// swift-tools-version: 5.10

import PackageDescription

let package = Package(
    name: "FlowDive",
    platforms: [.macOS(.v14)],
    targets: [
        .executableTarget(name: "FlowDive", path: "FlowDive"),
        .testTarget(name: "FlowDiveTests", dependencies: ["FlowDive"], path: "FlowDiveTests")
    ]
)
