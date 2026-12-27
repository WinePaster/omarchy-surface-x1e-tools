import QtQuick
import qs.Commons
import qs.Commons as Commons
import "Layout.js" as Layout

// The keys and the strip above them. It only says what was pressed: Service.qml
// has the process that types.
Rectangle {
  id: root

  property bool zhuyin: false
  property string preedit: ""
  property var candidates: ({ items: [], prev: false, next: false, cursor: -1 })
  // On the lock screen: letters, digits and symbols only, straight to the password field.
  property bool locked: false
  // The screen is off, so a touch only wakes it.
  property bool asleep: false
  signal send(string line)
  signal dismissed()
  signal terminal()

  property bool symbols: false
  // "" (off), "once" (until the next key) or "locked".
  property string shift: ""
  property bool ctrl: false
  property bool alt: false
  property bool superKey: false

  readonly property int gap: Style.space(5)
  readonly property int keyHeight: Style.space(52)
  readonly property var layout: Layout.rows(symbols)
  readonly property bool choosing: candidates.items.length > 0

  implicitHeight: strip.height + layout.length * (keyHeight + gap) + gap * 2
  color: Commons.Color.popups.background

  function type(line) { root.send(root.locked ? "raw " + line : line) }
  function dead(key) {
    return root.locked && key.type === "action" && key.value !== "shift" && key.value !== "page"
  }
  function press(key) {
    if (dead(key)) return
    if (key.type === "char") {
      var c = root.shift !== "" ? Layout.shifted(key.value) : key.value
      if (keypad(c)) root.send("key - " + Layout.KEYPAD[c])
      else type("char " + modifiers() + " " + c)
      release()
    } else if (key.type === "key") {
      type("key " + modifiers() + " " + key.value)
      release()
    } else if (key.value === "shift") {
      root.shift = root.shift === "" ? "once" : root.shift === "once" ? "locked" : ""
    } else if (key.value === "ctrl") {
      root.ctrl = !root.ctrl
    } else if (key.value === "alt") {
      root.alt = !root.alt
    } else if (key.value === "super") {
      root.superKey = !root.superKey
    } else if (key.value === "page") {
      root.symbols = !root.symbols
    } else if (key.value === "im") {
      root.send("im")
    } else if (key.value === "terminal") {
      root.terminal()
    } else if (key.value === "hide") {
      root.dismissed()
    }
  }
  function keypad(c) { return root.zhuyin && root.symbols && modifiers() === "-" && Layout.KEYPAD[c] !== undefined }
  function modifiers() {
    var held = []
    if (root.ctrl) held.push("ctrl")
    if (root.alt) held.push("alt")
    if (root.superKey) held.push("super")
    return held.length ? held.join(",") : "-"
  }
  function release() {
    if (root.shift === "once") root.shift = ""
    root.ctrl = false
    root.alt = false
    root.superKey = false
  }
  function label(key) {
    if (key.value === "page") return root.symbols ? (root.zhuyin ? "ㄅㄆㄇ" : "ABC") : "?#+"
    if (key.value === "im") return root.zhuyin ? "中" : Commons.I18n.language.startsWith("zh") ? "英" : "EN"
    if (key.type !== "char") return key.label
    if (key.value === " ") return root.zhuyin ? "新酷音" : "English"
    if (root.zhuyin && root.shift === "" && !root.symbols && Layout.ZHUYIN[key.value]) return Layout.ZHUYIN[key.value]
    var c = root.shift !== "" ? Layout.shifted(key.value) : key.value
    return root.zhuyin && !keypad(c) && Layout.PUNCTUATION[c] ? Layout.PUNCTUATION[c] : c
  }
  // The other thing a key is known by, small in its corner.
  function hint(key) {
    if (key.type !== "char" || key.value === " " || root.symbols || !root.zhuyin || root.shift !== "") return ""
    return Layout.ZHUYIN[key.value] ? key.value.toUpperCase() : ""
  }
  function lit(key) {
    return key.type === "action" && ((key.value === "shift" && root.shift !== "") || (key.value === "ctrl" && root.ctrl)
      || (key.value === "alt" && root.alt) || (key.value === "super" && root.superKey) || (key.value === "page" && root.symbols))
  }

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  // What is being written, and what it could become.
  Item {
    id: strip
    x: root.gap
    y: root.gap
    width: parent.width - root.gap * 2
    height: Style.space(46)

    PlainText {
      id: writing
      anchors.verticalCenter: parent.verticalCenter
      width: Math.min(implicitWidth, parent.width * 0.3)
      elide: Text.ElideLeft
      text: root.preedit
      font.pixelSize: Style.font.subtitle
      font.underline: true
    }
    ListView {
      id: choices
      anchors.left: writing.right
      anchors.leftMargin: root.preedit === "" ? 0 : Style.space(12)
      anchors.right: pages.left
      anchors.rightMargin: root.gap
      height: parent.height
      orientation: ListView.Horizontal
      spacing: root.gap
      clip: true
      model: root.candidates.items
      delegate: Rectangle {
        id: choice
        required property string modelData
        required property int index
        width: Math.max(height, text.implicitWidth + Style.space(22))
        height: choices.height
        radius: Style.cornerRadius
        color: tap.pressed || index === root.candidates.cursor
          ? Commons.Color.menu.selectedBackground : "transparent"
        PlainText { id: text; anchors.centerIn: parent; text: choice.modelData; font.pixelSize: Style.font.subtitle }
        TapHandler { id: tap; onTapped: root.send("select " + choice.index) }
      }
    }
    Row {
      id: pages
      anchors.right: parent.right
      height: parent.height
      spacing: root.gap
      TouchButton {
        visible: root.zhuyin && !root.choosing
        text: strings.t("keyboard.choose")
        onClicked: root.send("key - Down")
      }
      TouchButton {
        visible: root.choosing
        enabled: root.candidates.prev
        opacity: enabled ? 1 : 0.4
        text: "‹"
        onClicked: root.send("prev")
      }
      TouchButton {
        visible: root.choosing
        enabled: root.candidates.next
        opacity: enabled ? 1 : 0.4
        text: "›"
        onClicked: root.send("next")
      }
    }
  }

  Column {
    id: board
    anchors.top: strip.bottom
    anchors.topMargin: root.gap
    x: root.gap
    width: parent.width - root.gap * 2
    spacing: root.gap

    Repeater {
      id: rowItems
      model: root.layout
      delegate: Row {
        id: row
        required property var modelData
        readonly property real unit: (board.width - root.gap * (modelData.length - 1))
          / modelData.reduce(function(sum, key) { return sum + key.units }, 0)
        property alias keys: keyItems
        width: board.width
        height: root.keyHeight
        spacing: root.gap
        Repeater {
          id: keyItems
          model: row.modelData
          delegate: Rectangle {
            id: cap
            required property var modelData
            property int fingers: 0
            width: row.unit * modelData.units
            height: root.keyHeight
            radius: Style.cornerRadius
            opacity: root.dead(modelData) ? 0.3 : 1
            color: fingers > 0 || root.lit(modelData)
              ? Style.selectedFillFor(Commons.Color.popups.text, Commons.Color.accent)
              : Util.alpha(Commons.Color.popups.text, modelData.type === "char" ? 0.1 : 0.05)
            PlainText {
              anchors.centerIn: parent
              text: root.label(cap.modelData)
              font.pixelSize: cap.modelData.type === "char" && cap.modelData.value !== " " ? Style.font.title : Style.font.body
              opacity: cap.modelData.value === " " ? 0.6 : 1
              color: cap.modelData.value === "shift" && root.shift === "locked" ? Commons.Color.accent : Commons.Color.popups.text
            }
            PlainText {
              anchors.right: parent.right
              anchors.top: parent.top
              anchors.margins: Style.space(5)
              text: root.hint(cap.modelData)
              font.pixelSize: Style.font.caption
              opacity: 0.5
            }
          }
        }
      }
    }
  }

  // One area for all keys, so two thumbs can overlap: each finger keeps the key it landed on.
  MultiPointTouchArea {
    anchors.fill: board
    maximumTouchPoints: 5
    property var held: ({})

    function keyAt(x, y) {
      var row = rowItems.itemAt(Math.floor(y / (root.keyHeight + root.gap)))
      if (!row) return null
      for (var i = 0; i < row.keys.count; i++) {
        var item = row.keys.itemAt(i)
        // Half the gap belongs to each neighbour: no dead spots between keys.
        if (x < item.x + item.width + root.gap / 2) return item
      }
      return null
    }
    function lift(points) {
      points.forEach(function(point) {
        var item = held[point.pointId]
        if (!item) return
        item.fingers = Math.max(0, item.fingers - 1)
        delete held[point.pointId]
      })
      repeat.stop()
    }

    onPressed: function(points) {
      if (root.asleep) return
      points.forEach(function(point) {
        var item = keyAt(point.x, point.y)
        if (!item) return
        var key = item.modelData
        repeat.stop()
        if (key.repeats) {
          repeat.key = key
          repeat.interval = 400
          repeat.start()
        }
        // Changing the page replaces the keys, so nothing may hold on to this one.
        if (key.value !== "page") {
          item.fingers++
          held[point.pointId] = item
        }
        root.press(key)
      })
    }
    onReleased: function(points) { lift(points) }
    onCanceled: function(points) { lift(points) }
  }

  Timer {
    id: repeat
    property var key: null
    repeat: true
    onTriggered: { interval = 45; root.press(key) }
  }
  function reset() { repeat.stop(); release(); shift = ""; symbols = false }
  onVisibleChanged: if (!visible) reset()
  onLockedChanged: reset()
}
