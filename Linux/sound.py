"""Play the same bundled WAV samples as the macOS edition."""
from itertools import cycle

from gi.repository import Gst


PRESETS = {
    "soft": "Soft", "classic": "Classic", "original": "Original",
    "olympia": "Olympia", "hermes": "Hermes Baby", "olivetti": "Olivetti",
    "corsair": "Smith-Corona Corsair", "selectric": "IBM Selectric II",
    "rainy75": "Rainy 75 (Creamy)", "cherryblue": "Cherry MX Blue", "cherryred": "Cherry MX Red",
}


class KeySound:
    def __init__(self, assets, preferences):
        Gst.init(None)
        self.assets = assets
        self.preferences = preferences
        self.preset = None
        self.players = {}
        self.samples = {}

    def reset(self):
        for player in self.players.values():
            bus = player.get_bus()
            bus.remove_signal_watch()
            player.set_state(Gst.State.NULL)
        self.players.clear()
        self.samples.clear()

    def play(self, stroke):
        volume = self.preferences["volume"]
        if not self.preferences["sound"] or volume <= 0:
            return
        preset = self.preferences["preset"]
        if preset != self.preset:
            self.reset()
            self.preset = preset
            folder = self.assets / (preset if preset in PRESETS else "soft")
            for key in ("key", "space", "backspace", "returnKey"):
                self.samples[key] = cycle(sorted(folder.glob(f"{key}-*.wav")))
        samples = self.samples.get(stroke)
        path = next(samples, None) if samples else None
        if not path:
            return
        player = self.players.get(path)
        if not player:
            player = Gst.ElementFactory.make("playbin")
            if not player:
                return
            player.set_property("uri", path.as_uri())
            bus = player.get_bus()
            bus.add_signal_watch()
            bus.connect("message::eos", lambda *_: player.set_state(Gst.State.READY))
            bus.connect("message::error", lambda *_: player.set_state(Gst.State.NULL))
            self.players[path] = player
        player.set_property("volume", min(1.0, volume))
        player.set_state(Gst.State.READY)
        player.set_state(Gst.State.PLAYING)
