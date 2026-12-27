import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Lock.js" as Lock

BarWidget {
  id: root
  moduleName: "omarchy-surface-x1e-tools"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  property bool popupOpen: false
  onPopupOpenChanged: { if (popupOpen) content.page = "home"; tell() }
  property bool glassy: false
  readonly property bool sessionLocked: !!root.bar && root.bar.sessionLocked === true
  onSessionLockedChanged: Lock.set(sessionLocked)
  // What the shell needs to open the card from a command or a menu.
  readonly property bool opened: popupOpen
  function open() { popupOpen = true }
  function close() { popupOpen = false }
  function show(page) { open(); content.page = page }

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "󰓶"
    tooltipText: strings.t("title")
    onPressed: function(mouseButton) { root.popupOpen = !root.popupOpen }
  }

  // The card is glass whenever Hyprland blurs at all, whatever the bar itself looks like. The rule has
  // a name, so adding it again changes nothing; reading its configuration again makes Hyprland forget it.
  Process {
    id: blur
    running: true
    command: ["hyprctl", "-j", "getoption", "decoration:blur:enabled"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        try { root.glassy = JSON.parse(text).bool === true } catch (error) { root.glassy = false }
        if (root.glassy) frost.running = true
      }
    }
  }
  Process {
    id: frost
    command: ["hyprctl", "eval", 'hl.layer_rule({ name = "surface-tools-card", match = { namespace = "^omarchy-bar$" }, blur_popups = true, ignore_alpha = 0.3 })']
  }
  Connections {
    target: Hyprland
    function onRawEvent(event) { if (event.name === "configreloaded") blur.running = true }
  }

  // Hyprland is told whether the card is open, so that a key can close it and do something else otherwise,
  // without first asking the shell. See "The pen's button" in docs/guide.md.
  function tell() {
    if (teller.running) return
    teller.told = popupOpen
    teller.command = ["hyprctl", "eval", "surface_tools_card = " + popupOpen]
    teller.running = true
  }
  Process {
    id: teller
    property bool told: false
    onExited: if (told !== root.popupOpen) root.tell()
  }
  Component.onCompleted: tell()

  // Omarchy's card takes its shade and corners from the theme alone, so they are set on its surface.
  readonly property Item surface: content.parent ? content.parent.parent : null
  Binding {
    target: root.surface; property: "color"
    value: Util.alpha(Commons.Color.popups.background, root.glassy ? 0.7 : 0.98)
  }
  Binding { target: root.surface; property: "radius"; value: Style.space(26) }

  PopupCard {
    id: popup
    padding: Style.space(12)
    borderSpec: Border.flat(Util.alpha(Commons.Color.popups.text, 0.16), 1)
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
      onInstall: function(script) {
        root.close()
        // Read by two shells: the bar's, and the one in the terminal.
        root.bar.run("omarchy-launch-floating-terminal-with-presentation " + Util.shellQuote(Util.shellQuote(script)))
      }
    }
  }
}
