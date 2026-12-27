# Surface Tools

Tablet mode, pen, power and diagnostics for the Surface Pro 11 on [Omarchy](https://omarchy.org):
a `surface-tools` command and a card behind one icon in the bar.

**For the Surface Pro 11 only**, developed on the OLED model (Snapdragon X Elite). The LCD model has another
digitizer and is refused until someone can test it.

## Install

```bash
./install.sh            # links into your home, needs no root
surface-tools doctor    # what works, and what to do about the rest
surface-tools fix show  # what the fixes would write to /etc
surface-tools fix apply # asks for your password
```

`./install.sh --remove` undoes the install, `surface-tools fix revert` the fixes.

## Commands

| Command | Does |
|---|---|
| `doctor` | Checks touch, pen, sensors, the keyboard switch and palm rejection |
| `status [--json] [section]` | Everything the card shows |
| `fix list\|show\|apply\|revert [name]` | `accelerometer`: lets the screen follow the sensor. `palm`: ignores the hand while the pen writes |
| `rotate normal\|left\|right\|inverted\|cw\|ccw\|lock` | Turns the screen, touch and pen, and locks them |
| `rotate auto` | Unlocks |
| `tablet auto\|on\|off` | Follows the keyboard, or forces tablet mode |
| `keyboard show\|hide\|toggle` | The on-screen keyboard |
| `pair pen\|keyboard\|forget-pen` | Runs Omarchy's own pairing tools |
| `power limit on\|off\|once`, `power profile NAME` | Charge limit and power profile |

## How rotation works

`surface-tools.service` turns the screen only while the machine is a tablet, and reads the
accelerometer only then, since reading it keeps waking the sensor DSP. Attaching the keyboard
puts the screen upright and unlocks it. Don't run another auto-rotation tool beside it.

Beside external monitors the panel keeps its position, so a monitor placed below it may overlap
while the screen is upright.

How it learns of the keyboard and the sensor, what has gone wrong before, and how to read its log are in
[docs/rotation.md](docs/rotation.md) (in Traditional Chinese).

## The on-screen keyboard

In tablet mode it comes up when a text field is touched, and goes when the field does. Zhuyin keys
follow fcitx5-chewing on the standard layout, with the candidates above the keys. `中`/`英` switches the
input method, and Ctrl, Alt and Super hold until the next key, so Super then Enter opens a terminal.

It takes fcitx5's on-screen keyboard interface only while the machine is a tablet or the keyboard is
open. Another on-screen keyboard that uses the same interface can't run beside it.

It can't type on the lock screen, at the disk password or into Omarchy's menu.

After an update that adds files to `plugin/`, run `omarchy restart shell`.

## Tests

```bash
tests/run        # everything, at the same time; the keyboard tests use a private fcitx5
tests/look DIR   # pictures of each tab and of the keyboard
```

## Credits

The accelerometer rule and its mount matrix come from
[GeneralPawz/sp11-sensors](https://github.com/GeneralPawz/sp11-sensors) (BSD-3-Clause).
