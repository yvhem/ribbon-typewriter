# Ribbon for Ubuntu

Install the `.deb` from its download directory, then open Ribbon from the application launcher or run `ribbon` in a terminal.

```sh
sudo apt install ./ribbon_1.4.1-1_all.deb
```

The package targets Ubuntu 26.04 LTS. It also uses dependencies available on Ubuntu 24.04 LTS and updated Ubuntu 22.04 LTS. Install updates first on an older Ubuntu installation so APT can resolve the WebKit dependency. The package is architecture-independent and uses Ubuntu's native system libraries.

## Editing

- Use the folder icon in the sidebar to connect a workspace. The workspace menu creates notes, Python files, and folders. Right-click a file or folder to rename it, move it, or send it to Trash.
- **Source**, **Live**, **Split**, and **Preview** use the shared Markdown and LaTeX editor. The first paste of an image into an untitled note prompts you to save. Keep the `attachments` folder beside a note when moving it.
- Python files have syntax highlighting, line numbers, and optional Vim bindings. **Typing sounds** offers the same recordings as on macOS, with a volume slider and sound sample button.
- Named documents autosave after edits. Use **Ctrl+S** to name and save an untitled draft. Markdown and Python files use UTF-8.

| Action | Shortcut |
| --- | --- |
| New tab / Open / Save / Close tab | Ctrl+T / Ctrl+O / Ctrl+S / Ctrl+W |
| Save a copy | Ctrl+Shift+S |
| Next / Previous tab | Ctrl+Tab / Ctrl+Shift+Tab |
| Editor / Split / Preview | Ctrl+1 / Ctrl+2 / Ctrl+3 |
| Live / Source | Ctrl+4 / Ctrl+Alt+4 |
| Sidebar / Today's Journal | Ctrl+Alt+B / Ctrl+Shift+J |
| Focus Mode / Typing sounds | Ctrl+Shift+F / Ctrl+Shift+K |
| Inline equation / Display equation | Ctrl+Alt+M / Ctrl+Alt+Shift+M |
| Bigger / Smaller / Default text size | Ctrl+= / Ctrl+- / Ctrl+0 |

## Build from source

From the repository root, run `python3 Linux/build-deb.py` to build the package in `dist/`. The builder uses Python's standard library and the checked-in editor assets. To run directly on Ubuntu with the package dependencies installed, use `/usr/bin/python3 Linux/ribbon.py Sample.md`.
