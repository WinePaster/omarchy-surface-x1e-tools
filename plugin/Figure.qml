import QtQuick
import QtQuick.Shapes
import qs.Commons
import qs.Commons as Commons

// The machine as it is used now: with its keyboard, or without it and turned the way it is held.
Item {
  id: root
  property bool tablet: false
  property string rotation: "normal"
  readonly property var angles: ({ normal: 0, left: -90, right: 90, inverted: 180 })

  Rectangle {
    id: screen
    width: root.height * 0.98
    height: width * 2 / 3
    anchors.horizontalCenter: parent.horizontalCenter
    y: root.tablet ? (root.height - height) / 2 : 0
    radius: Style.space(7)
    color: "#08080b"
    border.width: 1
    border.color: Util.alpha(Commons.Color.popups.text, 0.35)
    rotation: root.tablet ? root.angles[root.rotation] || 0 : 0
    Behavior on y { NumberAnimation { duration: Style.duration(260); easing.type: Easing.OutCubic } }
    Behavior on rotation { RotationAnimation { duration: Style.duration(260); direction: RotationAnimation.Shortest; easing.type: Easing.OutCubic } }

    Rectangle {
      anchors.fill: parent
      anchors.margins: Style.space(4)
      radius: Style.space(3)
      gradient: Gradient {
        orientation: Gradient.Horizontal
        GradientStop { position: 0; color: Qt.darker(Commons.Color.accent, 1.9) }
        GradientStop { position: 1; color: Commons.Color.accent }
      }
      // The bar at the top shows which way is up.
      Rectangle {
        x: Style.space(4); y: Style.space(3)
        width: parent.width - x * 2; height: Style.space(2)
        radius: height / 2
        color: Util.alpha("#ffffff", 0.55)
      }
    }
  }

  Shape {
    id: keys
    width: screen.width * 1.24
    height: root.height * 0.27
    anchors.horizontalCenter: parent.horizontalCenter
    y: screen.height + Style.space(2) + (root.tablet ? Style.space(10) : 0)
    opacity: root.tablet ? 0 : 1
    preferredRendererType: Shape.CurveRenderer
    Behavior on opacity { NumberAnimation { duration: Style.duration(180) } }
    Behavior on y { NumberAnimation { duration: Style.duration(260); easing.type: Easing.OutCubic } }
    readonly property real lean: (width - screen.width) / 2

    ShapePath {
      strokeWidth: Style.space(3)
      strokeColor: fillColor
      joinStyle: ShapePath.RoundJoin
      fillColor: Qt.tint(Commons.Color.background, Util.alpha(Commons.Color.popups.text, 0.34))
      startX: keys.lean; startY: Style.space(2)
      PathLine { x: keys.width - keys.lean; y: Style.space(2) }
      PathLine { x: keys.width - Style.space(2); y: keys.height - Style.space(2) }
      PathLine { x: Style.space(2); y: keys.height - Style.space(2) }
      PathLine { x: keys.lean; y: Style.space(2) }
    }
    Repeater {
      model: 3
      Rectangle {
        required property int index
        readonly property real along: 0.2 + index * 0.19
        anchors.horizontalCenter: parent.horizontalCenter
        y: keys.height * along
        width: keys.width - 2 * keys.lean * (1 - along) - Style.space(12)
        height: Style.space(2)
        radius: 1
        color: Util.alpha(Commons.Color.background, 0.75)
      }
    }
    Rectangle {
      anchors.horizontalCenter: parent.horizontalCenter
      y: keys.height * 0.75
      width: keys.width * 0.28; height: keys.height * 0.14
      radius: 1
      color: Util.alpha(Commons.Color.background, 0.55)
    }
  }
}
