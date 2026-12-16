#!/usr/bin/python3
"""Ribbon's Ubuntu window and WebKit bridge."""
import json
import sys
import weakref
from datetime import date
from pathlib import Path
from urllib.parse import unquote, urlsplit

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Gst", "1.0")
try:
    gi.require_version("WebKit2", "4.1")
except ValueError:
    gi.require_version("WebKit2", "4.0")

from gi.repository import Gdk, Gio, GLib, Gtk, WebKit2

from documents import DOCUMENT_SUFFIXES, Document, Preferences
from sound import KeySound, PRESETS

HERE = Path(__file__).resolve().parent
RESOURCES = HERE / "Resources"
if not RESOURCES.is_dir():
    RESOURCES = HERE.parent / "Sources" / "Ribbon" / "Resources"

JOURNAL_TEMPLATE = """# {heading}

## What’s on my mind?


## What happened today?


## What do I want to carry forward?

"""


def evaluate(view, function, *arguments):
    args = ", ".join(json.dumps(arg) for arg in arguments)
    view.evaluate_javascript(f"{function}({args})", -1, None, None, None, None, None)


class EditorTab:
    def __init__(self, window, path=None):
        self.window = window
        self.document = Document(path)
        self.mode = "source"
        self.layout = "editor"
        self.vim = True
        self.ready = False
        self.preview_ready = False
        self.preview_timer = 0
        self.save_timer = 0
        self.panes = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.editor = self.make_view("live.html", self.editor_loaded, self.message)
        self.panes.pack1(self.editor, True, False)
        self.preview = None

    def make_view(self, filename, loaded, message=None):
        manager = WebKit2.UserContentManager()
        if message:
            manager.register_script_message_handler("ribbonLinux")
            manager.connect("script-message-received::ribbonLinux", message)
            manager.add_script(WebKit2.UserScript.new(
                "window.ribbonLinux = true;", WebKit2.UserContentInjectedFrames.TOP_FRAME,
                WebKit2.UserScriptInjectionTime.START, None, None))
        view = WebKit2.WebView(web_context=self.window.web_context, user_content_manager=manager)
        view.get_settings().set_enable_page_cache(False)
        view.connect("load-changed", loaded)
        page = (RESOURCES / "Preview" / filename).as_uri()
        view.connect("decide-policy", self.navigation, page)
        self.window.web_documents[view] = self.document
        view.load_uri(page)
        return view

    def navigation(self, _view, decision, kind, page):
        if kind == WebKit2.PolicyDecisionType.RESPONSE:
            return False
        action = decision.get_navigation_action()
        uri = action.get_request().get_uri()
        if uri == page and kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            return False
        if (action.get_navigation_type() == WebKit2.NavigationType.LINK_CLICKED
                and urlsplit(uri).scheme in {"https", "http", "mailto"}):
            self.window.guard(lambda: Gio.AppInfo.launch_default_for_uri(uri, None))
        decision.ignore()
        return True

    def editor_loaded(self, view, event):
        if event != WebKit2.LoadEvent.FINISHED:
            return
        self.ready = True
        doc = self.document
        evaluate(view, "window.ribbonLiveEditor.start", doc.text, 1, {"from": 0, "to": 0},
                 self.window.preferences["size"], doc.python, self.vim, self.mode == "live")
        if self.window.active_tab() is self:
            self.focus()

    def preview_loaded(self, _view, event):
        if event == WebKit2.LoadEvent.FINISHED:
            self.preview_ready = True
            self.render_preview()

    def focus(self):
        if self.ready and self.layout != "preview":
            self.editor.grab_focus()
            evaluate(self.editor, "window.ribbonLiveEditor.focus")

    def message(self, _manager, result):
        payload = json.loads(result.get_js_value().to_string())
        kind = payload.get("kind")
        if kind == "edit" and isinstance(payload.get("source"), str):
            self.document.text = payload["source"]
            self.window.update_tab_title(self)
            self.schedule_autosave()
            if self.layout != "editor":
                self.cancel_timer("preview_timer")
                self.preview_timer = GLib.timeout_add(130, self.render_preview)
        elif kind == "save":
            self.window.save(self)
        elif kind == "pasteImage" and not self.document.python:
            self.window.paste_image(self, payload.get("selection"))
        elif kind == "escape" and self.window.focus_mode:
            self.window.toggle_focus()

        stroke = payload.get("stroke")
        if stroke:
            self.window.sound.play(stroke)

    def schedule_autosave(self):
        self.cancel_timer("save_timer")
        if self.document.path:
            self.save_timer = GLib.timeout_add(2200, self.autosave)

    def autosave(self):
        self.save_timer = 0
        if self.document.changed:
            try:
                self.document.save()
            except (OSError, ValueError):
                self.window.report("Autosave couldn’t write this file. Your edits are still open.")
            self.window.update_tab_title(self)
        return GLib.SOURCE_REMOVE

    def cancel_timer(self, name):
        timer = getattr(self, name)
        if timer:
            GLib.source_remove(timer)
            setattr(self, name, 0)

    def set_mode(self, mode):
        self.mode = mode
        if self.ready:
            evaluate(self.editor, "window.ribbonLiveEditor.setRendered", mode == "live")
        self.focus()

    def set_layout(self, layout):
        self.layout = layout
        if layout != "editor" and not self.preview:
            self.preview = self.make_view("index.html", self.preview_loaded)
            self.panes.pack2(self.preview, True, False)
            self.panes.set_position(max(200, self.panes.get_allocated_width() // 2))
        if self.preview:
            self.preview.set_visible(layout != "editor")
        self.editor.set_visible(layout != "preview")
        self.render_preview()
        self.focus()

    def render_preview(self):
        self.preview_timer = 0
        if self.preview_ready and self.layout != "editor":
            evaluate(self.preview, "window.renderMarkdown", self.document.text)
        return GLib.SOURCE_REMOVE

    def set_vim(self, enabled):
        self.vim = enabled
        if self.ready:
            evaluate(self.editor, "window.ribbonLiveEditor.setVim", enabled)

    def set_size(self, size):
        if self.ready:
            evaluate(self.editor, "window.ribbonLiveEditor.setSize", size)


class RibbonWindow(Gtk.ApplicationWindow):
    def __init__(self, application):
        super().__init__(application=application, title="Ribbon")
        self.set_default_size(1010, 690)
        self.set_size_request(560, 370)
        self.preferences = Preferences()
        self.sound = KeySound(RESOURCES / "Audio", self.preferences)
        self.clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        self.web_context = WebKit2.WebContext.new_ephemeral()
        self.web_context.register_uri_scheme("ribbon-image", self.serve_image, None)
        self.web_documents = weakref.WeakKeyDictionary()
        self.tabs = []
        self.root = self.saved_folder()
        self.updating_controls = False
        self.focus_mode = False

        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(self.body)
        self.header = Gtk.HeaderBar(title="Ribbon", show_close_button=True)
        self.set_titlebar(self.header)
        left = Gtk.Box(spacing=6)
        self.header.pack_start(left)
        self.sidebar_button = self.icon_button("sidebar-show-symbolic", "Toggle sidebar", self.toggle_sidebar)
        left.pack_start(self.sidebar_button, False, False, 0)
        left.pack_start(self.icon_button("document-new-symbolic", "New tab", self.new_tab), False, False, 0)
        left.pack_start(self.icon_button("document-open-symbolic", "Open file", self.choose_file), False, False, 0)
        self.source = self.toggle_button("Source", lambda: self.change_mode("source"))
        self.live = self.toggle_button("Live", lambda: self.change_mode("live"))
        left.pack_start(self.source, False, False, 0)
        left.pack_start(self.live, False, False, 0)
        self.language = Gtk.Label(label="Python")
        left.pack_start(self.language, False, False, 4)

        center = Gtk.Box(spacing=4)
        self.header.set_custom_title(center)
        self.editor_button = self.toggle_button("Editor", lambda: self.change_layout("editor"))
        self.split = self.toggle_button("Split", lambda: self.change_layout("split"))
        center.pack_start(self.editor_button, False, False, 0)
        center.pack_start(self.split, False, False, 0)
        self.preview = self.toggle_button("Preview", lambda: self.change_layout("preview"))
        self.vim = self.toggle_button("Vim", self.change_vim)
        self.header.pack_end(self.sound_menu())
        self.header.pack_end(self.preview)
        self.header.pack_end(self.vim)

        self.workspace = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.body.pack_start(self.workspace, True, True, 0)
        self.build_sidebar()
        self.notebook = Gtk.Notebook(scrollable=True)
        self.notebook.set_show_border(False)
        self.notebook.connect_after("switch-page", self.switched)
        self.workspace.pack2(self.notebook, True, False)
        self.workspace.set_position(205)
        self.status = Gtk.Label(xalign=0)
        footer = Gtk.Box(spacing=8, margin_start=10, margin_end=6)
        footer.pack_start(self.status, True, True, 0)
        footer.pack_end(self.icon_button("view-fullscreen-symbolic", "Toggle Focus Mode", self.toggle_focus),
                        False, False, 0)
        self.body.pack_end(footer, False, False, 3)

        self.connect("delete-event", self.close_window)
        self.connect("key-press-event", self.key_pressed)
        self.set_actions(application)
        self.body.show_all()
        self.header.show_all()
        self.sidebar.set_visible(self.preferences["sidebar"])
        self.update_controls()

    def saved_folder(self):
        location = self.preferences["folder"]
        return Path(location).resolve() if location and Path(location).is_dir() else None

    def guard(self, callback):
        try:
            return callback()
        except (OSError, ValueError, UnicodeError, GLib.Error) as error:
            self.report(str(error))
            return None

    def report(self, text):
        self.status.set_text(text)

    def save_preferences(self):
        self.guard(self.preferences.save)

    def icon_button(self, icon, tooltip, action):
        button = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
        button.set_tooltip_text(tooltip)
        button.get_accessible().set_name(tooltip)
        button.connect("clicked", lambda _: action())
        return button

    def toggle_button(self, label, action):
        button = Gtk.ToggleButton(label=label)
        button.connect("clicked", lambda _: None if self.updating_controls else action())
        return button

    def sound_menu(self):
        button = Gtk.MenuButton()
        button.set_image(Gtk.Image.new_from_icon_name("audio-volume-high-symbolic", Gtk.IconSize.BUTTON))
        button.set_tooltip_text("Typing sounds")
        button.get_accessible().set_name("Typing sounds")
        popover = Gtk.Popover.new(button)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
        enabled = Gtk.CheckButton(label="Typing sounds", active=self.preferences["sound"])
        enabled.connect("toggled", lambda widget: self.sound_setting("sound", widget.get_active()))
        self.sound_enabled = enabled
        content.pack_start(enabled, False, False, 0)
        styles = Gtk.ComboBoxText()
        for key, name in PRESETS.items():
            styles.append(key, name)
        styles.set_active_id(self.preferences["preset"])
        styles.connect("changed", lambda widget: self.sound_setting("preset", widget.get_active_id()))
        content.pack_start(styles, False, False, 0)
        volume = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.05)
        volume.set_draw_value(False)
        volume.set_tooltip_text("Typing sound volume")
        volume.get_accessible().set_name("Typing sound volume")
        volume.set_value(self.preferences["volume"])
        volume.connect("value-changed", lambda widget: self.sound_setting("volume", widget.get_value()))
        content.pack_start(volume, False, False, 0)
        content.pack_start(self.icon_button("media-playback-start-symbolic", "Sample sound",
                                          lambda: self.sound.play("key")), False, False, 0)
        popover.add(content)
        content.show_all()
        button.set_popover(popover)
        return button

    def sound_setting(self, key, value):
        self.preferences[key] = value
        self.save_preferences()
        if key == "preset":
            self.sound.play("key")

    def set_actions(self, app):
        actions = [
            ("new", ["<Primary>t", "<Primary>n"], self.new_tab),
            ("open", ["<Primary>o"], self.choose_file),
            ("save", ["<Primary>s"], lambda: self.save(self.active_tab())),
            ("save-as", ["<Primary><Shift>s"], lambda: self.save(self.active_tab(), True)),
            ("close", ["<Primary>w"], lambda: self.close_tab(self.active_tab())),
            ("next", ["<Control>Tab"], self.notebook.next_page),
            ("previous", ["<Control><Shift>Tab"], self.notebook.prev_page),
            ("editor", ["<Primary>1"], lambda: self.change_layout("editor")),
            ("split", ["<Primary>2"], lambda: self.change_layout("split")),
            ("preview", ["<Primary>3"], lambda: self.change_layout("preview")),
            ("live", ["<Primary>4"], lambda: self.change_mode("live")),
            ("source", ["<Primary><Alt>4"], lambda: self.change_mode("source")),
            ("sidebar", ["<Primary><Alt>b"], self.toggle_sidebar),
            ("journal", ["<Primary><Shift>j"], self.today),
            ("focus", ["<Primary><Shift>f"], self.toggle_focus),
            ("font-up", ["<Primary>equal", "<Primary>plus"], lambda: self.set_size(1)),
            ("font-down", ["<Primary>minus"], lambda: self.set_size(-1)),
            ("font-reset", ["<Primary>0"], lambda: self.set_size(None)),
            ("mute", ["<Primary><Shift>k"],
             lambda: self.sound_enabled.set_active(not self.preferences["sound"])),
            ("math", ["<Primary><Alt>m"], lambda: self.insert_math(False)),
            ("display-math", ["<Primary><Alt><Shift>m"], lambda: self.insert_math(True)),
        ]
        for name, keys, callback in actions:
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda *_, callback=callback: callback())
            self.add_action(action)
            app.set_accels_for_action("win." + name, keys)

    def insert_math(self, display):
        tab = self.active_tab()
        if tab and tab.ready and not tab.document.python:
            if tab.layout == "preview":
                tab.set_layout("editor")
                self.update_controls()
            evaluate(tab.editor, "window.ribbonLiveEditor.insertMath", display)

    def set_size(self, increment):
        current = self.preferences["size"]
        self.preferences["size"] = 17 if increment is None else max(12, min(30, current + increment))
        self.save_preferences()
        for tab in self.tabs:
            tab.set_size(self.preferences["size"])

    def active_tab(self):
        current = self.notebook.get_current_page()
        page = self.notebook.get_nth_page(current) if current >= 0 else None
        return next((tab for tab in self.tabs if tab.panes == page), None)

    def new_tab(self, path=None):
        if path:
            path = path.resolve()
            for tab in self.tabs:
                if tab.document.path == path:
                    self.notebook.set_current_page(self.notebook.page_num(tab.panes))
                    return tab
        tab = self.guard(lambda: EditorTab(self, path))
        if tab is None:
            return None
        label = Gtk.Box(spacing=5)
        tab.title = Gtk.Label()
        label.pack_start(tab.title, True, True, 0)
        label.pack_start(self.icon_button("window-close-symbolic", "Close tab", lambda: self.close_tab(tab)),
                         False, False, 0)
        label.show_all()
        self.tabs.append(tab)
        self.notebook.append_page(tab.panes, label)
        self.notebook.set_tab_reorderable(tab.panes, True)
        tab.panes.show_all()
        self.notebook.set_current_page(self.notebook.page_num(tab.panes))
        self.update_tab_title(tab)
        self.update_controls()
        return tab

    def update_tab_title(self, tab):
        label = tab.document.path.name if tab.document.path else "Untitled"
        tab.title.set_text(("• " if tab.document.changed else "") + label)
        if self.active_tab() is tab:
            self.set_title(f"{label} — Ribbon")

    def switched(self, _notebook, _page, _number):
        self.update_controls()
        tab = self.active_tab()
        if tab and hasattr(tab, "title"):
            self.update_tab_title(tab)
            tab.focus()

    def update_controls(self):
        tab = self.active_tab()
        is_code = bool(tab and tab.document.python)
        self.updating_controls = True
        for widget in (self.source, self.live, self.editor_button, self.split, self.preview):
            widget.set_visible(not is_code)
        self.language.set_visible(is_code)
        self.vim.set_visible(is_code)
        if tab:
            self.source.set_active(tab.mode == "source")
            self.live.set_active(tab.mode == "live")
            self.editor_button.set_active(tab.layout == "editor")
            self.split.set_active(tab.layout == "split")
            self.preview.set_active(tab.layout == "preview")
            self.vim.set_active(tab.vim)
        self.updating_controls = False

    def change_mode(self, mode):
        tab = self.active_tab()
        if tab and not tab.document.python:
            tab.set_mode(mode)
            self.update_controls()

    def change_layout(self, layout):
        tab = self.active_tab()
        if tab and not tab.document.python:
            tab.set_layout("editor" if tab.layout == layout == "preview" else layout)
            self.update_controls()

    def change_vim(self):
        tab = self.active_tab()
        if tab and tab.document.python:
            tab.set_vim(self.vim.get_active())

    def toggle_focus(self):
        self.focus_mode = not self.focus_mode
        self.header.set_visible(not self.focus_mode)
        self.sidebar.set_visible(not self.focus_mode and self.preferences["sidebar"])
        self.notebook.set_show_tabs(not self.focus_mode)
        tab = self.active_tab()
        if tab:
            tab.focus()

    def choose_file(self):
        selected = self.file_dialog("Open", Gtk.FileChooserAction.OPEN, self.root)
        if selected:
            self.new_tab(selected)

    def file_dialog(self, title, action, folder=None, name=None):
        dialog = Gtk.FileChooserDialog(title=title, transient_for=self, action=action)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button(title, Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        if folder:
            dialog.set_current_folder(str(folder))
        if action == Gtk.FileChooserAction.OPEN:
            supported = Gtk.FileFilter()
            supported.set_name("Markdown and Python")
            for suffix in DOCUMENT_SUFFIXES:
                supported.add_suffix(suffix[1:]) if hasattr(supported, "add_suffix") else supported.add_pattern("*" + suffix)
            dialog.add_filter(supported)
        if action == Gtk.FileChooserAction.SAVE:
            dialog.set_do_overwrite_confirmation(True)
            if name:
                dialog.set_current_name(name)
        try:
            return Path(dialog.get_filename()).resolve() if dialog.run() == Gtk.ResponseType.OK else None
        finally:
            dialog.destroy()

    def save(self, tab, save_as=False):
        if not tab:
            return False
        doc = tab.document
        previous = doc.path
        target = doc.path
        if save_as or not target:
            suffix = ".py" if doc.python else ".md"
            target = self.file_dialog("Save", Gtk.FileChooserAction.SAVE,
                                      target.parent if target else self.root,
                                      target.name if target else "Untitled" + suffix)
            if not target:
                return False
            if not target.suffix:
                target = target.with_suffix(suffix)
            if target.suffix.lower() not in DOCUMENT_SUFFIXES or (target.suffix.lower() == ".py") != doc.python:
                self.report(f"Choose a {'Python' if doc.python else 'Markdown'} filename.")
                return False
            if any(other is not tab and other.document.path == target for other in self.tabs):
                self.report("That file is already open in another tab.")
                return False
        tab.cancel_timer("save_timer")
        try:
            doc.save(target)
        except (OSError, ValueError) as error:
            self.report(str(error))
            return False
        self.update_tab_title(tab)
        self.report("")
        if previous != target:
            self.refresh_sidebar()
        return True

    def ask_close(self, tab):
        if not tab.document.changed:
            return True
        dialog = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                                   text=f"Save changes to {tab.title.get_text().removeprefix('• ')}?")
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Discard Changes", Gtk.ResponseType.REJECT)
        dialog.add_button("Save", Gtk.ResponseType.ACCEPT)
        response = dialog.run()
        dialog.destroy()
        return response == Gtk.ResponseType.REJECT or (response == Gtk.ResponseType.ACCEPT and self.save(tab))

    def close_tab(self, tab):
        if not tab or not self.ask_close(tab):
            return
        for timer in ("save_timer", "preview_timer"):
            tab.cancel_timer(timer)
        self.tabs.remove(tab)
        self.notebook.remove_page(self.notebook.page_num(tab.panes))
        tab.panes.destroy()
        if not self.tabs:
            self.new_tab()

    def close_window(self, *_):
        if not all(self.ask_close(tab) for tab in self.tabs):
            return True
        for tab in self.tabs:
            for timer in ("save_timer", "preview_timer"):
                tab.cancel_timer(timer)
        self.sound.reset()
        return False

    def key_pressed(self, _window, event):
        tab = self.active_tab()
        if (event.keyval in (Gdk.KEY_v, Gdk.KEY_V) and event.state & Gdk.ModifierType.CONTROL_MASK
                and tab and tab.ready and not tab.document.python and tab.layout != "preview"
                and self.get_focus() == tab.editor and self.clipboard.wait_is_image_available()):
            return self.paste_image(tab)
        if event.keyval == Gdk.KEY_Escape and self.focus_mode and not (tab and tab.document.python and tab.vim):
            self.toggle_focus()
            return True
        return False

    def paste_image(self, tab, selection=None):
        image = self.clipboard.wait_for_image()
        if image is None:
            return False
        if tab.document.path is None and not self.save(tab):
            return True
        link = self.guard(lambda: tab.document.attach(image))
        if link:
            evaluate(tab.editor, "window.ribbonLiveEditor.insertAttachment", link, selection)
            self.refresh_sidebar()
        return True

    def serve_image(self, request, _data):
        try:
            uri = urlsplit(request.get_uri())
            document = self.web_documents.get(request.get_web_view())
            if uri.netloc != "attachment" or document is None:
                raise FileNotFoundError(uri.path)
            data, mime = document.attachment(unquote(uri.path[1:]))
            stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data))
            request.finish(stream, len(data), mime)
        except (OSError, ValueError):
            request.finish_error(GLib.Error.new_literal(Gio.io_error_quark(), "Attachment unavailable",
                                                        Gio.IOErrorEnum.NOT_FOUND))

    def build_sidebar(self):
        self.sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.sidebar.set_size_request(170, -1)
        controls = Gtk.Box(spacing=4, margin=6)
        self.folder_label = Gtk.Label(label="Workspace", xalign=0, ellipsize=3)
        controls.pack_start(self.folder_label, True, True, 0)
        controls.pack_start(self.icon_button("folder-open-symbolic", "Connect folder", self.choose_folder),
                            False, False, 0)
        self.folder_actions = Gtk.MenuButton()
        self.folder_actions.set_image(Gtk.Image.new_from_icon_name("view-more-symbolic", Gtk.IconSize.BUTTON))
        self.folder_actions.set_tooltip_text("Workspace actions")
        self.folder_actions.set_popup(self.menu([
            ("New Note…", lambda: self.create(self.root, ".md")),
            ("New Python File…", lambda: self.create(self.root, ".py")),
            ("New Folder…", lambda: self.create(self.root, None)),
            ("Refresh", self.refresh_sidebar),
            ("Disconnect Folder", lambda: self.connect_folder(None)),
        ]))
        controls.pack_start(self.folder_actions, False, False, 0)
        self.sidebar.pack_start(controls, False, False, 0)

        self.tree = Gtk.TreeStore(str, str, str)
        self.tree_view = Gtk.TreeView(model=self.tree, headers_visible=False, activate_on_single_click=True)
        column = Gtk.TreeViewColumn("Workspace")
        icon = Gtk.CellRendererPixbuf()
        name = Gtk.CellRendererText(ellipsize=3)
        column.pack_start(icon, False)
        column.add_attribute(icon, "icon-name", 2)
        column.pack_start(name, True)
        column.add_attribute(name, "text", 0)
        self.tree_view.append_column(column)
        self.tree_view.connect("row-activated", self.open_row)
        self.tree_view.connect("row-expanded", self.expand_row)
        self.tree_view.connect("button-press-event", self.row_menu)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.tree_view)
        self.sidebar.pack_start(scroll, True, True, 0)
        journal = Gtk.Button(label="Today’s Journal", margin=6)
        journal.connect("clicked", lambda _: self.today())
        self.sidebar.pack_end(journal, False, False, 0)
        self.workspace.pack1(self.sidebar, False, False)
        self.refresh_sidebar()

    def menu(self, entries):
        menu = Gtk.Menu()
        for label, callback in entries:
            item = Gtk.MenuItem(label=label)
            item.connect("activate", lambda *_, callback=callback: self.guard(callback))
            menu.append(item)
        menu.show_all()
        return menu

    def toggle_sidebar(self):
        if self.focus_mode:
            self.toggle_focus()
        self.preferences["sidebar"] = not self.preferences["sidebar"]
        self.sidebar.set_visible(self.preferences["sidebar"])
        self.save_preferences()

    def choose_folder(self):
        folder = self.file_dialog("Connect Folder", Gtk.FileChooserAction.SELECT_FOLDER, self.root)
        if folder:
            self.connect_folder(folder)

    def connect_folder(self, folder):
        self.root = folder
        self.preferences["folder"] = str(folder) if folder else ""
        self.save_preferences()
        self.refresh_sidebar()

    def refresh_sidebar(self):
        expanded = set()
        self.tree_view.map_expanded_rows(lambda _, row, __: expanded.add(self.tree[row][1]), None)
        self.tree.clear()
        self.folder_label.set_text(self.root.name if self.root else "Workspace")
        self.folder_actions.set_sensitive(self.root is not None)
        if self.root:
            self.guard(lambda: self.list_folder(self.root, None, expanded))

    def list_folder(self, directory, parent, expanded):
        entries = [path for path in directory.iterdir() if not path.name.startswith(".") and not path.is_symlink()]
        for path in sorted(entries, key=lambda item: (not item.is_dir(), item.name.casefold())):
            folder = path.is_dir()
            row = self.tree.append(parent, (path.name, str(path), "folder" if folder else "text-x-generic"))
            if folder:
                if str(path) in expanded:
                    self.list_folder(path, row, expanded)
                    self.tree_view.expand_row(self.tree.get_path(row), False)
                else:
                    self.tree.append(row, ("", "", ""))

    def expand_row(self, _view, row, tree_path):
        child = self.tree.iter_children(row)
        if child is None or self.tree[child][1]:
            return
        self.tree.remove(child)
        self.guard(lambda: self.list_folder(Path(self.tree[tree_path][1]), row, set()))

    def open_row(self, _widget, row, _column):
        value = self.tree[row][1]
        if not value:
            return
        path = Path(value)
        if path.is_dir():
            self.tree_view.collapse_row(row) if self.tree_view.row_expanded(row) else self.tree_view.expand_row(row, False)
        elif path.suffix.lower() in DOCUMENT_SUFFIXES:
            self.new_tab(path)
        else:
            self.guard(lambda: Gio.AppInfo.launch_default_for_uri(path.as_uri(), None))

    def row_menu(self, view, event):
        if event.button != 3:
            return False
        hit = view.get_path_at_pos(int(event.x), int(event.y))
        if not hit or not self.tree[hit[0]][1]:
            return False
        path = Path(self.tree[hit[0]][1])
        entries = []
        if path.is_dir():
            entries.extend([
                ("New Note Here…", lambda: self.create(path, ".md")),
                ("New Python File Here…", lambda: self.create(path, ".py")),
                ("New Folder Here…", lambda: self.create(path, None)),
            ])
        entries.extend([
            ("Rename…", lambda: self.rename(path)),
            ("Move to Folder…", lambda: self.choose_move(path)),
            ("Move to Trash…", lambda: self.trash(path)),
        ])
        self.menu(entries).popup_at_pointer(event)
        return True

    def get_name(self, title, initial):
        dialog = Gtk.Dialog(title=title, transient_for=self, modal=True)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button(title, Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        entry = Gtk.Entry(text=initial, activates_default=True, margin=12)
        dialog.get_content_area().add(entry)
        entry.show()
        entry.grab_focus()
        response = dialog.run()
        name = entry.get_text().strip()
        dialog.destroy()
        if response != Gtk.ResponseType.OK:
            return None
        if not name or name.startswith(".") or "/" in name or "\\" in name:
            raise ValueError("Choose a name without slashes or a leading period.")
        return name

    def create(self, directory, suffix):
        if not directory or not self.root or not directory.resolve().is_relative_to(self.root):
            return
        name = self.get_name("New Folder" if suffix is None else "New File", "Untitled" + (suffix or " Folder"))
        if not name:
            return
        path = directory / name
        if suffix is None:
            path.mkdir()
        else:
            if path.suffix.lower() not in DOCUMENT_SUFFIXES:
                path = path.with_name(path.name + suffix)
            with path.open("x", encoding="utf-8"):
                pass
            self.new_tab(path)
        self.refresh_sidebar()

    def rename(self, path):
        name = self.get_name("Rename", path.name)
        if name:
            self.move(path, path.with_name(name))

    def choose_move(self, path):
        folder = self.file_dialog("Move Here", Gtk.FileChooserAction.SELECT_FOLDER, path.parent)
        if folder:
            self.move(path, folder / path.name)

    def move(self, path, destination):
        if path == destination:
            return
        if not self.root or not destination.parent.resolve().is_relative_to(self.root):
            raise ValueError("Choose a destination inside the connected folder.")
        if path.is_dir() and destination.is_relative_to(path):
            raise ValueError("Choose a destination outside the folder you’re moving.")
        Gio.File.new_for_path(str(path)).move(Gio.File.new_for_path(str(destination)), Gio.FileCopyFlags.NONE)
        for tab in self.tabs:
            opened = tab.document.path
            if opened and opened.is_relative_to(path):
                tab.document.path = destination / opened.relative_to(path)
                self.update_tab_title(tab)
        self.refresh_sidebar()

    def trash(self, path):
        if any(tab.document.path and tab.document.path.is_relative_to(path) for tab in self.tabs):
            raise ValueError("Close the file’s tabs before moving it to Trash.")
        dialog = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                                   text=f"Move “{path.name}” to Trash?")
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Move to Trash", Gtk.ResponseType.OK)
        response = dialog.run()
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            Gio.File.new_for_path(str(path)).trash()
            self.refresh_sidebar()

    def today(self):
        if not self.root:
            self.choose_folder()
        if self.root:
            self.guard(self.open_today)

    def open_today(self):
        directory = self.root / "Journal"
        directory.mkdir(exist_ok=True)
        if directory.is_symlink():
            raise ValueError("Choose a regular Journal folder inside the workspace.")
        day = date.today()
        path = directory / (day.isoformat() + ".md")
        try:
            with path.open("x", encoding="utf-8") as note:
                note.write(JOURNAL_TEMPLATE.format(heading=day.strftime("%A, %d %B %Y")))
        except FileExistsError:
            if path.is_symlink() or not path.is_file():
                raise
        self.new_tab(path)
        self.refresh_sidebar()


class RibbonApplication(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="app.ribbonwriter.linux", flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.window = None

    def show_window(self):
        if not self.window:
            self.window = RibbonWindow(self)
            self.window.connect("destroy", self.window_closed)
        self.window.present()
        return self.window

    def window_closed(self, *_):
        self.window = None

    def do_activate(self):
        window = self.show_window()
        if not window.tabs:
            window.new_tab()

    def do_open(self, files, _count, _hint):
        window = self.show_window()
        for file in files:
            path = file.get_path()
            if path and Path(path).suffix.lower() in DOCUMENT_SUFFIXES:
                window.new_tab(Path(path))
            else:
                window.report("Ribbon opens local Markdown and Python files.")
        if not window.tabs:
            window.new_tab()


if __name__ == "__main__":
    sys.exit(RibbonApplication().run(sys.argv))
