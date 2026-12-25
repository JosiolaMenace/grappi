// Convertit icone.svg en dossier .iconset : swift icone.swift icone.svg Grappi.iconset
import AppKit

let args = CommandLine.arguments
guard let image = NSImage(contentsOfFile: args[1]) else { fatalError("SVG illisible") }
for size in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let px = size * scale
        let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: px, pixelsHigh: px,
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
            colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
        image.draw(in: NSRect(x: 0, y: 0, width: px, height: px))
        NSGraphicsContext.restoreGraphicsState()
        let suffix = scale == 2 ? "@2x" : ""
        let url = URL(fileURLWithPath: "\(args[2])/icon_\(size)x\(size)\(suffix).png")
        try! rep.representation(using: .png, properties: [:])!.write(to: url)
    }
}
