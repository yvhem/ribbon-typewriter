#!/usr/bin/env python3
"""Build a Debian package from the checked-in editor and audio assets."""
import io
import plistlib
import tarfile
from pathlib import Path, PurePosixPath

LINUX = Path(__file__).resolve().parent
PROJECT = LINUX.parent
RESOURCES = PROJECT / "Sources" / "Ribbon" / "Resources"
with (PROJECT / "Support" / "Info.plist").open("rb") as info:
    VERSION = plistlib.load(info)["CFBundleShortVersionString"]

CONTROL = f"""Package: ribbon
Version: {VERSION}-1
Section: editors
Priority: optional
Architecture: all
Maintainer: Ribbon contributors
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-3.0, gir1.2-webkit2-4.1 (>= 2.40) | gir1.2-webkit2-4.0 (>= 2.40), gir1.2-gstreamer-1.0, gstreamer1.0-plugins-base, gstreamer1.0-plugins-good
Description: Typewriter editor for Markdown, LaTeX, and Python
 Ribbon is a distraction-free editor with offline rendering, typing sounds,
 a local workspace, and optional Vim keybindings for Python.
Homepage: https://github.com/yvhem/ribbon-typewriter
"""


def archive(files):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz", format=tarfile.USTAR_FORMAT) as tar:
        directories = set()
        for name, contents, mode in files:
            for parent in reversed(PurePosixPath(name).parents):
                if parent == PurePosixPath(".") or parent in directories:
                    continue
                directory = tarfile.TarInfo(f"./{parent}")
                directory.type = tarfile.DIRTYPE
                directory.mode = 0o755
                tar.addfile(directory)
                directories.add(parent)
            entry = tarfile.TarInfo(name)
            entry.mode = mode
            entry.size = len(contents)
            tar.addfile(entry, io.BytesIO(contents))
    return buffer.getvalue()


def data_files():
    for name in ("ribbon.py", "documents.py", "sound.py"):
        yield f"./usr/lib/ribbon/{name}", (LINUX / name).read_bytes(), 0o644
    for path in sorted(RESOURCES.rglob("*")):
        if path.is_file() and not path.name.startswith("."):
            yield f"./usr/lib/ribbon/Resources/{path.relative_to(RESOURCES)}", path.read_bytes(), 0o644
    yield ("./usr/bin/ribbon", b'#!/bin/sh\nexec /usr/bin/python3 /usr/lib/ribbon/ribbon.py "$@"\n', 0o755)
    name = "app.ribbonwriter.linux"
    yield f"./usr/share/applications/{name}.desktop", (LINUX / f"{name}.desktop").read_bytes(), 0o644
    yield f"./usr/share/icons/hicolor/128x128/apps/{name}.png", (LINUX / f"{name}.png").read_bytes(), 0o644
    yield "./usr/share/doc/ribbon/copyright", (PROJECT / "LICENSE").read_bytes(), 0o644


def write_package(destination, members):
    with destination.open("wb") as stream:
        stream.write(b"!<arch>\n")
        for name, contents in members:
            header = f"{name:<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{len(contents):<10}`\n"
            stream.write(header.encode("ascii"))
            stream.write(contents)
            if len(contents) % 2:
                stream.write(b"\n")


def main():
    destination = PROJECT / "dist" / f"ribbon_{VERSION}-1_all.deb"
    destination.parent.mkdir(exist_ok=True)
    files = list(data_files())
    data = archive(files)
    size = sum((len(contents) + 1023) // 1024 for _, contents, _ in files)
    metadata = CONTROL.replace("Architecture: all\n", f"Architecture: all\nInstalled-Size: {size}\n")
    control = archive([("./control", metadata.encode(), 0o644)])
    write_package(destination, [("debian-binary", b"2.0\n"), ("control.tar.gz", control), ("data.tar.gz", data)])
    print(destination)


if __name__ == "__main__":
    main()
