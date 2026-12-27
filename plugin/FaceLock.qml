import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Beside Omarchy's lock screen, once "surface-tools face lock on" lets a face open it: says from when
// on a face may do so, and shows above the password how the look at it goes.
Item {
  id: root

  property bool locked: false
  property var screen: null
  readonly property bool on: pam.text.indexOf("surface-tools") >= 0
  readonly property bool watching: root.on && root.locked
  readonly property string said: state.text.trim()
  readonly property string folder: Quickshell.env("XDG_RUNTIME_DIR") + "/surface-tools"

  WatchedFile { id: pam; path: "/etc/pam.d/omarchy-lock-fingerprint" }
  WatchedFile { id: state; path: root.folder + "/face-state" }
  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  // Whoever locks the screen still sits before it, and would open it again at once. So a face counts
  // from the first touch after 2 quiet seconds, or after 10 seconds. Omarchy turns the screen off after
  // 5 quiet ones, and stops asking for a face until somebody touches the machine.
  onWatchingChanged: {
    if (root.watching) {
      root.tell('rm -f face-strangers face-state; echo $(($(date +%s) + 10)) > face-from')
      linger.stop()
      hold.stop()
      root.shown = "wait"
    } else {
      root.tell("rm -f face-from face-strangers")
      // The logo comes together as the lock goes, and the rest plays over the desktop: nobody waits for it.
      root.take()
      if (root.shown === "yes") linger.restart()
      else root.shown = ""
    }
  }

  // What is shown: the last word of the client, but a stranger is told so for a moment before the next look.
  property string shown: ""
  onSaidChanged: root.take()
  function take() {
    if (root.said === "yes" && root.shown !== "") {
      hold.stop()
      root.shown = "yes"
    } else if (root.watching && root.said !== "" && root.said !== "yes" && !hold.running) {
      root.shown = root.said
      if (root.said === "stranger") hold.restart()
    }
  }
  Timer { id: hold; interval: 1100; onTriggered: root.take() }
  Timer { id: linger; interval: 1500; onTriggered: root.shown = "" }
  function tell(command) {
    Quickshell.execDetached(["sh", "-c", 'umask 077; mkdir -p "$1" && cd "$1" && ' + command, "sh", root.folder])
  }
  IdleMonitor {
    enabled: root.watching
    timeout: 2
    respectInhibitors: false
    onIsIdleChanged: if (!isIdle && root.watching) root.tell("echo 0 > face-from")
  }

  PanelWindow {
    id: window
    visible: root.shown !== ""
    screen: root.screen
    anchors { top: true; bottom: true; left: true; right: true }
    exclusionMode: ExclusionMode.Ignore
    color: "transparent"
    mask: Region {}
    // The name for which the rotation service has Hyprland draw above the lock screen.
    WlrLayershell.namespace: "surface-tools-keyboard"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

    FaceScene {
      anchors.fill: parent
      mood: root.shown === "yes" ? "yes"
        : root.shown === "looking" || root.shown === "none" ? "look"
        : root.shown === "stranger" || root.shown === "limit" || root.shown === "failed" ? "no" : "rest"
      words: root.shown === "wait" ? strings.t("face.lock.wait")
        : root.shown === "looking" || root.shown === "none" ? strings.t("face.lock.looking")
        : root.shown === "stranger" ? strings.t("face.lock.stranger")
        : root.shown === "limit" ? strings.t("face.lock.limit")
        : root.shown === "failed" ? strings.t("face.lock.failed") : ""
      onDone: if (!root.watching) root.shown = ""
    }
  }
}
