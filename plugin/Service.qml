import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import "Lock.js" as Lock

// One per session: holds the on-screen keyboard and the process that types for it.
Item {
  id: root

  property bool tablet: false
  property bool shown: false
  // Whether fcitx5 asked for the keyboard; one opened by hand stays until closed by hand.
  property bool automatic: false
  // Hyprland draws the keyboard above the lock screen, by a rule that the rotation service adds.
  // There it is always up on a tablet, and can only type.
  property bool locked: Lock.locked
  readonly property bool asleep: locked && quiet.isIdle
  readonly property bool up: shown || (locked && tablet)
  property string engine: ""
  property string preedit: ""
  readonly property var nothing: ({ items: [], prev: false, next: false, cursor: -1 })
  property var candidates: nothing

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

  Component.onCompleted: Lock.listener = function(value) { root.locked = value }
  Component.onDestruction: Lock.listener = null

  // Omarchy turns the screen off after 5 quiet seconds on the lock screen, and Hyprland delivers the
  // touch that wakes it before it counts as activity: that touch must not type into the password.
  IdleMonitor {
    id: quiet
    enabled: root.locked && root.up
    timeout: 5
    respectInhibitors: false
  }

  // Omarchy's drop-down terminal (Super + `) covers the top half, so the keyboard fits below it and
  // needs no room of its own. Taking room would squeeze the terminal: Omarchy sizes it by the gap
  // below it, and does not size it again when the room changes.
  property bool dropDown: false
  Connections {
    target: Hyprland
    function onRawEvent(event) {
      if (event.name !== "activespecial") return
      root.dropDown = event.data.startsWith("special:qconsole,")
      // It was sized while the keyboard still took room. A changed tag has Omarchy look again.
      if (root.dropDown && root.up) resize.restart()
    }
  }
  Timer {
    id: resize
    interval: 150
    onTriggered: Quickshell.execDetached(["hyprctl", "dispatch", "hl.dsp.window.tag({ tag = 'surface-tools' })"])
  }

  Timer { id: leaving; interval: 400; onTriggered: root.shown = false }

  Dictation {}
  FaceLock { locked: root.locked; screen: window.screen }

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
      return JSON.stringify({ tablet: root.tablet, shown: root.shown, locked: root.locked, up: root.up, bridge: bridge.running, engine: root.engine })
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
    running: root.tablet || root.up
    stdinEnabled: true
    stdout: SplitParser { onRead: function(line) { root.receive(line) } }
    stderr: SplitParser { onRead: function(line) { console.warn("surface-tools keyboard:", line) } }
    onExited: {
      root.preedit = ""
      root.candidates = root.nothing
    }
  }

  PanelWindow {
    id: window
    visible: root.up
    screen: Quickshell.screens.find(function(screen) { return /^eDP-/.test(screen.name) }) || null
    anchors { left: true; right: true; bottom: true }
    implicitHeight: keyboard.implicitHeight
    exclusiveZone: root.dropDown ? 0 : implicitHeight
    color: "transparent"
    WlrLayershell.namespace: "surface-tools-keyboard"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

    Keyboard {
      id: keyboard
      anchors.fill: parent
      visible: root.up
      locked: root.locked
      asleep: root.asleep
      zhuyin: root.engine === "chewing" && !root.locked
      preedit: root.locked ? "" : root.preedit
      candidates: root.locked ? root.nothing : root.candidates
      onSend: function(line) { if (bridge.running) bridge.write(line + "\n") }
      onDismissed: root.hide()
      onTerminal: Quickshell.execDetached(["hyprctl", "dispatch", "hl.dsp.workspace.toggle_special('qconsole')"])
    }
  }
}
