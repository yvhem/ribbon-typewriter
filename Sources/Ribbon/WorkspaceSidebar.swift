import AppKit
import SwiftUI

struct WorkspaceSidebar: View {
    static let width: CGFloat = 206

    @ObservedObject var workspace: FolderWorkspace
    let session: WritingSession

    var body: some View {
        if let root = workspace.root {
            VStack(alignment: .leading, spacing: 0) {
                folderHeader(root)
                List {
                    ForEach(workspace.contents[root] ?? []) { item in
                        WorkspaceRow(workspace: workspace, item: item, session: session, depth: 0)
                    }
                }
                .listStyle(.plain)
                .scrollContentBackground(.hidden)

                Button {
                    workspace.today(in: session.documentWindow)
                } label: {
                    Label("Today’s Journal", systemImage: "calendar")
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .buttonStyle(.borderless)
                .padding(12)
            }
            .disabled(workspace.busy)
            .background(Color(nsColor: PaperTheme.ink).opacity(0.035))
            .accessibilityIdentifier("WorkspaceSidebar")
            .onAppear {
                if workspace.contents[root] == nil { workspace.refresh(reportErrors: false) }
            }
        }
    }

    private func folderHeader(_ root: URL) -> some View {
        HStack(spacing: 6) {
            Text(root.lastPathComponent)
                .font(.system(size: 12, weight: .semibold))
                .lineLimit(1)
                .help(root.path)
            Spacer(minLength: 2)
            if workspace.busy { ProgressView().controlSize(.mini) }
            Menu {
                Button("New Note…") { workspace.create(in: root, isFolder: false, tabHost: session.documentWindow) }
                Button("New Python File…") {
                    workspace.create(in: root, isFolder: false, tabHost: session.documentWindow, python: true)
                }
                Button("New Folder…") { workspace.create(in: root, isFolder: true) }
                Divider()
                Button("Refresh") { workspace.refresh() }
                Button("Change Folder…") { workspace.chooseFolder() }
                Button("Disconnect Folder") { workspace.disconnect() }
            } label: {
                Image(systemName: "ellipsis.circle")
            }
            .menuStyle(.borderlessButton)
            .fixedSize()
            .accessibilityLabel("Workspace Actions")
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 9)
    }
}

private struct WorkspaceRow: View {
    @ObservedObject var workspace: FolderWorkspace
    let item: WorkspaceItem
    let session: WritingSession
    let depth: Int

    var body: some View {
        Button {
            if item.isFolder {
                workspace.toggleFolder(item)
            } else {
                workspace.open(item, in: session.documentWindow)
            }
        } label: {
            HStack(spacing: 6) {
                if item.isFolder {
                    Image(systemName: workspace.expanded.contains(item.url) ? "chevron.down" : "chevron.right")
                        .font(.system(size: 8, weight: .semibold))
                        .frame(width: 9)
                } else {
                    Color.clear.frame(width: 9, height: 1)
                }
                Image(systemName: item.isFolder ? "folder" : "doc.text")
                    .foregroundStyle(Color(nsColor: PaperTheme.muted))
                Text(item.name).lineLimit(1)
            }
            .font(.system(size: 12))
            .padding(.leading, CGFloat(min(8, depth)) * 12)
            .frame(maxWidth: .infinity, minHeight: 22, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .listRowInsets(EdgeInsets(top: 0, leading: 8, bottom: 0, trailing: 8))
        .listRowBackground(session.document?.fileURL?.standardizedFileURL.path == item.url.standardizedFileURL.path
            ? Color(nsColor: PaperTheme.accent).opacity(0.17) : Color.clear)
        .help(item.name)
        .contextMenu {
            if item.isFolder {
                Button("New Note Here…") {
                    workspace.create(in: item.url, isFolder: false, tabHost: session.documentWindow)
                }
                Button("New Python File Here…") {
                    workspace.create(in: item.url, isFolder: false, tabHost: session.documentWindow, python: true)
                }
                Button("New Folder Here…") { workspace.create(in: item.url, isFolder: true) }
                Divider()
            } else {
                Button("Open") { workspace.open(item, in: session.documentWindow) }
                Divider()
            }
            Button("Rename…") { workspace.rename(item) }
            Button("Move to Folder…") { workspace.chooseMoveDestination(item) }
            Button("Move to Trash…", role: .destructive) { workspace.trash(item) }
        }

        if item.isFolder, workspace.expanded.contains(item.url) {
            ForEach(workspace.contents[item.url] ?? []) { child in
                WorkspaceRow(workspace: workspace, item: child, session: session, depth: depth + 1)
            }
        }
    }
}
