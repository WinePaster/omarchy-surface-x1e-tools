import QtQuick
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons

// The first page: what is looked at or tapped many times a day. The rest is one tap further.
Column {
  id: root
  required property var card  // Content, which reads the machine and acts on it.
  required property var strings
  readonly property var power: card.power
  readonly property var tablet: card.tablet
  readonly property var dictation: card.dictation
  readonly property bool recording: dictation.state === "recording"
  readonly property var keyboard: card.pairing.keyboards.find(one => one.connected && one.battery !== null) || null

  spacing: Style.space(10)

  Connections {
    target: root.card
    function onInfoChanged() { if (!dimmer.busy) dimmer.letGo() }
  }

  Row {
    id: top
    width: parent.width
    spacing: root.spacing

    Tile {
      id: battery
      width: (top.width - top.spacing) / 2
      height: Style.space(156)
      name: root.strings.t("power.battery")
      onClicked: root.card.page = "power"

      Ring {
        id: ring
        x: Style.space(16); y: x
        width: Style.space(58); height: width
        value: (root.power.percent || 0) / 100
        thickness: Style.space(7)
        tint: root.power.percent <= 20 && root.power.state === "Discharging" ? Commons.Color.urgent : Commons.Color.accent
        Icon {
          anchors.centerIn: parent
          text: root.power.state === "Charging" ? "󱐋" : root.power.state === "Discharging" ? "󰁹" : "󰚥"
        }
      }
      Label {
        anchors.right: parent.right
        anchors.rightMargin: Style.space(16)
        y: Style.space(16)
        text: root.card.reading(root.power.watts, " W", 1)
        opacity: 0.78
        font.weight: Font.Medium
        font.features: ({ "tnum": 1 })
      }
      Row {
        id: percent
        anchors.left: ring.left
        anchors.bottom: state.top
        spacing: Style.space(2)
        Label {
          id: digits
          text: root.card.reading(root.power.percent, "")
          font.pixelSize: Style.space(36)
          font.weight: Font.DemiBold
          font.letterSpacing: -1
          lineHeight: 0.95
        }
        Label {
          anchors.baseline: digits.baseline
          text: "%"
          font.pixelSize: Style.space(18)
          font.weight: Font.DemiBold
          opacity: 0.6
        }
      }
      Label {
        id: state
        anchors.left: ring.left
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Style.space(13)
        width: parent.width - Style.space(32)
        text: root.power.state === "Charging" ? root.strings.t("power.charging")
          : root.power.state === "Discharging" ? root.strings.t("power.onBattery")
          : root.power.state ? root.strings.t("power.plugged") : "–"
        opacity: 0.78
      }
    }

    Tile {
      width: battery.width
      height: battery.height
      name: root.strings.t("tab.tablet")
      onClicked: root.card.page = "tablet"

      Figure {
        anchors.horizontalCenter: parent.horizontalCenter
        y: Style.space(16)
        width: parent.width - Style.space(32)
        height: Style.space(84)
        tablet: root.tablet.active === true
        rotation: root.tablet.rotation || "normal"
      }
      Label {
        x: Style.space(16)
        anchors.bottom: how.top
        text: root.card.info ? root.strings.t(root.tablet.active ? "tablet.isTablet" : "tablet.isLaptop") : "–"
        font.pixelSize: Style.font.heading
        font.weight: Font.DemiBold
      }
      Label {
        id: how
        x: Style.space(16)
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Style.space(13)
        text: root.strings.t(root.tablet.mode === "auto" || !root.tablet.mode ? "tablet.auto" : "tablet.fixed")
        opacity: 0.78
      }
    }
  }

  Dimmer {
    id: dimmer
    property bool busy: false
    width: parent.width
    height: Style.space(56)
    value: (root.card.display.percent || 0) / 100
    automatic: root.card.display.auto_brightness === true
    name: root.strings.t("screen.brightness")
    automaticText: root.strings.t("tablet.mode.auto")
    onHeldChanged: busy = held >= 0
    onSettled: { busy = false; root.card.did({ screen: { percent: Math.round(level * 100) } }) }
    onToggled: root.card.act(["brightness", automatic ? "manual" : "auto"], { screen: { auto_brightness: !automatic } })
  }

  Tile {
    width: parent.width
    height: Style.space(70)
    name: root.strings.t("tab.dictation")
    onClicked: root.card.page = "dictation"

    Tile {
      id: mic
      anchors.left: parent.left
      anchors.leftMargin: Style.space(12)
      anchors.verticalCenter: parent.verticalCenter
      width: Style.space(46); height: width; radius: width / 2
      color: root.recording ? Commons.Color.urgent : Commons.Color.accent
      name: root.strings.t(root.recording ? "dictation.stop" : "dictation.start")
      onClicked: {
        if (root.dictation.installed === false) root.card.page = "dictation"
        else root.card.dismissed("omarchy-dictation toggle")
      }
      Icon {
        anchors.centerIn: parent
        text: root.recording ? "󰓛" : "󰍬"
        color: Commons.Color.background
        size: Style.font.display
      }
    }
    Column {
      anchors.left: mic.right
      anchors.leftMargin: Style.space(14)
      anchors.right: more.left
      anchors.rightMargin: Style.space(8)
      anchors.verticalCenter: parent.verticalCenter
      spacing: Style.space(2)
      Label {
        text: root.strings.t("tab.dictation")
        font.pixelSize: Style.font.title
        font.weight: Font.DemiBold
      }
      Label {
        width: parent.width
        opacity: 0.78
        text: root.dictation.state === "recording" || root.dictation.state === "writing"
          ? root.strings.t("dictation.state." + root.dictation.state)
          : root.dictation.recent.length > 0 ? root.dictation.recent[0].text.replace(/\s+/g, " ")
          : root.strings.t("dictation.none")
      }
    }
    Icon {
      id: more
      anchors.right: parent.right
      anchors.rightMargin: Style.space(14)
      anchors.verticalCenter: parent.verticalCenter
      text: Commons.I18n.rightToLeft ? "󰅁" : "󰅂"
      opacity: 0.5
    }
  }

  Row {
    id: small
    width: parent.width
    spacing: root.spacing
    readonly property real each: (width - spacing * 3) / 4

    SmallTile {
      width: small.each; height: Style.space(84)
      iconText: "󰌌"
      text: root.strings.t("keyboard.short")
      onClicked: root.card.act(["keyboard", "toggle"])
    }
    SmallTile {
      width: small.each; height: Style.space(84)
      iconText: root.tablet.locked ? "󰑸" : "󰑵"
      text: root.strings.t(root.tablet.locked ? "tablet.locked" : "tablet.lockShort")
      on: root.tablet.locked === true
      onClicked: root.card.act(["rotate", root.tablet.locked ? "auto" : "lock"], { tablet: { locked: !root.tablet.locked } })
    }
    SmallTile {
      width: small.each; height: Style.space(84)
      iconText: root.keyboard ? "󰌌" : "󰂯"
      charge: root.keyboard ? root.keyboard.battery / 100 : -1
      text: root.keyboard ? "Flex " + root.card.reading(root.keyboard.battery, "%") : root.strings.t("tab.devices")
      onClicked: root.card.page = "devices"
    }
    SmallTile {
      width: small.each; height: Style.space(84)
      iconText: "󰒓"
      text: root.strings.t("tab.settings")
      alarm: root.card.troubles.length > 0
      onClicked: root.card.page = "settings"
    }
  }

  // What this is, and what it runs on.
  Item {
    width: parent.width
    implicitHeight: product.implicitHeight + Style.space(2)
    FileView {
      id: manifest
      path: Qt.resolvedUrl("../manifest.json")
      readonly property var facts: { try { return JSON.parse(text()) } catch (error) { return ({}) } }
    }
    // Leads to where it is published.
    Row {
      id: product
      anchors.left: parent.left
      anchors.leftMargin: Style.space(6)
      spacing: Style.space(3)
      opacity: link.containsMouse || link.pressed ? 1 : 0.6
      Behavior on opacity { NumberAnimation { duration: Style.duration(120) } }
      Label {
        id: version
        text: "Surface Tools " + (manifest.facts.version || "")
        font.pixelSize: Style.font.caption
      }
      Icon {
        anchors.verticalCenter: version.verticalCenter
        text: "󰏌"
        size: Style.font.caption
      }
    }
    MouseArea {
      id: link
      // Small to look at, but not to hit.
      anchors.fill: product
      anchors.margins: -Style.space(9)
      hoverEnabled: true
      cursorShape: Qt.PointingHandCursor
      Accessible.role: Accessible.Link
      Accessible.name: version.text
      onClicked: if (manifest.facts.repository) root.card.dismissed("xdg-open " + manifest.facts.repository)
    }
    Label {
      anchors.right: parent.right
      anchors.rightMargin: Style.space(6)
      text: root.card.info && root.card.info.device || ""
      font.pixelSize: Style.font.caption
      opacity: 0.6
    }
  }
}
