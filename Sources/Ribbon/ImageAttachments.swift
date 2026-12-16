import AppKit
import ImageIO
import UniformTypeIdentifiers
import WebKit

enum ImageAttachments {
    static let scheme = "ribbon-image"
    private static let folderName = "attachments"

    static func pastedPNG(from pasteboard: NSPasteboard) -> Data? {
        if let png = pasteboard.data(forType: .png) { return png }
        let bitmap: NSBitmapImageRep?
        if let tiff = pasteboard.data(forType: .tiff) {
            bitmap = NSBitmapImageRep(data: tiff)
        } else {
            let options: [NSPasteboard.ReadingOptionKey: Any] = [
                .urlReadingFileURLsOnly: true,
                .urlReadingContentsConformToTypes: [UTType.image.identifier]
            ]
            guard let urls = pasteboard.readObjects(forClasses: [NSURL.self], options: options) as? [URL],
                  urls.count == 1,
                  let source = CGImageSourceCreateWithURL(urls[0] as CFURL, nil),
                  let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else { return nil }
            bitmap = NSBitmapImageRep(cgImage: image)
        }
        return bitmap?.representation(using: .png, properties: [:])
    }

    static func store(_ png: Data, beside document: URL) throws -> String {
        let directory = folder(beside: document)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        try validateFolder(directory)
        let name = "image-\(UUID().uuidString.lowercased()).png"
        try png.write(to: directory.appendingPathComponent(name), options: .withoutOverwriting)
        return "![Pasted image](\(folderName)/\(name))"
    }

    private static func folder(beside document: URL) -> URL {
        document.deletingLastPathComponent().appendingPathComponent(folderName, isDirectory: true)
    }

    private static func validateFolder(_ directory: URL) throws {
        let flags = try directory.resourceValues(forKeys: [.isDirectoryKey, .isSymbolicLinkKey])
        guard flags.isDirectory == true, flags.isSymbolicLink == false else {
            throw CocoaError(.fileReadNoPermission, userInfo: [NSURLErrorKey: directory])
        }
    }

    static func load(_ request: URL, beside document: URL) throws -> (data: Data, mimeType: String) {
        let name = request.lastPathComponent
        guard request.host == "attachment", request.pathComponents.count == 2,
              !name.hasPrefix("."), !name.contains("/"), !name.contains("\\"),
              let type = UTType(filenameExtension: (name as NSString).pathExtension),
              [.png, .jpeg, .gif, .webP].contains(type),
              let mimeType = type.preferredMIMEType else {
            throw CocoaError(.fileReadNoPermission)
        }
        let directory = folder(beside: document)
        try validateFolder(directory)
        let file = directory.appendingPathComponent(name)
        let flags = try file.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey])
        guard flags.isRegularFile == true, flags.isSymbolicLink == false else {
            throw CocoaError(.fileReadNoPermission)
        }
        return (try Data(contentsOf: file, options: .mappedIfSafe), mimeType)
    }
}

@MainActor
final class AttachmentSchemeHandler: NSObject, WKURLSchemeHandler {
    private weak var document: RibbonDocument?

    init(document: RibbonDocument?) { self.document = document }

    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        guard let request = task.request.url, let note = document?.fileURL else {
            task.didFailWithError(CocoaError(.fileNoSuchFile))
            return
        }
        do {
            let image = try ImageAttachments.load(request, beside: note)
            task.didReceive(URLResponse(url: request, mimeType: image.mimeType,
                                        expectedContentLength: image.data.count, textEncodingName: nil))
            task.didReceive(image.data)
            task.didFinish()
        } catch {
            task.didFailWithError(error)
        }
    }

    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {}
}
