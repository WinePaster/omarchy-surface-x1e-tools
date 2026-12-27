import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Ui

// Shows a dictation as light around the window that its text will go to. The dictation service
// says what is going on; without this, it falls back on Omarchy's on-screen display.
Item {
  id: root

  property string state: "closed"
  property real level: 0
  readonly property bool showing: state === "listening" || state === "writing"
  // {at, size} on the whole desktop, or null for the edges of the screen.
  property var target: null

  onShowingChanged: if (showing) root.look()
  function look() { if (!window.running) window.running = true }

  function receive(line) {
    var event
    try { event = JSON.parse(line) } catch (error) { return }
    if (event.level !== undefined) root.level = event.level
    if (event.state !== undefined) root.state = event.state
  }

  // Tried once here, and again when the service says that it is there.
  Socket {
    id: service
    path: Quickshell.env("XDG_RUNTIME_DIR") + "/surface-tools/dictation.sock"
    connected: true
    parser: SplitParser { onRead: function(line) { root.receive(line) } }
    onConnectionStateChanged: {
      if (connected) { write("watch\n"); flush() }
      else root.state = "closed"
    }
  }
  ShellIpc {
    target: "surface-tools-dictation"
    function connect(): void { service.connected = false; service.connected = true }
    function state(): string {
      return JSON.stringify({ connected: service.connected, state: root.state, level: root.level, target: root.target })
    }
  }

  Process {
    id: window
    command: ["hyprctl", "activewindow", "-j"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var found = null
        try { found = JSON.parse(text) } catch (error) {}
        root.target = found && found.size ? { at: found.at, size: found.size } : null
      }
    }
  }
  Connections {
    target: Hyprland
    enabled: root.showing
    function onRawEvent(event) {
      if (/^(activewindowv2|movewindowv2|openwindow|closewindow|fullscreen|changefloatingmode|workspacev2|activespecial)$/.test(event.name)) settle.restart()
    }
  }
  // The window is still on its way when Hyprland tells of it.
  Timer { id: settle; interval: 60; onTriggered: root.look() }

  OverlayWindow {
    id: panel
    // Stays for the fade.
    shown: root.showing || glow.opacity > 0
    shownKeyboardFocus: WlrKeyboardFocus.None
    WlrLayershell.namespace: "surface-tools-dictation"
    mask: Region {}

    Glow {
      id: glow
      readonly property var offset: panel.targetScreen ? [panel.targetScreen.x, panel.targetScreen.y] : [0, 0]
      x: root.target ? root.target.at[0] - offset[0] : 0
      y: root.target ? root.target.at[1] - offset[1] : 0
      width: root.target ? root.target.size[0] : parent.width
      height: root.target ? root.target.size[1] : parent.height
      radius: Style.cornerRadius
      writing: root.state === "writing"
      level: root.level
      opacity: root.showing ? 1 : 0
      visible: opacity > 0
      Behavior on opacity { NumberAnimation { duration: Style.reduceMotion ? 0 : 200 } }
    }
  }
}
