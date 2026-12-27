import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons

// One per session: holds the on-screen keyboard and the process that types for it.
Item {
  id: root

  property bool tablet: false
  property bool shown: false
  // Whether fcitx5 asked for the keyboard; one opened by hand stays until closed by hand.
  property bool automatic: false
  property string engine: ""
  property string preedit: ""
  property var candidates: ({ items: [], prev: false, next: false, cursor: -1 })

  function open(byField) {
    leaving.stop()
    if (!root.shown) root.automatic = byField
    root.shown = true
  }
  function hide() { leaving.stop(); root.shown = false }

  function receive(line) {
    var event
    try { event = JSON.parse(line) } catch (error) { return }
    if (event.event === "show") {
      if (root.tablet) root.open(true)
    } else if (event.event === "field") {
      // Moving between two fields leaves neither focused for a moment.
      if (event.focused) leaving.stop()
      else if (root.automatic) leaving.restart()
    } else if (event.event === "engine") {
      root.engine = event.name
    } else if (event.event === "preedit") {
      root.preedit = event.text
    } else if (event.event === "candidates") {
      root.candidates = event
    }
  }

  Timer { id: leaving; interval: 400; onTriggered: root.shown = false }

  ShellIpc {
    target: "surface-tools"
    function show(): void { root.open(false) }
    function hide(): void { root.hide() }
    function toggle(): void { if (root.shown) root.hide(); else root.open(false) }
    function tablet(mode: string): void {
      root.tablet = mode === "on"
      if (!root.tablet) root.hide()
    }
    function state(): string {
      return JSON.stringify({ tablet: root.tablet, shown: root.shown, bridge: bridge.running, engine: root.engine })
    }
  }

  // The rotation service says when this changes; ask once for a shell that started later.
  Process {
    command: ["surface-tools", "status", "--json", "tablet"]
    running: true
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: try { root.tablet = JSON.parse(text).tablet.active === true } catch (error) {}
    }
  }

  Process {
    id: bridge
    command: ["surface-tools", "keyboard", "bridge"]
    running: root.tablet || root.shown
    stdinEnabled: true
    stdout: SplitParser { onRead: function(line) { root.receive(line) } }
    stderr: SplitParser { onRead: function(line) { console.warn("surface-tools keyboard:", line) } }
    onExited: {
      root.preedit = ""
      root.candidates = { items: [], prev: false, next: false, cursor: -1 }
    }
  }

  PanelWindow {
    id: window
    visible: root.shown
    screen: Quickshell.screens.find(function(screen) { return /^eDP-/.test(screen.name) }) || null
    anchors { left: true; right: true; bottom: true }
    implicitHeight: keyboard.implicitHeight
    exclusiveZone: implicitHeight
    color: "transparent"
    WlrLayershell.namespace: "surface-tools-keyboard"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

    Keyboard {
      id: keyboard
      anchors.fill: parent
      visible: root.shown
      zhuyin: root.engine === "chewing"
      preedit: root.preedit
      candidates: root.candidates
      onSend: function(line) { if (bridge.running) bridge.write(line + "\n") }
      onDismissed: root.hide()
    }
  }
}
