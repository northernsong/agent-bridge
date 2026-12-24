#!/usr/bin/env swift
import AppKit
import Foundation

// Fallback icon renderer used by build-app.sh when rsvg-convert and magick are unavailable.
// Renders Resources/AppIcon.svg with AppKit (macOS 13+ can decode SVG).
let output = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "AppIcon.png"
let size = CommandLine.arguments.count > 2 ? Int(Double(CommandLine.arguments[2]) ?? 1024) : 1024

let scriptDir = URL(fileURLWithPath: CommandLine.arguments[0]).deletingLastPathComponent()
let svgURL = CommandLine.arguments.count > 3
    ? URL(fileURLWithPath: CommandLine.arguments[3])
    : scriptDir.appendingPathComponent("../AgentBridgeApp/Resources/AppIcon.svg").standardized

guard let svg = NSImage(contentsOf: svgURL) else {
    fputs("failed to load SVG icon: \(svgURL.path)\n", stderr)
    exit(1)
}

guard let rep = NSBitmapImageRep(
    bitmapDataPlanes: nil, pixelsWide: size, pixelsHigh: size,
    bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
    colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0
) else {
    fputs("failed to create bitmap\n", stderr)
    exit(1)
}
rep.size = NSSize(width: size, height: size)

NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
NSGraphicsContext.current?.imageInterpolation = .high
svg.draw(in: NSRect(x: 0, y: 0, width: size, height: size),
         from: .zero, operation: .copy, fraction: 1.0)
NSGraphicsContext.restoreGraphicsState()

guard let png = rep.representation(using: .png, properties: [:]) else {
    fputs("failed to render icon\n", stderr)
    exit(1)
}
try png.write(to: URL(fileURLWithPath: output))
