import QtQuick
import qs.Commons

Item {
  id: root
  property string label: ""
  property string value: ""
  width: parent ? parent.width : 0
  implicitHeight: Math.max(name.implicitHeight, reading.implicitHeight)

  Label {
    id: name
    anchors.left: parent.left
    width: parent.width - reading.width - Style.space(12)
    text: root.label
    opacity: 0.78
  }
  Label {
    id: reading
    anchors.right: parent.right
    anchors.baseline: name.baseline
    width: Math.min(implicitWidth, root.width * 0.65)
    text: root.value
  }
}
