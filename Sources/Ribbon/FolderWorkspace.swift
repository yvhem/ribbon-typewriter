import AppKit
import SwiftUI

struct WorkspaceItem: Identifiable {
    let url: URL
    let isFolder: Bool
    var id: URL { url }
    var name: String { url.lastPathComponent }
}

@MainActor
final class FolderWorkspace: ObservableObject {
    static let shared = FolderWorkspace()
    private static let folderKey = "workspaceFolder"
    private static let documentExtensions = ["md", "markdown", "mdown", "py"]

    @Published private(set) var root: URL?
    @Published private(set) var contents: [URL: [WorkspaceItem]] = [:]
    @Published private(set) var expanded: Set<URL> = []
    @Published private(set) var busy = false

    private init() {
        if let url = UserDefaults.standard.url(forKey: Self.folderKey) {
            root = url.resolvingSymlinksInPath().standardizedFileURL
        }
    }

    func chooseFolder() {
        guard !busy else { return }
        let panel = NSOpenPanel()
        panel.title = "Choose a Ribbon Folder"
        panel.prompt = "Connect"
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.directoryURL = root
        guard panel.runModal() == .OK, let url = panel.url else { return }
        root = url.resolvingSymlinksInPath().standardizedFileURL
        UserDefaults.standard.set(root, forKey: Self.folderKey)
        expanded.removeAll()
        refresh()
    }

    func disconnect() {
        guard !busy else { return }
        root = nil
        contents = [:]
        expanded.removeAll()
        UserDefaults.standard.removeObject(forKey: Self.folderKey)
    }

    func refresh(reportErrors: Bool = true) {
        guard let root else { return }
        do {
            var next = [root: try children(at: root)]
            var remaining = Array(next[root] ?? [])
            var validExpanded: Set<URL> = []
            while let entry = remaining.popLast() {
                guard entry.isFolder, expanded.contains(entry.url) else { continue }
                validExpanded.insert(entry.url)
                let entries = (try? children(at: entry.url)) ?? []
                next[entry.url] = entries
                remaining.append(contentsOf: entries)
            }
            contents = next
            expanded = validExpanded
        } catch {
            contents = [:]
            if reportErrors { NSApp.presentError(error) }
        }
    }

    func toggleFolder(_ item: WorkspaceItem) {
        if expanded.contains(item.url) {
            expanded.remove(item.url)
        } else {
            perform {
                contents[item.url] = try children(at: item.url)
                expanded.insert(item.url)
            }
        }
    }

    func open(_ item: WorkspaceItem, in host: NSWindow?) {
        perform {
            try check(item.url)
            if Self.documentExtensions.contains(item.url.pathExtension.lowercased()) {
                openNote(item.url, in: host)
            } else {
                NSWorkspace.shared.open(item.url)
            }
        }
    }

    func create(in folder: URL, isFolder: Bool, tabHost: NSWindow? = nil, python: Bool = false) {
        let title = isFolder ? "New Folder" : python ? "New Python File" : "New Note"
        let defaultExtension = python ? "py" : "md"
        let suggestedName = isFolder ? "Untitled Folder" : "Untitled.\(defaultExtension)"
        guard !busy, let name = askName(title: title, value: suggestedName) else { return }
        perform {
            try check(folder)
            var filename = try validName(name)
            if !isFolder && !Self.documentExtensions.contains(URL(fileURLWithPath: filename).pathExtension.lowercased()) {
                filename += ".\(defaultExtension)"
            }
            let target = folder.appendingPathComponent(filename, isDirectory: isFolder)
            if isFolder {
                try FileManager.default.createDirectory(at: target, withIntermediateDirectories: false)
            } else {
                try Data().write(to: target, options: .withoutOverwriting)
            }
            if folder != root { expanded.insert(folder) }
            refresh()
            if !isFolder { openNote(target, in: tabHost) }
        }
    }

    func rename(_ item: WorkspaceItem) {
        guard let name = askName(title: "Rename", value: item.name) else { return }
        perform {
            let filename = try validName(name)
            let target = item.url.deletingLastPathComponent().appendingPathComponent(filename, isDirectory: item.isFolder)
            move(item, to: target)
        }
    }

    func chooseMoveDestination(_ item: WorkspaceItem) {
        guard let root, !busy else { return }
        let panel = NSOpenPanel()
        panel.title = "Move within \(root.lastPathComponent)"
        panel.prompt = "Move Here"
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.directoryURL = item.url.deletingLastPathComponent()
        guard panel.runModal() == .OK, let folder = panel.url else { return }
        move(item, to: folder.appendingPathComponent(item.name, isDirectory: item.isFolder))
    }

    private func move(_ item: WorkspaceItem, to target: URL) {
        guard !busy, item.url.path != target.path else { return }
        perform {
            try check(item.url)
            let folder = target.deletingLastPathComponent()
            try check(folder)
            guard !Self.contains(folder, in: item.url) else {
                throw WorkspaceError("Choose a destination outside the folder you’re moving.")
            }
            busy = true
            DispatchQueue.global(qos: .userInitiated).async {
                let coordinator = NSFileCoordinator()
                var coordinationError: NSError?
                var moveError: Error?
                coordinator.coordinate(writingItemAt: item.url, options: .forMoving,
                                       writingItemAt: target, options: [], error: &coordinationError) { source, destination in
                    do {
                        coordinator.item(at: source, willMoveTo: destination)
                        try FileManager.default.moveItem(at: source, to: destination)
                        coordinator.item(at: source, didMoveTo: destination)
                    } catch {
                        coordinator.item(at: source, didMoveTo: source)
                        moveError = error
                    }
                }
                let failure = coordinationError as Error? ?? moveError
                DispatchQueue.main.async {
                    self.busy = false
                    if let failure {
                        NSApp.presentError(failure)
                    } else {
                        if folder != self.root { self.expanded.insert(folder) }
                        self.refresh()
                    }
                }
            }
        }
    }

