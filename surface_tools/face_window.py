"""The window of face.py. Apart from it, because it needs GTK."""
import math
import os
import re
import signal
import sys

from gi.repository import Gdk, GLib, Graphene, Gsk, Gtk

from . import face, system

SIDE, RING, GAP = 340, 8, 14
TICKS = 20
COLOURS = {"background": "#1a1b26", "foreground": "#c0caf5", "accent": "#7aa2f7", "red": "#f7768e", "green": "#9ece6a"}

CSS = """
window { background: var(--background); color: var(--foreground); }
.title { font-size: 22px; font-weight: 700; }
.detail { font-size: 15px; opacity: .8; }
button { min-height: 48px; padding: 0 20px; font-size: 16px; border-radius: 10px; border: none; box-shadow: none; text-shadow: none;
  background: alpha(var(--foreground), .12); color: var(--foreground); }
button:hover { background: alpha(var(--foreground), .2); }
button.main { background: var(--accent); color: var(--background); font-weight: 700; }
button:focus-visible { outline: 2px solid var(--foreground); outline-offset: 2px; }
"""


def colours():
    """The colours of Omarchy's theme, by name."""
    state = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    text = system.read(f"{state}/omarchy/current/theme/colors.toml") or ""
    found = {name: re.search(rf'^{name} *= *"(#[0-9a-fA-F]{{6}})"', text, re.MULTILINE) for name in COLOURS}
    return {name: match[1] if match else COLOURS[name] for name, match in found.items()}


def colour(text, alpha=1.0):
    result = Gdk.RGBA()
    result.parse(text)
    result.alpha = alpha
    return result


class Picture(Gtk.Widget):
    """The camera's picture as a mirror, in a ring that fills with each sample."""

    def __init__(self, colours):
        super().__init__(width_request=SIDE, height_request=SIDE, halign=Gtk.Align.CENTER)
        self.colours = colours
        self.texture, self.done, self.tone = None, 0, None

    def do_snapshot(self, snapshot):
        middle, radius = SIDE / 2, SIDE / 2 - RING - GAP
        box = Graphene.Rect().init(middle - radius, middle - radius, 2 * radius, 2 * radius)
        circle = Gsk.RoundedRect()
        circle.init_from_rect(box, radius)
        snapshot.push_rounded_clip(circle)
        snapshot.append_color(colour(self.colours["foreground"], 0.08), box)
        if self.texture:
            width = 2 * radius * self.texture.get_width() / self.texture.get_height()
            snapshot.save()
            snapshot.translate(Graphene.Point().init(middle, middle - radius))
            snapshot.scale(-1, 1)
            snapshot.append_texture(self.texture, Graphene.Rect().init(-width / 2, 0, width, 2 * radius))
            snapshot.restore()
        snapshot.pop()

        stroke = Gsk.Stroke.new(RING)
        stroke.set_line_cap(Gsk.LineCap.ROUND)
        reach, half = SIDE / 2 - RING / 2 - 1, math.pi / TICKS * 0.55
        for tick in range(TICKS):
            angle = 2 * math.pi * tick / TICKS - math.pi / 2
            start, end = ((middle + reach * math.cos(angle + turn), middle + reach * math.sin(angle + turn)) for turn in (-half, half))
            path = Gsk.PathBuilder()
            path.move_to(*start)
            path.svg_arc_to(reach, reach, 0, False, True, *end)
            shade = self.tone if self.tone else self.colours["accent"] if tick < self.done else None
            snapshot.append_stroke(path.to_path(), stroke, colour(shade) if shade else colour(self.colours["foreground"], 0.18))


