import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Beside Omarchy's lock screen, once "surface-tools face lock on" lets a face open it: says from when
// on a face may do so, and shows above the password what the camera sees.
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
    if (root.watching) root.tell('rm -f face-strangers face-state; echo $(($(date +%s) + 10)) > face-from')
    else root.tell("rm -f face-from face-strangers face-state")
  }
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
    readonly property string text: ["looking", "none"].indexOf(root.said) >= 0 ? strings.t("face.lock.looking")
      : root.said === "stranger" ? strings.t("face.lock.stranger")
      : root.said === "limit" ? strings.t("face.lock.limit")
      : root.said === "failed" ? strings.t("face.lock.failed") : ""
    visible: root.watching && text !== ""
    screen: root.screen
    anchors.top: true
    // Above the password, which is in the middle of the screen: the on-screen keyboard comes up below it.
    margins.top: root.screen ? Math.round(root.screen.height / 2 - 34 - 24 - implicitHeight) : 0
    implicitWidth: label.implicitWidth + Style.space(32)
    implicitHeight: label.implicitHeight + Style.space(16)
    exclusionMode: ExclusionMode.Ignore
    color: "transparent"
    mask: Region {}
    // The name for which the rotation service has Hyprland draw above the lock screen.
    WlrLayershell.namespace: "surface-tools-keyboard"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

    Rectangle {
      anchors.fill: parent
      radius: Math.min(height / 2, Style.cornerRadius)
      color: Commons.Color.lock.background
      PlainText {
        id: label
        anchors.centerIn: parent
        text: window.text
        color: root.said === "looking" || root.said === "none" ? Commons.Color.lock.text : Commons.Color.lock.textError
        font.pixelSize: Style.font.heading
      }
    }
  }
}
