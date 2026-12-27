import QtQuick
import QtQuick.Shapes
import qs.Commons
import qs.Commons as Commons

// Light along the inside of this item's edges: it swells with the voice, and runs round while
// the words are being written. Rings with ever less light stand in for a blur, which would cost
// more than the drawing of all of them.
Item {
  id: root

  property bool writing: false
  property real level: 0  // How loud the voice is, 0 to 1.
  property int radius: 0
  readonly property int rings: 16
  readonly property real thickness: 3
  readonly property color tint: Commons.Color.accent
  readonly property color bright: Qt.lighter(Commons.Color.accent, 1.25)

  property real swell: writing ? 0.35 : level
  Behavior on swell { NumberAnimation { duration: 140; easing.type: Easing.OutQuad } }

  property real angle: 0
  NumberAnimation on angle {
    running: root.visible && !Style.reduceMotion
    from: 360; to: 0
    duration: root.writing ? 1400 : 5000
    loops: Animation.Infinite
  }

  Repeater {
    model: root.rings
    delegate: Shape {
      id: ring
      required property int index
      readonly property real inset: index * root.thickness
      readonly property real depth: index / root.rings
      anchors.fill: parent
      // The first ring is the edge itself and always clear to see.
      opacity: index === 0 ? 0.95 : 0.6 * Math.pow(Math.max(0, 1 - depth / (0.3 + 0.7 * root.swell)), 2)
      visible: opacity > 0

      ShapePath {
        strokeWidth: -1
        fillRule: ShapePath.OddEvenFill
        fillGradient: ConicalGradient {
          centerX: root.width / 2
          centerY: root.height / 2
          angle: root.angle
          GradientStop { position: 0.00; color: root.bright }
          GradientStop { position: 0.20; color: root.tint }
          GradientStop { position: 0.35; color: Util.alpha(root.tint, 0.45) }
          GradientStop { position: 0.50; color: root.bright }
          GradientStop { position: 0.70; color: root.tint }
          GradientStop { position: 0.85; color: Util.alpha(root.tint, 0.45) }
          GradientStop { position: 1.00; color: root.bright }
        }
        PathRectangle {
          x: ring.inset; y: ring.inset
          width: root.width - ring.inset * 2; height: root.height - ring.inset * 2
          radius: Math.max(0, root.radius - ring.inset)
        }
        PathRectangle {
          x: ring.inset + root.thickness; y: x
          width: root.width - x * 2; height: root.height - x * 2
          radius: Math.max(0, root.radius - ring.inset - root.thickness)
        }
      }
    }
  }
}
