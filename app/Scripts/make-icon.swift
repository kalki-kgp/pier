// Cuts Assets/icon-art.png (a pier post and a charging cable that spell a P) into the Mac tile, writes
// Assets/AppIcon.icns, and the website's copies in ../site/public.
// Usage: swift Scripts/make-icon.swift   (run from app/)
import AppKit
import SwiftUI

let canvas: CGFloat = 1024
let art = NSImage(contentsOfFile: "Assets/icon-art.png")!

/// tile: the side of the tile on a 1024 canvas. 824 is Apple's, 1024 fills the picture. square: no round corners.
func render(_ px: Int, tile: CGFloat = 824, square: Bool = false) -> Data {
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: px, pixelsHigh: px, bitsPerSample: 8,
                               samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                               colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    let cg = NSGraphicsContext.current!.cgContext
    cg.interpolationQuality = .high
    cg.scaleBy(x: CGFloat(px) / canvas, y: CGFloat(px) / canvas)
    let rect = CGRect(x: (canvas - tile) / 2, y: (canvas - tile) / 2, width: tile, height: tile)
    let shape = Path(roundedRect: rect, cornerRadius: square ? 0 : tile * 0.225, style: .continuous).cgPath
    cg.addPath(shape)
    cg.clip()
    art.draw(in: rect)
    if !square {  // a thin light edge, so the dark tile doesn't sink into a dark Dock
        cg.addPath(shape)
        cg.setStrokeColor(NSColor.white.withAlphaComponent(0.16).cgColor)
        cg.setLineWidth(6)
        cg.strokePath()
    }
    NSGraphicsContext.restoreGraphicsState()
    return rep.representation(using: .png, properties: [:])!
}

let fm = FileManager.default
let iconset = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("AppIcon.iconset")
try? fm.removeItem(at: iconset)
try! fm.createDirectory(at: iconset, withIntermediateDirectories: true)
for base in [16, 32, 128, 256, 512] {
    try! render(base).write(to: iconset.appendingPathComponent("icon_\(base)x\(base).png"))
    try! render(base * 2).write(to: iconset.appendingPathComponent("icon_\(base)x\(base)@2x.png"))
}
let p = Process()
p.executableURL = URL(fileURLWithPath: "/usr/bin/iconutil")
p.arguments = ["-c", "icns", iconset.path, "-o", "Assets/AppIcon.icns"]
try! p.run()
p.waitUntilExit()
try! render(1024).write(to: URL(fileURLWithPath: "Assets/AppIcon.png"))
let site = URL(fileURLWithPath: "../site/public")
try! render(256, tile: 1024).write(to: site.appendingPathComponent("icon-256.png"))
try! render(64, tile: 1024).write(to: site.appendingPathComponent("favicon-64.png"))
try! render(180, tile: 1024, square: true).write(to: site.appendingPathComponent("apple-touch-icon.png"))
print("Assets/AppIcon.icns and the website's icons")
