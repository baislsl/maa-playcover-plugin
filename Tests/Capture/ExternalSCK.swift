// Standalone measurement peer. Only captures the named game window with
// existing screen recording permission. Connects to the local test runner.
import AppKit
import ScreenCaptureKit
import CoreVideo

@main
struct ExternalSCK {
    @MainActor static func main() async throws {
        _ = NSApplication.shared
        guard CGPreflightScreenCaptureAccess() else { print("No screen capture permission"); return }
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        guard let window = content.windows.first(where: {
            $0.owningApplication?.processID == Int32(CommandLine.arguments[1]) &&
            $0.owningApplication?.bundleIdentifier == "com.hypergryph.endfield" &&
            $0.title?.contains("localhost:1717") == true
        }) else { print("Endfield window missing"); return }

        let filter = SCContentFilter(desktopIndependentWindow: window)
        let info = SCShareableContent.info(for: filter)
        let size = info.contentRect.size
        let scale = CGFloat(info.pointPixelScale)
        let width = 1280, height = 720
        let h = size.width * CGFloat(height) / CGFloat(width)
        guard h <= size.height else { return }
        let config = SCStreamConfiguration()
        config.sourceRect = CGRect(x: 0, y: size.height - h, width: size.width, height: h)
        config.width = Int(ceil(size.width * scale))
        config.height = Int(ceil(h * scale))
        config.pixelFormat = kCVPixelFormatType_32BGRA
        config.colorSpaceName = CGColorSpace.sRGB
        config.showsCursor = false
        config.shouldBeOpaque = true
        config.ignoreShadowsSingleWindow = true
        config.ignoreGlobalClipSingleWindow = true
        config.captureResolution = .best

        var address = sockaddr_in()
        address.sin_family = sa_family_t(AF_INET)
        address.sin_port = UInt16(CommandLine.arguments[2])!.bigEndian
        address.sin_addr.s_addr = inet_addr("127.0.0.1")
        let fd = socket(AF_INET, SOCK_STREAM, 0)
        let length = socklen_t(MemoryLayout<sockaddr_in>.size)
        let result = withUnsafePointer(to: &address) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { connect(fd, $0, length) }
        }
        guard result == 0 else { return }
        let handle = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
        let bytes = 4 * width * height
        var count = UInt32(bytes).bigEndian
        let header = Data(bytes: &count, count: 4)
        let expected = Data([0, 4]) + Data("EXTS".utf8)
        var reportedError = false
        while true {
            var request = Data()
            while request.count < expected.count {
                let chunk = handle.readData(ofLength: expected.count - request.count)
                if chunk.isEmpty { return }
                request.append(chunk)
            }
            guard request == expected else { return }
            let image: CGImage
            do {
                image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: config)
            } catch {
                if !reportedError { print(error); reportedError = true }
                try handle.write(contentsOf: Data(count: 4))
                continue
            }
            let data = autoreleasepool {
                let ctx = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                                    bytesPerRow: width * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                    bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
                ctx.draw(image, in: CGRect(x: 0, y: 0, width: width, height: height))
                return withExtendedLifetime(ctx) {
                    header + Data(bytesNoCopy: ctx.data!, count: bytes, deallocator: .none)
                }
            }
            try handle.write(contentsOf: data)
        }
    }
}
