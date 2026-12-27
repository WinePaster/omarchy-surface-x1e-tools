import QtQuick
import QtQuick.Shapes
import qs.Commons
import qs.Commons as Commons

// How much of something is left, as an arc that starts at the top.
Item {
  id: root
  property real value: 0  // 0 to 1
  property real thickness: Style.space(6)
  property color tint: Commons.Color.accent
  property real shown: value
  Behavior on shown { NumberAnimation { duration: Style.duration(280); easing.type: Easing.OutCubic } }

  Shape {
    anchors.fill: parent
    preferredRendererType: Shape.CurveRenderer
    ShapePath {
      strokeWidth: root.thickness
      strokeColor: Util.alpha(Commons.Color.popups.text, 0.14)
      fillColor: "transparent"
      PathAngleArc {
        centerX: root.width / 2; centerY: root.height / 2
        radiusX: (root.width - root.thickness) / 2; radiusY: radiusX
        startAngle: 0; sweepAngle: 360
      }
    }
    ShapePath {
      strokeWidth: root.shown > 0 ? root.thickness : -1
      strokeColor: root.tint
      fillColor: "transparent"
      capStyle: ShapePath.RoundCap
      PathAngleArc {
        centerX: root.width / 2; centerY: root.height / 2
        radiusX: (root.width - root.thickness) / 2; radiusY: radiusX
        startAngle: -90; sweepAngle: 360 * Math.min(1, root.shown)
      }
    }
  }
}
