import QtQuick
import qs.Commons
import qs.Commons as Commons

// A block of the card. It has no frame: only its shade sets it apart, and only what is on is coloured.
Rectangle {
  id: root

  property bool on: false
  property bool tappable: true
  property string name: ""  // What a screen reader calls it.
  readonly property color ink: on ? Commons.Color.background : Commons.Color.popups.text
  signal clicked()

  Accessible.role: tappable ? Accessible.Button : Accessible.Grouping
  Accessible.name: name
  Accessible.onPressAction: if (tappable) clicked()

  radius: Style.space(18)
  color: on ? Commons.Color.accent
    : Util.alpha(Commons.Color.popups.text, touch.pressed && tappable ? 0.17 : touch.containsMouse && tappable ? 0.13 : 0.09)
  scale: touch.pressed && tappable ? 0.97 : 1
  Behavior on color { ColorAnimation { duration: Style.duration(160) } }
  Behavior on scale { NumberAnimation { duration: Style.duration(140); easing.type: Easing.OutCubic } }

  MouseArea {
    id: touch
    anchors.fill: parent
    hoverEnabled: true
    enabled: root.tappable
    cursorShape: root.tappable ? Qt.PointingHandCursor : Qt.ArrowCursor
    onClicked: root.clicked()
  }
}
