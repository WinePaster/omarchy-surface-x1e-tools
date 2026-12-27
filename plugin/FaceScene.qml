import QtQuick
import QtQuick.Effects
import Quickshell
import qs.Commons
import qs.Commons as Commons

// Omarchy's logo above the password, in letters, as its screensaver plays with it: it is deciphered when
// the screen locks ("rest"), falls apart under a beam while the camera looks ("look"), and comes together
// for the right face ("yes"), when the whole screen crumbles away from the middle. "no" is for the wrong one.
Item {
  id: root

  property string mood: "rest"
  property string words: ""
  // Where the logo and its words end, above the password.
  property real floor: height / 2 - 46
  signal done()

  readonly property bool moving: visible && !Style.reduceMotion
  readonly property var rows: {
    const lines = (own.text.trim() ? own.text : logo.text).replace(/\s+$/, "").split("\n")
    const wide = Math.max(1, ...lines.map(line => Array.from(line).length))
    return lines.map(line => Array.from(line.padEnd(wide)))
  }
  readonly property int columns: rows[0].length
  readonly property var luck: rows.map(row => row.map(() => Math.random()))
  readonly property string letters: "01<>/|=+*#%&$?░▒▓▌▐▀▄"
  readonly property color ink: mood === "no" ? Commons.Color.urgent : Commons.Color.lock.text
  property double since: 0

  WatchedFile { id: own; path: Quickshell.env("HOME") + "/.config/omarchy/branding/screensaver.txt" }
  WatchedFile { id: logo; path: (Quickshell.env("OMARCHY_PATH") || "/usr/share/omarchy") + "/logo.txt" }

  function begin() {
    root.since = Date.now()
    if (mood === "no" && moving) shake.restart()
    draw()
    if (mood === "yes" && !moving) done()
  }
  onMoodChanged: begin()
  onVisibleChanged: if (visible) begin()
  onMovingChanged: draw()
  onRowsChanged: draw()
  Timer { interval: 33; repeat: true; running: root.moving; onTriggered: root.draw() }

  function noise() { return letters[Math.floor(Math.random() * letters.length)] }

  // Every letter goes to one of three layers: faint, plain, or bright.
  function draw() {
    const t = Date.now() - since
    const middle = columns / 2, high = rows.length / 2
    const beam = t / 750 % 2, right = beam < 1
    const at = (right ? beam : 2 - beam) * (columns + 8) - 4
    const gleam = (t - 1100) % 3200 / 1100 * (columns + 30) - 15
    let faint = "", plain = "", bright = ""
    for (let y = 0; y < rows.length; y++) {
      for (let x = 0; x < columns; x++) {
        const letter = rows[y][x], chance = luck[y][x]
        let f = " ", p = " ", b = " "
        if (letter !== " ") {
          if (!moving) {
            p = letter
          } else if (mood === "look") {
            const behind = right ? at - x : x - at
            if (behind >= 0 && behind < 2.5) b = letter
            else if (behind >= 0 && behind < 12 + chance * 14) p = letter
            else f = noise()
          } else if (mood === "yes") {
            const far = Math.hypot((x - middle) / middle, (y - high) / high / 2) + chance * 0.15
            const gone = (t - 720) / 330 - chance
            if (gone > 0) b = gone < 0.12 ? "▒" : gone < 0.22 ? "░" : " "
            else if (far < t / 200) b = letter
            else p = noise()
          } else if (mood === "no") {
            if (t < 450 && Math.random() < 0.45) p = noise()
            else p = letter
          } else {
            const age = t - x / columns * 350 - chance * 350
            if (age > 170) {
              if (t > 1100 && Math.abs(gleam - x - y) < 4) p = letter
              else f = letter
            } else if (age > 0) b = noise()
          }
        }
        faint += f; plain += p; bright += b
      }
      faint += "\n"; plain += "\n"; bright += "\n"
    }
    faintly.text = faint; plainly.text = plain; brightly.text = bright
    if (mood === "yes" && moving) {
      crumble(t)
      if (t > 1200) done()
    }
  }

  // The curtain of blocks that covers the screen as the lock goes, and opens from the middle.
  // The blocks overlap by a hair, since the desktop would shine through between them.
  readonly property int stepX: Math.floor(block.advanceWidth - 0.5)
  readonly property int stepY: Math.floor(block.height) - 1
  readonly property int across: Math.ceil(width / stepX)
  readonly property int down: Math.ceil(height / stepY)
  readonly property var grain: Array.from({ length: Math.max(1, across * down) }, () => Math.random())
  function crumble(t) {
    const open = (t - 170) / 480
    whole.visible = open <= 0
    if (open <= 0) { curtain.text = ""; return }
    let text = ""
    for (let y = 0; y < down; y++) {
      for (let x = 0; x < across; x++) {
        const far = Math.hypot(x / across * 2 - 1, y / down * 2 - 1) / 1.42
        const gone = open * 1.45 - far - grain[y * across + x] * 0.25
        text += gone < 0 ? "█" : gone < 0.06 ? "▓" : gone < 0.12 ? "▒" : gone < 0.18 ? "░" : " "
      }
      text += "\n"
    }
    curtain.text = text
  }

  // Whole pixels, and less than a block fills (its height comes rounded up), or lines show between the letters.
  readonly property int pace: Math.max(1, Math.floor(cell.advanceWidth))
  readonly property int rise: Math.max(1, Math.floor(cell.tightBoundingRect.height) - 1)
  TextMetrics { id: cell; font.family: Style.font.family; font.pixelSize: root.letter; text: "█" }
  readonly property int letter: Math.max(4, Math.min(15, Math.floor(root.width * 0.8 / root.columns / 0.6)))
  TextMetrics { id: block; font.family: Style.font.family; font.pixelSize: 26; text: "█" }
  component Letters: Text {
    textFormat: Text.PlainText
    font.family: Style.font.family
  }

  Item {
    anchors.fill: parent
    visible: root.mood === "yes" && root.moving
    Rectangle { id: whole; anchors.fill: parent; color: Commons.Color.background }
    Letters {
      id: curtain
      font.pixelSize: 26
      font.letterSpacing: root.stepX - block.advanceWidth
      lineHeightMode: Text.FixedHeight
      lineHeight: root.stepY
      color: Commons.Color.background
    }
  }

  Item {
    id: stage
    anchors.horizontalCenter: parent.horizontalCenter
    y: root.floor - height
    width: root.pace * root.columns + 48
    height: root.rise * root.rows.length + label.implicitHeight + 60

    transform: Translate { id: aside }
    // Keeps the letters apart from any wallpaper, without a box behind them.
    layer.enabled: true
    layer.effect: MultiEffect {
      shadowEnabled: true
      shadowColor: Commons.Color.background
      shadowBlur: 1
      blurMax: 24
      shadowOpacity: 0.75
    }
    // As the password's own shake.
    SequentialAnimation {
      id: shake
      NumberAnimation { target: aside; property: "x"; to: -14; duration: 45; easing.type: Easing.OutQuad }
      NumberAnimation { target: aside; property: "x"; to: 12; duration: 65; easing.type: Easing.InOutSine }
      NumberAnimation { target: aside; property: "x"; to: -8; duration: 55; easing.type: Easing.InOutSine }
      NumberAnimation { target: aside; property: "x"; to: 4; duration: 45; easing.type: Easing.InOutSine }
      NumberAnimation { target: aside; property: "x"; to: 0; duration: 40; easing.type: Easing.OutQuad }
    }

    component Logo: Letters {
      x: 24; y: 24
      font.pixelSize: root.letter
      font.letterSpacing: root.pace - cell.advanceWidth
      lineHeightMode: Text.FixedHeight
      lineHeight: root.rise
    }
    // As one picture, or the rows would show where they overlap.
    Logo { id: faintly; color: root.ink; opacity: 0.45; layer.enabled: true }
    Logo { id: plainly; color: root.ink }
    Logo { id: brightly; color: Commons.Color.accent }
    PlainText {
      id: label
      visible: root.mood !== "yes"
      anchors.horizontalCenter: parent.horizontalCenter
      anchors.bottom: parent.bottom
      anchors.bottomMargin: 24
      text: root.words
      color: Commons.Color.lock.text
      font.pixelSize: Style.font.heading
    }
  }
}
