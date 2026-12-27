import QtQuick
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Everything inside the card. It reads the machine only while it is active.
Item {
  id: root
  implicitHeight: column.implicitHeight

  property bool active: false
  property string page: "home"
  // Omarchy adds a plugin by copying it, so the command may not be there yet, or the machine may be another.
  property string setup: ""  // "ready", "missing" or "unsupported"; empty until it was looked at.
  readonly property string shown: setup === "missing" || setup === "unsupported" ? "setup" : page
  readonly property string folder: decodeURIComponent(String(Qt.resolvedUrl("..")).replace("file://", "")).replace(/\/$/, "")
  property var told: null  // What the machine said last,
  property var hopes: ({})  // and what was asked of it since, by section: a button must not wait to answer.
  readonly property var info: {
    if (!told) return null
    const shown = Object.assign({}, told)
    for (const section in hopes) shown[section] = Object.assign({}, told[section], hopes[section])
    return shown
  }
  property string problem: ""
  property int unread: 0  // Readings that failed since the last good one.
  readonly property var tablet: info && info.tablet ? info.tablet : ({})
  readonly property var pairing: info && info.pairing ? info.pairing : ({ pens: [], keyboards: [] })
  readonly property var power: info && info.power ? info.power : ({ profiles: [] })
  readonly property var dictation: info && info.dictation ? info.dictation : ({ recent: [] })
  readonly property var display: info && info.screen ? info.screen : ({})
  readonly property var face: info && info.face ? info.face : ({})
  readonly property var checks: info && info.doctor ? info.doctor : []
  readonly property var troubles: checks.filter(check => check.level !== "ok")
  property bool detailed: false

  signal terminal(string args)
  signal install(string script)
  // The card has to go first, so that the text lands in the window behind it.
  signal dismissed(string args)

  function refresh() {
    if (setup !== "ready") looker.running = true
    else if (!reader.running) reader.running = true
  }

  // Every argument is a word from this file or from the CLI's own fixed lists. HOPE is what the
  // status will say if it works: { section: { field: value } }.
  function act(args, hope) {
    root.problem = ""
    expect(hope)
    if (actor.running) { actor.next = args; return }
    actor.command = ["surface-tools"].concat(args)
    actor.running = true
  }
  function expect(hope) {
    const hoped = Object.assign({}, root.hopes)
    for (const section in hope || {}) hoped[section] = Object.assign({}, hoped[section], hope[section])
    root.hopes = hoped
    settle.stop()
    reader.late = false
  }
  // For what was done without the CLI: shows it at once, and has it confirmed.
  function did(hope) { expect(hope); if (!actor.running) settle.restart() }
  // A reading that is under way may have begun too early to know.
  function confirm() {
    if (reader.running) reader.again = true
    else { reader.late = true; reader.running = true }
  }
  function reading(value, unit, decimals) {
    return value === null || value === undefined ? "–" : Commons.I18n.formatNumber(value, decimals || 0) + unit
  }

  // A page fades in over the card's new size, moving the way the tap went.
  onPageChanged: if (active) turning.restart()
  ParallelAnimation {
    id: turning
    NumberAnimation { target: column; property: "opacity"; from: 0; to: 1; duration: Style.duration(180); easing.type: Easing.OutCubic }
    NumberAnimation {
      target: column; property: "x"
      from: Style.space(root.page === "home" ? -14 : 14); to: 0
      duration: Style.duration(200); easing.type: Easing.Bezier; easing.bezierCurve: Style.easeOut
    }
  }

  onActiveChanged: {
    if (active) refresh()
    else detailed = false
  }

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  Process {
    id: looker
    command: ["sh", "-c", 'command -v surface-tools > /dev/null && echo ready && exit; "$1/bin/surface-tools" status --json tablet > /dev/null 2>&1; [ $? = 3 ] && echo unsupported || echo missing', "sh", root.folder]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        root.setup = text.trim()
        if (root.setup === "ready") root.refresh()
      }
    }
  }

  Process {
    id: reader
    property bool late: false  // Whether this reading began after the last action had settled.
    property bool again: false
    command: ["surface-tools", "status", "--json"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        try {
          root.told = JSON.parse(text)
          root.unread = 0
          if (reader.late) root.hopes = ({})
        } catch (error) { root.unread++ }
      }
    }
    stderr: StdioCollector { id: readerErrors; waitForEnd: true }
    onExited: function(exitCode) {
      if (exitCode !== 0) console.warn("surface-tools status:", exitCode, readerErrors.text.trim().slice(-600))
      reader.late = false
      if (reader.again) { reader.again = false; root.confirm() }
    }
  }

  Process {
    id: actor
    property var next: null  // The last thing asked for while busy.
    stderr: StdioCollector { id: actorErrors; waitForEnd: true }
    onExited: function(exitCode) {
      if (exitCode !== 0) {
        root.problem = actorErrors.text.trim().slice(0, 300) || strings.t("error.action")
        if (!actor.next) root.hopes = ({})
      }
      if (actor.next) {
        actor.command = ["surface-tools"].concat(actor.next)
        actor.next = null
        actor.running = true
      } else settle.restart()
    }
  }

  // The daemon turns the screen a moment after it is told to.
  Timer { id: settle; interval: 700; onTriggered: root.confirm() }
  Timer { interval: 3000; repeat: true; running: root.active; onTriggered: root.refresh() }

  Column {
    id: column
    width: parent.width
    spacing: Style.space(12)

    Home {
      visible: root.shown === "home"
      width: parent.width
      card: root
      strings: strings
    }

    // After Omarchy has added the plugin, and before install.sh has run
    Column {
      visible: root.shown === "setup"
      width: parent.width
      spacing: Style.space(12)

      Label {
        text: strings.t("title")
        font.pixelSize: Style.font.heading
        font.weight: Font.DemiBold
      }
      Label {
        width: parent.width
        wrapMode: Text.WordWrap
        text: strings.t(root.setup === "unsupported" ? "setup.unsupported" : "setup.missing")
        opacity: 0.78
      }
      Chip {
        visible: root.setup === "missing"
        width: parent.width
        iconText: "󰇚"
        text: strings.t("setup.install")
        onClicked: root.install(root.folder + "/install.sh")
      }
    }

    // The way back, over every page but the first
    Item {
      visible: root.shown !== "home" && root.shown !== "setup"
      width: parent.width
      implicitHeight: Style.space(38)
      Tile {
        id: back
        width: Style.space(38); height: width; radius: width / 2
        name: strings.t("page.back")
        onClicked: root.page = "home"
        Icon { anchors.centerIn: parent; text: Commons.I18n.rightToLeft ? "󰅂" : "󰅁" }
      }
      Label {
        anchors.left: back.right
        anchors.leftMargin: Style.space(12)
        anchors.verticalCenter: parent.verticalCenter
        text: root.page === "home" ? "" : strings.t("tab." + root.page)
        font.pixelSize: Style.font.heading
        font.weight: Font.DemiBold
      }
    }

    // Tablet
    Column {
      visible: root.shown === "tablet"
      width: parent.width
      spacing: Style.space(10)

      InfoRow {
        label: strings.t("tablet.now")
        value: root.info ? strings.t(root.tablet.active ? "tablet.isTablet" : "tablet.isLaptop") : "–"
      }
      SectionLabel { text: strings.t("tablet.mode") }
      Row {
        id: modes
        width: parent.width
        spacing: Style.space(6)
        Repeater {
          model: ["auto", "on", "off"]
          delegate: Chip {
            required property string modelData
            width: (modes.width - modes.spacing * 2) / 3
            text: strings.t("tablet.mode." + modelData)
            selected: root.tablet.mode === modelData
            onClicked: root.act(["tablet", modelData], { tablet: { mode: modelData } })
          }
        }
      }
      SectionLabel { text: strings.t("keyboard.title") }
      Chip {
        width: parent.width
        iconText: "󰌌"
        text: strings.t("keyboard.toggle")
        onClicked: root.act(["keyboard", "toggle"])
      }
      SectionLabel { text: strings.t("tablet.rotation") }
      Row {
        id: turns
        width: parent.width
        spacing: Style.space(6)
        Chip {
          width: (turns.width - turns.spacing * 2) / 3
          iconText: "󰑥"
          text: strings.t("tablet.left")
          onClicked: root.act(["rotate", "ccw"], { tablet: { locked: true } })
        }
        Chip {
          width: (turns.width - turns.spacing * 2) / 3
          iconText: root.tablet.locked ? "󰑸" : "󰑵"
          text: strings.t(root.tablet.locked ? "tablet.locked" : "tablet.lock")
          selected: root.tablet.locked === true
          onClicked: root.act(["rotate", root.tablet.locked ? "auto" : "lock"], { tablet: { locked: !root.tablet.locked } })
        }
        Chip {
          width: (turns.width - turns.spacing * 2) / 3
          iconText: "󰑧"
          text: strings.t("tablet.right")
          onClicked: root.act(["rotate", "cw"], { tablet: { locked: true } })
        }
      }
      Label {
        visible: root.info !== null && !root.tablet.accelerometer
        width: parent.width
        wrapMode: Text.WordWrap
        opacity: 0.78
        font.pixelSize: Style.font.caption
        text: strings.t("tablet.noSensor")
      }
    }

    // Power
    Column {
      visible: root.shown === "power"
      width: parent.width
      spacing: Style.space(10)

      InfoRow {
        label: strings.t("power.battery")
        value: root.reading(root.power.percent, "%") + "  " + root.reading(root.power.watts, " W", 1)
      }
      SectionLabel { text: strings.t("power.profile") }
      Row {
        id: profiles
        width: parent.width
        spacing: Style.space(6)
        Repeater {
          model: root.power.profiles
          delegate: Chip {
            required property string modelData
            width: (profiles.width - profiles.spacing * (root.power.profiles.length - 1)) / root.power.profiles.length
            text: strings.t("power.profile." + modelData)
            selected: root.power.profile === modelData
            onClicked: root.act(["power", "profile", modelData], { power: { profile: modelData } })
          }
        }
      }
      SectionLabel {
        visible: limits.visible
        text: strings.t("power.limit")
      }
      Row {
        id: limits
        visible: root.power.limit !== undefined && root.power.limit !== "unsupported"
        width: parent.width
        spacing: Style.space(6)
        Repeater {
          model: ["on", "off", "once"]
          delegate: Chip {
            required property string modelData
            width: (limits.width - limits.spacing * 2) / 3
            text: modelData === "on" ? root.reading(root.power.limit_end, "%") : strings.t("power.limit." + modelData)
            selected: root.power.limit === modelData
            onClicked: root.act(["power", "limit", modelData], { power: { limit: modelData } })
          }
        }
      }
    }

    // Screen, below the power
    Column {
      visible: root.shown === "power" && root.info !== null
      width: parent.width
      spacing: Style.space(10)

      SectionLabel { text: strings.t("screen.battery") }
      Row {
        id: rates
        width: parent.width
        spacing: Style.space(6)
        Repeater {
          model: ["on", "off"]
          delegate: Chip {
            required property string modelData
            width: (rates.width - rates.spacing) / 2
            text: modelData === "on" ? root.reading(root.display.slow_rate, " Hz") : strings.t("screen.battery.off")
            selected: root.display.battery_refresh === (modelData === "on")
            onClicked: if (!selected) root.act(["power", "refresh", modelData], { screen: { battery_refresh: modelData === "on" } })
          }
        }
      }
    }

    // Dictation
    Column {
      visible: root.shown === "dictation"
      width: parent.width
      spacing: Style.space(10)

      InfoRow {
        // Superwhisper shows its own.
        visible: root.dictation.backend === "surface-tools"
        label: strings.t("dictation.state")
        value: root.info ? strings.t("dictation.state." + root.dictation.state) : "–"
      }
      Label {
        visible: root.dictation.installed === false
        width: parent.width
        wrapMode: Text.WordWrap
        text: strings.t("dictation.missing")
        opacity: 0.78
      }
      Chip {
        visible: root.dictation.installed === false
        width: parent.width
        iconText: "󰇚"
        text: strings.t("dictation.install")
        onClicked: root.terminal("dictation install")
      }
      Chip {
        visible: root.dictation.installed !== false || root.dictation.backend === "superwhisper"
        width: parent.width
        iconText: root.dictation.state === "recording" ? "󰓛" : "󰍬"
        text: strings.t(root.dictation.state === "recording" ? "dictation.stop" : "dictation.start")
        selected: root.dictation.state === "recording"
        onClicked: root.dismissed("omarchy-dictation toggle")
      }
      SectionLabel { text: strings.t("dictation.recent") }
      Label {
        visible: root.dictation.recent.length === 0
        text: strings.t("dictation.none")
        opacity: 0.78
      }
      Repeater {
        model: root.dictation.recent
        delegate: Tile {
          id: entry
          required property var modelData
          width: parent.width
          radius: Style.space(12)
          implicitHeight: words.implicitHeight + Style.space(20)
          name: modelData.text
          onClicked: root.act(["dictation", "copy", String(modelData.id)])
          Label {
            id: words
            anchors.centerIn: parent
            width: parent.width - Style.space(24)
            wrapMode: Text.Wrap
            maximumLineCount: 2
            text: entry.modelData.text
          }
        }
      }
      Chip {
        width: parent.width
        iconText: "󰒓"
        text: strings.t("dictation.window")
        onClicked: root.dismissed("surface-tools dictation window")
      }
      SectionLabel {
        visible: engines.visible
        text: strings.t("dictation.engine")
      }
      Row {
        id: engines
        visible: root.dictation.superwhisper === true
        width: parent.width
        spacing: Style.space(6)
        Repeater {
          model: [
            { backend: "surface-tools", name: "Surface Tools", action: "on" },
            { backend: "superwhisper", name: "Superwhisper", action: "superwhisper" }
          ]
          delegate: Chip {
            required property var modelData
            width: (engines.width - engines.spacing) / 2
            text: modelData.name
            selected: root.dictation.backend === modelData.backend
            onClicked: if (!selected) root.act(["dictation", modelData.action])
          }
        }
      }
    }

    // Face
    Column {
      visible: root.shown === "settings"
      width: parent.width
      spacing: Style.space(10)

      SectionLabel { text: strings.t("face.card.title") }
      Label {
        visible: root.face.installed === false
        width: parent.width
        wrapMode: Text.WordWrap
        text: strings.t("face.card.missing")
        opacity: 0.78
      }
      Chip {
        visible: root.face.installed === false
        width: parent.width
        iconText: "󰇚"
        text: strings.t("face.card.install")
        onClicked: root.terminal("face install")
      }
      InfoRow {
        visible: root.face.installed === true
        label: strings.t("face.card.enrolled")
        value: strings.t(root.face.enrolled ? "face.card.yes" : "face.card.no")
      }
      Row {
        id: faces
        visible: root.face.installed === true
        width: parent.width
        spacing: Style.space(6)
        Chip {
          width: root.face.enrolled ? (faces.width - faces.spacing) / 2 : faces.width
          text: strings.t(root.face.enrolled ? "face.card.again" : "face.card.enroll")
          onClicked: root.dismissed("surface-tools face enroll")
        }
        Chip {
          visible: root.face.enrolled === true
          width: (faces.width - faces.spacing) / 2
          text: strings.t("face.card.test")
          onClicked: root.dismissed("surface-tools face test")
        }
      }
      SectionLabel {
        visible: locks.visible
        text: strings.t("face.card.lock")
      }
      Row {
        id: locks
        // A face that is forgotten must not take the way to turn this off along.
        visible: root.face.installed === true && (root.face.enrolled === true || root.face.unlocks === true)
        width: parent.width
        spacing: Style.space(6)
        Chip {
          width: (locks.width - locks.spacing) / 2
          text: strings.t("face.card.on")
          selected: root.face.unlocks === true
          onClicked: if (!selected) root.act(["face", "lock", "on"], { face: { unlocks: true } })
        }
        Chip {
          width: (locks.width - locks.spacing) / 2
          text: strings.t("face.card.off")
          selected: root.face.unlocks === false
          onClicked: if (!selected) root.act(["face", "lock", "off"], { face: { unlocks: false } })
        }
      }
      Label {
        visible: locks.visible
        width: parent.width
        wrapMode: Text.WordWrap
        font.pixelSize: Style.font.caption
        opacity: 0.78
        text: strings.t(root.face.unlocks ? "face.card.how" : "face.lock.untried")
      }
    }

    // Pen and keyboard
    Column {
      visible: root.shown === "devices"
      width: parent.width
      spacing: Style.space(10)

      SectionLabel { text: strings.t("pairing.pen") }
      Label {
        visible: root.pairing.pens.length === 0
        width: parent.width
        wrapMode: Text.WordWrap
        text: strings.t("pairing.noPen")
        opacity: 0.78
      }
      Repeater {
        model: root.pairing.pens
        delegate: InfoRow {
          required property var modelData
          label: modelData.name
          value: strings.t(modelData.connected ? "pairing.connected" : "pairing.paired")
            + (modelData.battery === null ? "" : "  " + root.reading(modelData.battery, "%"))
        }
      }
      Row {
        id: penButtons
        width: parent.width
        spacing: Style.space(6)
        Chip {
          width: (penButtons.width - penButtons.spacing) / 2
          text: strings.t("pairing.pairPen")
          onClicked: root.terminal("pair pen")
        }
        Chip {
          width: (penButtons.width - penButtons.spacing) / 2
          visible: root.pairing.pens.length > 0
          text: strings.t("pairing.forgetPen")
          onClicked: root.terminal("pair forget-pen")
        }
      }
      SectionLabel { text: strings.t("pairing.keyboard") }
      InfoRow {
        label: strings.t("pairing.contacts")
        value: root.info ? strings.t(root.pairing.attached ? "pairing.attached" : "pairing.detached") : "–"
      }
      Label {
        visible: root.pairing.keyboards.length === 0
        width: parent.width
        wrapMode: Text.WordWrap
        text: strings.t("pairing.noKeyboard")
        opacity: 0.78
      }
      Repeater {
        model: root.pairing.keyboards
        delegate: InfoRow {
          required property var modelData
          label: modelData.name
          value: strings.t(modelData.connected ? "pairing.connected" : "pairing.paired")
            + (modelData.battery === null ? "" : "  " + root.reading(modelData.battery, "%"))
        }
      }
      Chip {
        width: parent.width
        text: strings.t("pairing.pairKeyboard")
        onClicked: root.terminal("pair keyboard")
      }
    }

    // Diagnostics: only what is wrong, until asked for all
    Column {
      visible: root.shown === "settings"
      width: parent.width
      spacing: Style.space(10)

      SectionLabel { text: strings.t("doctor.title") }
      Repeater {
        model: root.detailed ? root.checks : root.troubles
        delegate: Item {
          id: check
          required property var modelData
          width: parent.width
          implicitHeight: Math.max(mark.implicitHeight, says.implicitHeight, repair.visible ? repair.implicitHeight : 0)

          Icon {
            id: mark
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            text: check.modelData.level === "ok" ? "󰗠" : check.modelData.level === "warn" ? "󰀦" : "󰅙"
            color: check.modelData.level === "ok" ? Commons.Color.popups.text : Commons.Color.urgent
            size: Style.font.icon
          }
          Label {
            id: says
            anchors.left: mark.right
            anchors.leftMargin: Style.space(10)
            anchors.right: repair.visible ? repair.left : parent.right
            anchors.verticalCenter: parent.verticalCenter
            wrapMode: Text.WordWrap
            maximumLineCount: 4
            text: strings.t(check.modelData.why || "check." + check.modelData.id)
          }
          Chip {
            id: repair
            visible: check.modelData.fix !== null
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            text: strings.t("doctor.fix")
            onClicked: root.act(["fix", "apply", check.modelData.fix])
          }
        }
      }
      InfoRow { visible: root.detailed; label: strings.t("power.health"); value: root.reading(root.power.health, "%") }
      InfoRow { visible: root.detailed; label: strings.t("power.cycles"); value: root.reading(root.power.cycles, "") }
      InfoRow { visible: root.detailed; label: strings.t("power.batteryTemp"); value: root.reading(root.power.battery_temp, " °C", 1) }
      InfoRow { visible: root.detailed; label: strings.t("power.hottest"); value: root.reading(root.power.hottest, " °C", 1) }
      InfoRow {
        visible: root.detailed
        label: strings.t("power.fan")
        value: root.power.fan === 0 ? strings.t("power.fanOff") : root.reading(root.power.fan, " RPM")
      }
      Chip {
        width: parent.width
        iconText: root.info === null || root.detailed || root.troubles.length > 0 ? "" : "󰗠"
        text: root.info === null ? "–" : strings.t(root.detailed ? "doctor.less" : root.troubles.length > 0 ? "doctor.more" : "doctor.fine")
        onClicked: root.detailed = !root.detailed
      }
    }

    Label {
      visible: text !== ""
      width: parent.width
      wrapMode: Text.WordWrap
      maximumLineCount: 4
      color: Commons.Color.urgent
      // One failed reading says nothing: the next comes in three seconds.
      text: root.problem || (root.unread > 1 ? strings.t("error.status") : "")
    }
  }
}
