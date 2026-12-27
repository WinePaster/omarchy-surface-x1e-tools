import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Lock.js" as Lock

BarWidget {
  id: root
  moduleName: "m4ore.surface-tools"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  property bool popupOpen: false
  readonly property bool sessionLocked: !!root.bar && root.bar.sessionLocked === true
  onSessionLockedChanged: Lock.set(sessionLocked)
  // What the shell needs to open the card from a command or a menu.
  readonly property bool opened: popupOpen
  function open() { popupOpen = true }
  function close() { popupOpen = false }

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "󰓶"
    tooltipText: strings.t("title")
    onPressed: function(mouseButton) { root.popupOpen = !root.popupOpen }
  }

  PopupCard {
    id: popup
    anchorItem: root
    bar: root.bar
    owner: root
    open: root.popupOpen
    contentWidth: popup.fittedContentWidth(Style.space(400))
    contentHeight: popup.fittedContentHeight(content.implicitHeight)

    Content {
      id: content
      width: parent.width
      active: root.popupOpen
      onDismissed: function(command) {
        root.close()
        root.bar.run(command)
      }
      onTerminal: function(args) {
        root.close()
        root.bar.run("omarchy-launch-floating-terminal-with-presentation surface-tools " + args)
      }
    }
  }
}
