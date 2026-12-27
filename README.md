# Surface Tools

[繁體中文](README.zh-TW.md)

Makes a Surface Pro 11 feel at home on [Omarchy](https://omarchy.org): tablet mode, an on-screen keyboard, brightness
that follows the light, dictation that stays on the machine, and one card in the bar for all of it.

![The card: its first page, power, and dictation](preview.webp)

> [!WARNING]
> **Face unlock is experimental.** A photograph on paper did not pass in one short try, and nobody has tried yet
> whether another person opens the lock screen. It is off until you turn it on, and the password always works. Leave it off where that matters.

## What it does

- **Tablet mode**: take the keyboard off and the screen, touch and pen turn with the machine. Put it back and all is upright.
- **On-screen keyboard**: comes up when you touch a text field, and types on the lock screen too.
- **Brightness**: follows the light in the room, and learns from every change you make by hand.
- **Battery**: charge limit, power profile, and 60 Hz while unplugged.
- **Dictation**: hold Right Alt and talk. The speech model runs on the machine; nothing is uploaded.
- **Pen and keyboard**: pairing and battery, and no stray marks from your hand while you write.
- **Diagnosis**: says what is not working, and offers the repair.

![The on-screen keyboard](docs/pictures/keyboard.en.webp)

Where fcitx5-chewing is the input method, the keys become Zhuyin. The card and the command speak English and
Traditional Chinese, whichever is picked in Omarchy.

## What it needs

- A **Surface Pro 11 with the OLED screen** (Snapdragon X Elite). It refuses to run on anything else: the LCD model has
  another digitizer, and nobody has tested it.
- **Omarchy**, with the Surface packages it has for this machine.
- For dictation, 1.5 GB for the speech model. For face unlock, a 64 MB download.

It has been used on one machine so far. Reports from others are welcome.

## Install

```bash
omarchy plugin add https://github.com/WinePaster/omarchy-surface-x1e-tools --enable
```

Then open the card in the bar and press **Finish installing**: Omarchy only adds the plugin, and this puts the command and the service beside it.
Or keep the folder where you like, which does both at once:

```bash
git clone https://github.com/WinePaster/omarchy-surface-x1e-tools
cd omarchy-surface-x1e-tools && ./install.sh
```

`install.sh` makes links from your home to this folder, so keep the folder, and starts a user service. `surface-tools doctor` says what
else there is to do. Dictation and face unlock are installed from the card, if you want them.

To update: `git pull && ./install.sh` in that folder. Omarchy's copy is in `~/.config/omarchy/plugins/omarchy-surface-x1e-tools`;
`omarchy plugin update` brings it the new version, and its `install.sh` starts that.

## What it changes on your system

The installer and daily use need no root. These ask for your password first:

| What | Writes to |
|---|---|
| `surface-tools fix apply` | Two small files in `/etc`: the accelerometer and palm rejection. `fix show` prints them first |
| `surface-tools face install` | `/usr/local/lib/surface-tools`, and the saved faces in `/var/lib/surface-tools` |
| `surface-tools face lock on` | `/etc/pam.d/omarchy-lock-fingerprint`, a service in `/etc/systemd/system`, and `/usr/local/bin/fprintd-list` |
| Pairing a keyboard or pen | Nothing of ours: it runs Omarchy's own tools |

Dictations are kept on the machine, text and sound, in `~/.local/state/surface-tools`. How many is up to you.
Problem reports never need them: `surface-tools status --json` prints the last few, so don't post its output.

## Remove it completely

```bash
surface-tools face lock off && surface-tools face uninstall   # if you installed face unlock
surface-tools fix revert                                      # if you applied the fixes
./install.sh --remove                                         # in the folder it was installed from
omarchy plugin remove omarchy-surface-x1e-tools               # if "omarchy plugin add" brought it
rm -r ~/.local/share/surface-tools ~/.local/state/surface-tools ~/.config/surface-tools
```

Keep to this order: without its folder the plugin can't take back its links. The last line deletes the speech model, **every dictation you kept** and your word list.

## More

- [How everything works, all commands, and the tests](docs/guide.md)
- [Report a problem or suggest something](https://github.com/WinePaster/omarchy-surface-x1e-tools/issues/new/choose)

This is a personal project, not made or endorsed by Microsoft, Qualcomm or Omarchy.

## License

[MIT](LICENSE), except for the accelerometer rule below.

## Credits

The accelerometer rule and its mount matrix come from
[GeneralPawz/sp11-sensors](https://github.com/GeneralPawz/sp11-sensors), under its
[BSD-3-Clause license](LICENSES/sp11-sensors.txt).

Dictation uses [transcribe.cpp](https://github.com/handy-computer/transcribe.cpp) (MIT),
[Qwen3-ASR](https://huggingface.co/Qwen/Qwen3-ASR-1.7B) (Apache-2.0) and
[Silero VAD](https://github.com/snakers4/silero-vad) (MIT).

Face recognition uses [ncnn](https://github.com/Tencent/ncnn) (BSD-3-Clause) and, from the
[OpenCV Zoo](https://github.com/opencv/opencv_zoo), YuNet (MIT) and SFace (Apache-2.0). None of all these is in this repository.
