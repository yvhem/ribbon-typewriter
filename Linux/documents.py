"""Plain files shared with Ribbon for macOS."""
import json
import os
import stat
import tempfile
from pathlib import Path
from uuid import uuid4

DOCUMENT_SUFFIXES = {".md", ".markdown", ".mdown", ".py"}
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".gif": "image/gif", ".webp": "image/webp"}


def atomic_write(path, data):
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        mode = 0o600
    fd, temporary = tempfile.mkstemp(prefix=".ribbon-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            os.fchmod(stream.fileno(), mode)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


class Document:
    def __init__(self, path=None):
        self.path = path
        self.saved = path.read_bytes() if path else None
        self.bom = bool(self.saved and self.saved.startswith(b"\xef\xbb\xbf"))
        source = (self.saved or b"").decode("utf-8-sig")
        self.line_ending = "\r\n" if "\r\n" in source else "\r" if "\r" in source else "\n"
        self.text = source.replace("\r\n", "\n").replace("\r", "\n")
        self.saved_text = self.text

    @property
    def changed(self):
        return self.text != self.saved_text

    @property
    def python(self):
        return self.path is not None and self.path.suffix.lower() == ".py"

    def save(self, path=None):
        target = path or self.path
        if target is None:
            raise ValueError("Choose where to save this note.")
        if target == self.path and self.saved is not None:
            if target.read_bytes() != self.saved:
                raise ValueError("This file changed on disk. Save a copy to keep your edits.")
        encoding = "utf-8-sig" if self.bom else "utf-8"
        data = self.text.replace("\n", self.line_ending).encode(encoding)
        atomic_write(target, data)
        self.path, self.saved, self.saved_text = target, data, self.text

    def attach(self, pixbuf):
        directory = self.path.parent / "attachments"
        directory.mkdir(exist_ok=True)
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError("The attachments location must be a regular folder.")
        name = f"image-{uuid4()}.png"
        encoded, data = pixbuf.save_to_bufferv("png", [], [])
        if not encoded:
            raise ValueError("The clipboard image could not be saved.")
        atomic_write(directory / name, data)
        return f"![Pasted image](attachments/{name})"

    def attachment(self, name):
        if not self.path or name.startswith(".") or "/" in name or "\\" in name:
            raise FileNotFoundError(name)
        directory = self.path.parent / "attachments"
        path = directory / name
        mime = IMAGE_TYPES.get(path.suffix.lower())
        if not mime or directory.is_symlink() or path.is_symlink() or not path.is_file():
            raise FileNotFoundError(name)
        return path.read_bytes(), mime


class Preferences(dict):
    def __init__(self):
        super().__init__(sound=True, volume=0.38, preset="soft", size=17, folder="", sidebar=True)
        directory = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        self.path = directory / "ribbon" / "preferences.json"
        try:
            values = json.loads(self.path.read_text())
            for key, default in self.items():
                if isinstance(values.get(key), type(default)):
                    self[key] = values[key]
        except (OSError, ValueError, AttributeError):
            pass

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(self.path, json.dumps(self, indent=2).encode())
