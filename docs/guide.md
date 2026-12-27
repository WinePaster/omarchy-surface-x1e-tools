# Surface Tools in detail

[繁體中文](guide.zh-TW.md) · [Back to the README](../README.md)

## Commands

`surface-tools help`, or `surface-tools help COMMAND`, tells the same in the language picked in Omarchy.

| Command | Does |
|---|---|
| `doctor` | Checks touch, pen, sensors, the keyboard switch, palm rejection, the cameras, the microphone, and face unlock where it is on: that opens the infrared camera for a moment, which the card does not |
| `status [--json] [section]` | Everything the card shows |
| `fix list\|show\|apply\|revert [name]` | `accelerometer`: lets the screen follow the sensor. `palm`: ignores the hand while the pen writes. `fix apply microphone` unmutes it, and `fix apply cameras` has WirePlumber look for the front and back camera again, which interrupts sound for a moment |
| `rotate normal\|left\|right\|inverted\|cw\|ccw\|lock` | Turns the screen, touch and pen, and locks them |
| `rotate auto` | Unlocks |
| `tablet auto\|on\|off` | Follows the keyboard, or forces tablet mode |
| `keyboard show\|hide\|toggle` | The on-screen keyboard |
| `dictation on\|superwhisper\|off` | What Omarchy's dictation keys reach: our own service, Superwhisper with its text converted, or Superwhisper alone |
| `dictation start\|stop\|toggle\|cancel` | Records, and pastes what was said |
| `dictation enter` | Presses Enter, for a pen's button: ends a recording first, and waits for its text |
| `dictation window` | What was dictated, the names and terms to know, and the settings |
| `dictation again`, `history`, `import` | Pastes the last text again; prints them all; takes over Superwhisper's records |
| `dictation transcribe FILE` | Prints the text of a sound or video file |
| `dictation words` | Opens the file of names and terms in the editor |
| `face install\|enroll\|test\|remove` | Learns your face with the infrared camera and tries whether it knows you |
| `face lock on\|off` | Lets your face open the lock screen |
| `pair pen\|keyboard\|forget-pen` | Runs Omarchy's own pairing tools |
| `power limit on\|off\|once`, `power profile NAME` | Charge limit and power profile |

## How rotation works

`surface-tools.service` turns the screen only while the machine is a tablet, and reads the
accelerometer only then, since reading it keeps waking the sensor DSP. Attaching the keyboard
puts the screen upright and unlocks it. Don't run another auto-rotation tool beside it.

Beside external monitors the panel keeps its position, so a monitor placed below it may overlap
while the screen is upright.

How it learns of the keyboard and the sensor, what has gone wrong before, and how to read its log are in
[rotation.md](rotation.md) (in Traditional Chinese).

## The on-screen keyboard

