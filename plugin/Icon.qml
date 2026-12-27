import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Centred by its drawn outline: these glyphs are wider than the cell the font gives them.
OpticalGlyph {
  property real size: Style.font.iconLarge
  implicitWidth: 2 * Math.ceil(size * 0.58)  // Even, or centring it rounds half a pixel off.
  implicitHeight: implicitWidth
  width: implicitWidth
  height: implicitHeight
  fontSize: size
  paintedSize: Math.max(tightWidth, tightHeight)
  color: Commons.Color.popups.text
}
