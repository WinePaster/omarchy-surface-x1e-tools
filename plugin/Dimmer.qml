import QtQuick
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons

// The whole tile is the slider, so a finger cannot miss it. A change by hand also teaches the
// service, which follows the light from there.
Rectangle {
  id: root
  property real value: 0  // 0 to 1, as read
  property bool automatic: false
  property string name: ""
  property string automaticText: ""
  property real held: -1  // What the finger asks for, until a reading catches up.
  readonly property real level: held >= 0 ? held : value
  signal toggled()
  signal settled()

  function letGo() { held = -1 }
  function ask(x) {
    // Never quite off: a black screen cannot be turned back up by looking at it.
    held = Math.max(0.02, Math.min(1, x / width))
    if (!setter.running) push()
  }
  function push() {
    setter.sent = Math.round(held * 100)
    setter.command = ["brightnessctl", "-q", "-c", "backlight", "set", setter.sent + "%"]
    setter.running = true
  }

  Accessible.role: Accessible.Slider
  Accessible.name: name
  radius: Style.space(18)
  color: Util.alpha(Commons.Color.popups.text, 0.09)

  Process {
    id: setter
    property int sent: -1
    onExited: function(exitCode) {
      if (exitCode === 0 && root.held >= 0 && Math.round(root.held * 100) !== sent) root.push()
      else if (!drag.pressed) root.settled()
    }
  }

  // Cut by the tile's own corners at both ends, whatever its width.
  Item {
    width: root.width * root.level
    height: root.height
    clip: true
    Behavior on width { enabled: !drag.pressed; NumberAnimation { duration: Style.duration(200); easing.type: Easing.OutCubic } }
    Rectangle {
      width: root.width; height: root.height
      radius: root.radius
      color: Util.alpha(Commons.Color.popups.text, drag.pressed ? 0.34 : 0.26)
    }
    Rectangle {
      anchors.right: parent.right
      anchors.rightMargin: Style.space(6)
      anchors.verticalCenter: parent.verticalCenter
      width: Style.space(4); height: parent.height * 0.42
      radius: width / 2
      color: Commons.Color.popups.text
      opacity: 0.8
      visible: root.level > 0.12 && root.level < 0.97
    }
  }

  MouseArea {
    id: drag
    anchors.fill: parent
    preventStealing: true
    cursorShape: Qt.PointingHandCursor
    onPressed: function(mouse) { root.ask(mouse.x) }
    onPositionChanged: function(mouse) { if (pressed) root.ask(mouse.x) }
    onReleased: if (!setter.running) root.settled()
  }

  Icon {
    id: sun
    anchors.left: parent.left
    anchors.leftMargin: Style.space(16)
    anchors.verticalCenter: parent.verticalCenter
    text: root.level < 0.34 ? "󰃞" : root.level < 0.67 ? "󰃟" : "󰃠"
  }
  Label {
    anchors.left: sun.right
    anchors.leftMargin: Style.space(10)
    anchors.verticalCenter: parent.verticalCenter
    text: Commons.I18n.formatNumber(Math.round(root.level * 100)) + "%"
    font.pixelSize: Style.font.heading
    font.weight: Font.DemiBold
    font.features: ({ "tnum": 1 })
  }
  Tile {
    anchors.right: parent.right
    anchors.rightMargin: Style.space(10)
    anchors.verticalCenter: parent.verticalCenter
    width: word.implicitWidth + Style.space(24)
    height: parent.height - Style.space(20)
    radius: height / 2
    on: root.automatic
    name: root.automaticText
    onClicked: root.toggled()
    Label {
      id: word
      anchors.centerIn: parent
      text: root.automaticText
      color: parent.ink
      font.weight: Font.DemiBold
    }
  }
}