In tablet mode it comes up when a text field is touched, and goes when the field does. Zhuyin keys
follow fcitx5-chewing on the standard layout, with the candidates above the keys. `中`/`英` (`EN` where
the display language is not Chinese) switches the input method, and Ctrl, Alt and Super hold until the next key, so Super then Enter opens a terminal.
The key right of the space bar drops down the same terminal as Super + `, and puts it away.

It takes fcitx5's on-screen keyboard interface only while the machine is a tablet or the keyboard is
open. Another on-screen keyboard that uses the same interface can't run beside it.

On the lock screen it is always up while the machine is a tablet, and only types: no Zhuyin, Ctrl, Alt
or Super. Omarchy's lock screen is not changed. A Hyprland layer rule, `above_lock`, puts the keyboard
above it; any program of yours that names its layer `surface-tools-keyboard` would get the same place.
This needs the icon in the bar, which is where Omarchy tells the plugin about the lock.

It can't type at the disk password or into Omarchy's menu.

After an update that adds files to `plugin/`, run `omarchy restart shell`.

## The pen's button

The button of a paired Slim Pen sends Super with F20 (once), F19 (twice) and F18 (held), as `code:198`, `197` and
`196`. What they do is up to your `~/.config/hypr/bindings.lua`. While the card is open, `surface_tools_card` is true
in Hyprland's Lua, so one press can close it and start a dictation otherwise:

```lua
o.bind("SUPER + code:196", "Surface Tools", "omarchy-shell -q shell toggle omarchy-surface-x1e-tools")
o.bind("SUPER + code:198", "Close Surface Tools, or dictate", function()
  if surface_tools_card then
    surface_tools_card = false
    hl.exec_cmd("omarchy-shell -q shell hide omarchy-surface-x1e-tools")
  else
    hl.exec_cmd("omarchy-dictation toggle")
  end
end)
```

## Brightness and refresh rate

`surface-tools brightness auto` has the panel follow the light in the room. It starts from the brightness you have, and
learns: change the brightness by hand, leave it for 3 seconds, and that is what this much light gets from then on. More
light never makes the screen darker. `manual` stops it, and `forget` drops what was learned
(`~/.local/state/surface-tools/brightness.json`). The light sensor is held only while the screen is lit.

`surface-tools power refresh on` slows the panel to 60 Hz on battery and brings the former rate back on power. It is applied
live, so the rate picked in Omarchy stays what it is. Both are off at first, and are on the card: brightness on its first page, the rate under the battery.

## Dictation

```bash
surface-tools dictation install
```

This is also a button in the Dictation page of the card while the model is missing. `install.sh` does not do it. It
gets the speech model (1.5 GB) and builds its engine, into `~/.local/share/surface-tools`, then takes over
Omarchy's dictation keys and stops Superwhisper's service, as `dictation on` does. When it is interrupted,
the download goes on where it stopped.

Hold Right Alt and talk, or press Alt+Space to start and again to stop; Escape drops the recording.
The text is pasted where the cursor is, in Taiwan's characters, words and punctuation. Everything
happens on this machine, and the microphone is open only while recording. While it is muted, nothing is recorded and the
screen says so.

While it records, light around the window that will get the text swells with your voice, and runs round
faster while the words are written. It is part of the plugin (`Dictation.qml`, `Glow.qml`); without the
plugin, Omarchy's on-screen display says the same in words.

`surface-tools-dictation.service` keeps Qwen3-ASR 1.7B loaded in transcribe.cpp, on the CPU. Silero VAD
listens along: silence never reaches the model, which would make words up, and a long dictation is
written down part by part at its pauses, so only the last part is left to wait for.

`~/.config/surface-tools/words.txt` lists names and terms, one a line; `heard => meant` replaces what is
still wrong.

Dictations are kept in `~/.local/state/surface-tools`, the text in `dictations.db` (SQLite) and the sound in
`sound/` (FLAC, about 1 MB a minute). "Dictation settings" in the card opens a window where they can be
searched, played, corrected and deleted, and recordings imported. A correction keeps the first text and
offers to become a rule in `words.txt`. The window has a tab for that file, and one for how much is kept:
at first 5000 dictations.

That window is a web page (`surface_tools/history.html`) that `history.py` serves on 127.0.0.1 only while it
is open, to the holder of a key that is new each time, so other web sites cannot read it.

Where Superwhisper is installed, `surface-tools dictation superwhisper` goes back to it, as does the Dictation page of the card. It
writes Chinese in Simplified, so its own pasting is turned off and `surface-tools.service` converts and
pastes each text; `dictation off` leaves it alone altogether.

Recording and recognition are in `surface_tools/listen.py`, the text in `text.py`, and the choice between
the two programs in `dictation.py`.

The power key and the system menu are set in your own files, `~/.config/hypr/bindings.lua` and
`~/.config/omarchy/extensions/omarchy-menu.jsonc`, which the installer leaves alone.

## Face recognition (experimental)

```bash
surface-tools face install   # builds the engine, asks for your password
surface-tools face enroll    # opens a window that tells you what to do
```

`face enroll` keeps 20 samples of the
face from a few sides, and up to three looks, such as with and without glasses. They are lists of numbers, not
pictures, in `/var/lib/surface-tools/face`, which only root can read; they are not encrypted beyond the disk's own
encryption.

The engine (`face/`, C++) runs as root, because the infrared light and the saved faces are root's, and the window
(`surface_tools/face_window.py`) gets only pictures to show. It uses a route of its own to the infrared camera,
and refuses when that is taken. The sensor meters the whole picture and burns out a face before a dark room, so the
engine moves the sensor's exposure compensation until the face is right. The driver takes that only while the
sensor streams.

YuNet finds the face and SFace compares it, both in ncnn at full precision: at half precision the results
differ from those of the published models. A face is the enrolled one from a likeness of 0.6 (SFace's authors
use 0.363). `--numbers` prints what is measured.

### The lock screen

`surface-tools face lock on` lets the face open Omarchy's lock screen, `off` stops that, as does the Settings page of the card; it is
off at first. **It is experimental: a photograph
on paper did not pass in one short try, and nobody has tried yet whether another person opens it.** The password always works, and is the only
way for `sudo` and the disk.

Omarchy's lock screen is not changed. It has a second way in, meant for fingerprints: `/etc/pam.d/omarchy-lock-fingerprint`,
used when `fprintd-list` names a finger. `face lock on` writes that file and an `fprintd-list` in `/usr/local/bin`,
so the lock screen shows a fingerprint where it means a face. It refuses where a real reader is set up. PAM asks
`surface-tools-face@.service`, which starts for each question, looks for up to 5 seconds, and says yes or no.

The camera is on only while the lock screen is lit. A face counts from the first touch after 2 quiet seconds, or from 10
seconds after locking, since whoever locks it still sits before it; the plugin (`FaceLock.qml`) keeps that time, so without the icon in
the bar only the password works. After five strangers it takes the password too. Faces are found whichever way up the
machine is held.

Above the password the logo of Omarchy's screensaver (`~/.config/omarchy/branding/screensaver.txt`) shows how the look goes
(`FaceScene.qml`). The unlocking plays over the desktop, so nobody waits for it, and it stands still where Hyprland's
animations are off.

## Tests

```bash
tests/clean_install DIR  # installs and removes it as a new user would, in a sandbox; "DIR added" by "omarchy plugin add"
tests/run        # everything, at the same time; the keyboard tests use a private fcitx5
tests/lock DIR   # types on a real lock screen, in a Hyprland on a hidden workspace of this one
tests/console DIR  # window sizes beside the keyboard, in the same way
tests/window DIR # uses the history window in a Chrome that shows nothing
tests/face_lock DIR    # Omarchy's lock screen with a face as its second way in, as tests/lock does it
tests/face_window DIR  # pictures of the face window, with an engine that pretends
tests/card       # taps on the card, with a slow pretended machine
tests/tiles DIR  # pictures of the card over the wallpaper, then taps and drags on it, as tests/lock does it
                 # SAMPLE=en or SAMPLE=zh-TW takes the pictures with made-up data, for this repository
tests/look DIR   # pictures of each page of the card and of the keyboard
```
