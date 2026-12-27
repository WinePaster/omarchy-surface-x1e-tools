import QtQuick
import qs.Commons
import qs.Commons as Commons

Tile {
  id: root
  property string iconText: ""
  property string text: ""
  property real charge: -1  // 0 to 1 draws a ring around the icon.
  property bool alarm: false
  name: text

  Item {
    id: sign
    anchors.horizontalCenter: parent.horizontalCenter
    anchors.alignWhenCentered: false
    y: Style.space(12)
    width: Style.space(38); height: width
    Ring {
      anchors.fill: parent
      visible: root.charge >= 0
      value: Math.max(0, root.charge)
      thickness: Style.space(4)
      tint: root.charge <= 0.2 ? Commons.Color.urgent : Commons.Color.accent
    }
    Icon {
      anchors.centerIn: parent
      text: root.iconText
      color: root.ink
      size: root.charge >= 0 ? Style.font.icon : Style.font.display
    }
    Rectangle {
      visible: root.alarm
      anchors.right: parent.right
      width: Style.space(10); height: width; radius: width / 2
      color: Commons.Color.urgent
    }
  }
  Label {
    anchors.horizontalCenter: parent.horizontalCenter
    anchors.bottom: parent.bottom
    anchors.bottomMargin: Style.space(11)
    width: Math.min(implicitWidth, parent.width - Style.space(10))
    text: root.text
    color: root.ink
    font.pixelSize: Style.font.bodySmall
  }
}
