# Ribbon

Ribbon is an open-source typewriter-style editor for macOS and Ubuntu. Write Markdown with live LaTeX, switch between notes in tabs, and type to the sound of a recorded typewriter or mechanical keyboard. Your notes are ordinary UTF-8 files, and rendering works offline.

![Ribbon’s Live editor showing Markdown headings, inline equations, and a displayed integral](docs/live-editor.jpg)

## Download

| Platform | Installer | Compatibility |
| --- | --- | --- |
| Ubuntu | [Ribbon 1.4 (.deb)](https://github.com/yvhem/ribbon-typewriter/releases/download/v1.4.0/ribbon_1.4-1_all.deb) | Tested on Ubuntu 26.04, 24.04, and 22.04 LTS |
| macOS | [Ribbon 1.0 (.zip)](https://github.com/yvhem/ribbon-typewriter/releases/download/v1.0.0/Ribbon-macOS.zip) | macOS 14 or later, Apple silicon and Intel |

On **Ubuntu**, install the package from the download directory and open Ribbon from the application launcher.

```sh
sudo apt install ./ribbon_1.4-1_all.deb
```

On **macOS**, unzip the download and move **Ribbon.app** to Applications. The 1.0 build is ad-hoc signed. [Build from source](#build-from-source) for the current macOS features described below.

## Writing

- **Source** shows plain Markdown. **Live** formats headings, emphasis, links, lists, and equations as you write. Move the cursor into a formatted span to reveal its Markdown, or click an equation to edit the LaTeX.
- Use **Split** to write alongside the rendered page, **Preview** to read the rendered page on its own, or **Focus Mode** to hide the controls.
- Connect a folder in the sidebar to browse, create, rename, move, or trash files and folders. Open notes in tabs and use **Today’s Journal** to open a dated Markdown entry with reflection prompts. Named notes autosave after edits.
- Paste a copied screenshot or image with **⌘V** on macOS or **Ctrl+V** on Ubuntu. Ribbon stores a PNG in an `attachments` folder next to the note and inserts a relative link. Live and Preview display the image offline. Ribbon asks where to save an untitled note on its first image paste.
- Open a `.py` file for syntax coloring, line numbers, four-space indentation, and optional **Vim** keybindings. Press `i` to insert, `Esc` for Normal mode, `v` for Visual mode, and `:w` to save. Python scripts run separately in your terminal.

Open [Sample.md](Sample.md) and choose **Split** to try Markdown and equations together. Use `$x^2$` or `\(x^2\)` for inline math and `$$` or `\[ … \]` for display math. Dollar signs in ordinary text can be written as `\$`. See the [KaTeX supported functions](https://katex.org/docs/supported.html).

## Typing sounds

Use the speaker button to mute typing sounds. **Soft**, **Classic**, and **Original** cover quieter taps, a brighter carriage return, and Ribbon’s synthesized sounds. Recorded presets include **Olympia**, **Hermes Baby**, **Olivetti**, **Smith-Corona Corsair**, **IBM Selectric II**, **Rainy 75 (Creamy)**, **Cherry MX Blue**, and **Cherry MX Red**. The sound controls let you adjust the volume and sample each preset. [Recording credits](Sources/Ribbon/Resources/Audio/Credits.txt)

## Shortcuts

| Action | macOS | Ubuntu |
| --- | --- | --- |
| New tab / Open / Save / Close tab | ⌘T / ⌘O / ⌘S / ⌘W | Ctrl+T / Ctrl+O / Ctrl+S / Ctrl+W |
| Editor / Split / Preview | ⌘1 / ⌘2 / ⌘3 | Ctrl+1 / Ctrl+2 / Ctrl+3 |
| Source / Live | ⌥⌘4 / ⌘4 | Ctrl+Alt+4 / Ctrl+4 |
| Sidebar / Today’s Journal | ⌥⌘B / ⇧⌘J | Ctrl+Alt+B / Ctrl+Shift+J |
| Focus Mode / Typing sounds | ⇧⌘F / ⇧⌘K | Ctrl+Shift+F / Ctrl+Shift+K |
| Inline / Display equation | ⌥⌘M / ⌥⇧⌘M | Ctrl+Alt+M / Ctrl+Alt+Shift+M |
| Bigger / Smaller / Default text size | ⌘= / ⌘- / ⌘0 | Ctrl+= / Ctrl+- / Ctrl+0 |

## Build from source

On **macOS**, install Xcode 15 or later and select it as the command-line developer tool. From the repository root, run the following.

```sh
./build-app.sh
open dist/Ribbon.app
```

Use `./build-app.sh --universal` for Apple silicon and Intel.

For **Ubuntu**, build the package with `python3 Linux/build-deb.py`. See the [Ubuntu guide](Linux/README.md) for dependencies and how to launch from source.

The macOS app uses SwiftUI, AppKit, and AVFoundation. The Ubuntu app uses GTK, WebKitGTK, and GStreamer. Both use the checked-in editor and renderer from [CodeMirror](https://codemirror.net/), [markdown-it](https://github.com/markdown-it/markdown-it), and [KaTeX](https://katex.org/).

## License

Ribbon is released under the [MIT License](LICENSE). The bundled editor and renderers retain their upstream licenses. [Recording credits](Sources/Ribbon/Resources/Audio/Credits.txt)