    func trash(_ item: WorkspaceItem) {
        guard !busy else { return }
        let alert = NSAlert()
        alert.messageText = "Move “\(item.name)” to Trash?"
        alert.informativeText = "You can restore it from Trash."
        alert.addButton(withTitle: "Move to Trash").hasDestructiveAction = true
        alert.addButton(withTitle: "Cancel").keyEquivalent = "\u{1b}"
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        perform {
            try check(item.url)
            let openDocuments = NSDocumentController.shared.documents.filter { document in
                document.fileURL.map { Self.contains($0, in: item.url) } ?? false
            }
            guard !openDocuments.contains(where: \.isDocumentEdited) else {
                throw WorkspaceError("Save the open changes before moving this item to Trash.")
            }
            for document in openDocuments { document.close() }
            try FileManager.default.trashItem(at: item.url, resultingItemURL: nil)
            refresh()
        }
    }

    func today(in host: NSWindow?) {
        if root == nil { chooseFolder() }
        guard let root, !busy else { return }
        perform {
            try check(root)
            let folder = root.appendingPathComponent("Journal", isDirectory: true)
            try check(folder)
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            let date = Date()
            let stamp = DateFormatter()
            stamp.locale = Locale(identifier: "en_US_POSIX")
            stamp.calendar = Calendar(identifier: .gregorian)
            stamp.dateFormat = "yyyy-MM-dd"
            let note = folder.appendingPathComponent(stamp.string(from: date) + ".md")
            try check(note)
            let title = date.formatted(.dateTime.weekday(.wide).month(.wide).day().year())
            let template = "# \(title)\n\n## What’s on my mind?\n\n\n## What happened today?\n\n\n## What do I want to carry forward?\n\n"
            do {
                try Data(template.utf8).write(to: note, options: .withoutOverwriting)
            } catch let error as CocoaError where error.code == .fileWriteFileExists {
                guard try note.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile == true else { throw error }
            }
            expanded.insert(folder)
            refresh()
            openNote(note, in: host)
        }
    }

    private func openNote(_ url: URL, in host: NSWindow?) {
        NSDocumentController.shared.openDocument(withContentsOf: url, display: false) { [weak host] document, _, error in
            if let error {
                NSApp.presentError(error)
            } else if let note = document as? RibbonDocument {
                note.showInTabs(of: host)
            }
        }
    }

    private func children(at folder: URL) throws -> [WorkspaceItem] {
        try check(folder)
        let keys: Set<URLResourceKey> = [.isDirectoryKey, .isSymbolicLinkKey, .isPackageKey, .isRegularFileKey]
        return try FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: Array(keys),
                                                            options: .skipsHiddenFiles)
            .compactMap { url -> WorkspaceItem? in
                let flags = try? url.resourceValues(forKeys: keys)
                guard flags?.isSymbolicLink == false,
                      flags?.isDirectory == true || flags?.isRegularFile == true else { return nil }
                return WorkspaceItem(url: url, isFolder: flags?.isDirectory == true && flags?.isPackage != true)
            }
            .sorted { left, right in
                if left.isFolder != right.isFolder { return left.isFolder }
                return left.name.localizedStandardCompare(right.name) == .orderedAscending
            }
    }

    private func check(_ url: URL) throws {
        guard let root, Self.contains(url, in: root),
              url.resolvingSymlinksInPath().standardizedFileURL.path == url.standardizedFileURL.path else {
            throw WorkspaceError("Choose a location inside the connected folder.")
        }
    }

    private static func contains(_ child: URL, in parent: URL) -> Bool {
        child.standardizedFileURL.pathComponents.starts(with: parent.standardizedFileURL.pathComponents)
    }

    private func validName(_ name: String) throws -> String {
        let trimmed = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, !trimmed.hasPrefix("."), !trimmed.contains("/"), !trimmed.contains(":"),
              !trimmed.unicodeScalars.contains(where: { CharacterSet.controlCharacters.contains($0) }) else {
            throw WorkspaceError("Enter a name without slashes, colons, or a leading period.")
        }
        return trimmed
    }

    private func askName(title: String, value: String) -> String? {
        guard !busy else { return nil }
        let alert = NSAlert()
        alert.messageText = title
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 280, height: 24))
        field.stringValue = value
        field.setAccessibilityLabel("Name")
        alert.accessoryView = field
        alert.addButton(withTitle: title == "Rename" ? "Rename" : "Create")
        alert.addButton(withTitle: "Cancel").keyEquivalent = "\u{1b}"
        alert.window.initialFirstResponder = field
        return alert.runModal() == .alertFirstButtonReturn ? field.stringValue : nil
    }

    private func perform(_ action: () throws -> Void) {
        do { try action() } catch { NSApp.presentError(error) }
    }
}

private struct WorkspaceError: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}
