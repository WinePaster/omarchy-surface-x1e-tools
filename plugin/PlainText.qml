import QtQuick
import qs.Commons
import qs.Commons as Commons

// Device names come over Bluetooth, so no text here may be read as markup.
Text {
  textFormat: Text.PlainText
  color: Commons.Color.popups.text
  font.family: Style.font.family
  font.pixelSize: Style.font.body
  elide: Text.ElideRight
}