class Window(Gtk.ApplicationWindow):
    def __init__(self, application, strings, action, numbers, command):
        super().__init__(application=application, title=strings["face.title"], resizable=False, decorated=False)
        self.strings, self.numbers, self.command = strings, numbers, command
        self.colours = colours()
        self.engine, self.action, self.last = None, action, None

        self.picture = Picture(self.colours)
        self.heading = Gtk.Label(css_classes=["title"], wrap=True, justify=Gtk.Justification.CENTER)
        self.detail = Gtk.Label(css_classes=["detail"], wrap=True, justify=Gtk.Justification.CENTER, yalign=0, height_request=88)
        self.buttons = Gtk.Box(spacing=10, homogeneous=True)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin_top=28, margin_bottom=24, margin_start=28, margin_end=28, width_request=400)
        for part in (self.picture, self.heading, self.detail, self.buttons):
            page.append(part)
        self.set_child(page)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _controller, key, *_: key == Gdk.KEY_Escape and (self.close() or True))
        self.add_controller(keys)
        self.connect("close-request", lambda *_: self.stop())
        if action == "test":
            self.start("test")
        else:
            again = "\n" + strings["face.enroll.again"] if face.enrolled() else ""
            self.show_text(strings["face.enroll.title"], strings["face.enroll.intro"] + again)
            self.show_buttons(("cancel", self.close), ("start", lambda: self.start("enroll")))

    def show_text(self, heading, detail=""):
        # A label that is set again to the same words would be read out again.
        for label, words in ((self.heading, heading), (self.detail, detail)):
            if label.get_label() != words:
                label.set_label(words)

    def show_buttons(self, *buttons):
        """The last one is the one to press next, unless it only cancels."""
        while old := self.buttons.get_first_child():
            self.buttons.remove(old)
        for index, (name, pressed) in enumerate(buttons):
            button = Gtk.Button(label=self.strings[f"face.{name}"], css_classes=["main"] if index == len(buttons) - 1 and name != "cancel" else [])
            button.connect("clicked", lambda _button, pressed=pressed: pressed())
            self.buttons.append(button)
        button.grab_focus()

    def stop(self):
        if self.engine:
            self.engine.close()
            self.engine = None
        return False

    def start(self, action):
        self.stop()
        self.action = action
        self.show_picture(None)
        self.show_text(self.strings["face.waiting"], self.strings["face.waiting.text"])
        self.show_buttons(("cancel", self.close))
        engine = None

        def receive(message, picture):
            # Comes from the engine's thread. Only the newest picture is worth showing.
            if picture is None:
                GLib.idle_add(self.finish, engine, message)
            elif self.last is None:
                self.last = (message, picture)
                GLib.idle_add(self.follow, engine)
            else:
                self.last = (message, picture)

        self.last, self.seen = None, False
        engine = self.engine = face.Engine(action, receive, self.command)

    def show_picture(self, picture, message=None, done=0, tone=None):
        self.picture.texture = picture and Gdk.MemoryTexture.new(
            message["width"], message["height"], Gdk.MemoryFormat.G8, GLib.Bytes.new(picture), message["width"])
        self.picture.done, self.picture.tone = done, tone and self.colours[tone]
        self.picture.queue_draw()

    def follow(self, engine):
        if self.last is None or engine is not self.engine:
            return
        (message, picture), self.last = self.last, None
        hint = message["hint"]
        if self.numbers:
            print(*(f"{name}={message[name]}" for name in ("hint", "step", "done", "size", "light", "turn", "tilt", "score")), flush=True)
        if self.action == "test":
            compared = hint in ("match", "looking", "stranger")
            detail = self.strings["face.score"].format(score=f"{message['score']:.2f}", least=f"{face.LEAST:.2f}") if compared else ""
            self.show_picture(picture, message, tone={"match": "green", "stranger": "red"}.get(hint))
            if not self.seen:
                self.show_buttons(("close", self.close))
        else:
            detail = self.strings["face.progress"].format(step=min(message["step"] + 1, face.STEPS), steps=face.STEPS)
            self.show_picture(picture, message, done=round(message["done"] * TICKS / message["total"]))
        self.seen = True
        self.show_text(self.strings[f"face.hint.{hint}"], detail)

    def finish(self, engine, message):
        if engine is not self.engine:
            return
        self.stop()
        if self.numbers:
            print(message, flush=True)
        if "error" in message:
            self.show_picture(None)
            self.show_text(self.strings["face.error.title"], face.error_text(self.strings, message["error"]))
            self.show_buttons(("cancel", self.close), ("retry", lambda: self.start(self.action)))
            return
        self.show_picture(None, done=TICKS)
        self.show_text(self.strings["face.done.title"], self.strings["face.done.text"] if message.get("room") else "")
        more = [("add", lambda: self.start("add"))] if message.get("room") else []
        self.show_buttons(*more, ("try", lambda: self.start("test")), ("close", self.close))


def run(strings, action, numbers, command):
    application = Gtk.Application(application_id="io.github.winepaster.surface-tools.face")

    def activate(_application):
        if application.get_active_window():
            application.get_active_window().present()
            return
        style = Gtk.CssProvider()
        style.load_from_string(":root {" + "".join(f"--{name}: {value};" for name, value in colours().items()) + "}" + CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), style, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        Window(application, strings, action, numbers, command).present()

    application.connect("activate", activate)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, lambda: [window.close() for window in application.get_windows()] and False)
    return application.run(sys.argv[:1])
