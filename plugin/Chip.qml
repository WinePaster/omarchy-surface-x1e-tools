import QtQuick
import qs.Commons

// A button on the inner pages, tall enough for a finger.
Tile {
  id: root
  property string iconText: ""
  property string text: ""
  property bool selected: false
  on: selected
  name: text
  radius: Style.space(12)
  implicitWidth: words.implicitWidth + Style.space(28)
  implicitHeight: Style.space(42)

  Row {
    id: words
    anchors.centerIn: parent
    spacing: Style.space(7)
    Icon {
      visible: root.iconText !== ""
      anchors.verticalCenter: parent.verticalCenter
      text: root.iconText
      color: root.ink
      size: Style.font.icon
    }
    Label {
      anchors.verticalCenter: parent.verticalCenter
      width: Math.min(implicitWidth, root.width - Style.space(root.iconText === "" ? 12 : 36))
      text: root.text
      color: root.ink
      font.weight: root.selected ? Font.DemiBold : Font.Normal
    }
  }
}
