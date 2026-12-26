import QtQuick
import QtQuick.Controls
import Quickshell.Io
import qs.Commons as Commons
import qs.Ui
import "Store.js" as Store

Panel {
  id: root
  moduleName: "dchristensen8.qwertykeys"
  ipcTarget: "dchristensen8.qwertykeys"

  Commons.Translations {
    id: strings
    directory: Qt.resolvedUrl("i18n")
  }

  readonly property string helperPath: {
    var raw = Qt.resolvedUrl("qk_hid.py").toString()
    return raw.indexOf("file://") === 0 ? decodeURIComponent(raw.slice(7)) : raw
  }

  readonly property string lcdHelperPath: {
    var raw = Qt.resolvedUrl("qk_cat_theme.py").toString()
    return raw.indexOf("file://") === 0 ? decodeURIComponent(raw.slice(7)) : raw
  }

  readonly property string matrixHelperPath: {
    var raw = Qt.resolvedUrl("qk_matrix_live.py").toString()
    return raw.indexOf("file://") === 0 ? decodeURIComponent(raw.slice(7)) : raw
  }

  property string activeTab: "rgb"
  property bool lcdBusy: false
  property string lcdStatus: ""
  property int uploadSlot: 0

  property string matrixLiveMode: "off"
  property string matrixLiveStatus: ""
  property string paintColor: "#00d4ff"
  property var paintCells: [
    "#000000", "#000000", "#000000", "#000000", "#000000",
    "#000000", "#000000", "#000000", "#000000", "#000000",
    "#000000", "#000000", "#000000", "#000000", "#000000",
    "#000000", "#000000", "#000000", "#000000", "#000000",
    "#000000", "#000000", "#000000", "#000000", "#000000"
  ]

  readonly property Item panelFlick: panel.loadedContent ? panel.loadedContent.panelFlick : null
  readonly property Item panelColumn: panel.loadedContent ? panel.loadedContent.panelColumn : null
  readonly property Item effectDropdown: panel.loadedContent ? panel.loadedContent.effectDropdown : null
  readonly property Item logoDropdown: panel.loadedContent ? panel.loadedContent.logoDropdown : null
  readonly property Item sideDropdown: panel.loadedContent ? panel.loadedContent.sideDropdown : null
  readonly property Item sleepDropdown: panel.loadedContent ? panel.loadedContent.sleepDropdown : null

  readonly property color foreground: bar ? bar.foreground : Commons.Color.foreground
  readonly property color background: bar ? bar.background : Commons.Color.background
  readonly property color accent: Commons.Color.accent
  readonly property color urgent: bar ? bar.urgent : Commons.Color.urgent
  readonly property color dim: Qt.darker(foreground, 1.4)
  readonly property string fontFamily: bar && bar.fontFamily !== "" ? bar.fontFamily : Commons.Style.font.family

  property bool deviceConnected: false
  property string deviceError: ""
  property string deviceName: "Qwertykeys Hub"
  property int firmwareVer: 0
  property int protocolVer: 2
  property int batteryPct: -1
  property bool charging: false

  property bool showLight: true
  property bool showLogo: false
  property bool showSide: false
  property bool hasMatrix: false
  property bool hasExtended: false

  property bool lightOn: true
  property int lightMode: 16
  property string lightModeName: "Key Flash"
  property int lightBrightness: 100
  property int lightSpeed: 3
  property bool lightRainbow: true
  property string lightColor: "#ff0000"
  property int lightDirection: 0

  property bool logoOn: true
  property int logoMode: 5
  property int logoBrightness: 100

  property bool sideOn: true
  property int sideMode: 1
  property int sideBrightness: 100

  property bool pickupOn: false

  property bool matrixOn: false
  property int matrixMode: 2
  property int matrixBrightness: 15
  property string matrixColor: "#ff0000"
  property int lcdPage: 0
  property int lcdIsland: 0

  property bool nkro: true
  property bool macMode: false
  property bool winLock: false
  property bool wasdSwap: false
  property int debounce: 3
  property bool fSwitch: false
  property bool snapTap: false
  property int sleepSec: 180

  readonly property bool hasAccentSection: showLogo || showSide || hasExtended

  readonly property var visibleTabs: {
    var tabs = [{ value: "rgb", label: strings.t("tab.rgb") }]
    if (hasMatrix) tabs.push({ value: "matrix", label: strings.t("tab.matrix") })
    if (hasExtended) tabs.push({ value: "lcd", label: strings.t("tab.lcd") })
    tabs.push({ value: "modes", label: strings.t("tab.modes") })
    return tabs
  }
  onVisibleTabsChanged: {
    var ok = false
    for (var i = 0; i < visibleTabs.length; i++) {
      if (visibleTabs[i].value === activeTab) { ok = true; break }
    }
    if (!ok) activeTab = "rgb"
  }

  readonly property var backlightOptions: [
    { value: "1", label: "Wave" },
    { value: "2", label: "Spectrum" },
    { value: "3", label: "Breathing" },
    { value: "4", label: "Static" },
    { value: "5", label: "Afterglow" },
    { value: "6", label: "Ripple" },
    { value: "7", label: "Windmill" },
    { value: "8", label: "Waterfall" },
    { value: "9", label: "Marquee" },
    { value: "10", label: "Fountain" },
    { value: "11", label: "Sound Wave" },
    { value: "12", label: "Candy" },
    { value: "13", label: "Raindrop" },
    { value: "15", label: "Row Flash" },
    { value: "16", label: "Key Flash" },
    { value: "17", label: "Dual Trace" },
    { value: "18", label: "Cross" },
    { value: "19", label: "Starlight" },
    { value: "253", label: "Custom" }
  ]

  readonly property var logoOptions: [
    { value: "1", label: "Rainbow" },
    { value: "2", label: "Spectrum" },
    { value: "3", label: "Breathing" },
    { value: "4", label: "Static" },
    { value: "5", label: "Gradient" }
  ]

  readonly property var sideOptions: [
    { value: "1", label: "Mode 1" },
    { value: "2", label: "Mode 2" },
    { value: "3", label: "Mode 3" },
    { value: "4", label: "Static" }
  ]

  readonly property var colorSwatches: [
    "#ff3b30", "#ff9500", "#ffcc00", "#34c759",
    "#00d4ff", "#007aff", "#af52de", "#ffffff"
  ]

  readonly property var sleepOptions: [
    { value: "60", label: strings.t("sleep.1m") },
    { value: "180", label: strings.t("sleep.3m") },
    { value: "300", label: strings.t("sleep.5m") },
    { value: "600", label: strings.t("sleep.10m") },
    { value: "1800", label: strings.t("sleep.30m") },
    { value: "2592000", label: strings.t("sleep.never") }
  ]

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  function plainSafe(s) {
    return String(s || "").replace(/[<>]/g, "")
  }

  function sleepKeyFor(sec) {
    if (sec <= 60) return "60"
    if (sec <= 180) return "180"
    if (sec <= 300) return "300"
    if (sec <= 600) return "600"
    if (sec <= 1800) return "1800"
    return "2592000"
  }

  function heroTitleText() {
    return deviceConnected && deviceName !== "" ? plainSafe(deviceName) : strings.t("hero.defaultTitle")
  }

  function heroMetaText() {
    if (!deviceConnected) return strings.t("hero.disconnected")
    if (batteryPct >= 0) {
      return charging
        ? strings.t("hero.batteryCharging").arg(Commons.I18n.formatNumber(batteryPct))
        : strings.t("hero.battery").arg(Commons.I18n.formatNumber(batteryPct))
    }
    return strings.t("hero.localOnly")
  }

  function barTooltipText() {
    if (!deviceConnected) return strings.t("tooltip.disconnected")
    var title = heroTitleText()
    var mode = lightOn ? plainSafe(lightModeName) : "RGB Off"
    if (batteryPct < 0) return strings.t("tooltip.connectedNoBat").arg(title).arg(mode)
    var pct = Commons.I18n.formatNumber(batteryPct)
    return charging
      ? strings.t("tooltip.connectedCharging").arg(title).arg(pct).arg(mode)
      : strings.t("tooltip.connected").arg(title).arg(pct).arg(mode)
  }

  function syncFromStore(st) {
    root.deviceConnected = st.deviceConnected
    root.deviceError = st.deviceError
    root.deviceName = st.deviceName
    root.firmwareVer = st.firmwareVer
    root.protocolVer = st.protocolVer
    root.batteryPct = st.batteryPct
    root.charging = st.charging
    root.showLight = st.showLight
    root.showLogo = st.showLogo
    root.showSide = st.showSide
    root.hasMatrix = st.hasMatrix
    root.hasExtended = st.hasExtended
    root.lightOn = st.lightOn
    root.lightMode = st.lightMode
    root.lightModeName = st.lightModeName
    root.lightBrightness = st.lightBrightness
    root.lightSpeed = st.lightSpeed
    root.lightRainbow = st.lightRainbow
    root.lightColor = st.lightColor
    root.lightDirection = st.lightDirection
    root.logoOn = st.logoOn
    root.logoMode = st.logoMode
    root.logoBrightness = st.logoBrightness
    root.sideOn = st.sideOn
    root.sideMode = st.sideMode
    root.sideBrightness = st.sideBrightness
    root.pickupOn = st.pickupOn
    root.matrixOn = st.matrixOn
    root.matrixMode = st.matrixMode
    root.matrixBrightness = st.matrixBrightness
    root.matrixColor = st.matrixColor
    root.lcdPage = st.lcdPage
    root.lcdIsland = st.lcdIsland
    root.nkro = st.nkro
    root.macMode = st.macMode
    root.winLock = st.winLock
    root.wasdSwap = st.wasdSwap
    root.debounce = st.debounce
    root.fSwitch = st.fSwitch
    root.snapTap = st.snapTap
    root.sleepSec = st.sleepSec
  }

  function execCli(args) {
    ctlProc.outputBuffer = ""
    ctlProc.command = ["python3", root.helperPath, "--json"].concat(args)
    ctlProc.running = true
  }

  function runCtl(args) {
    Store.enqueue(args, root)
  }

  function refresh() {
    runCtl(["status"])
  }

  function toggleBacklight() {
    var next = !lightOn
    Store.setOptimistic("lightOn", next)
    runCtl(["light", next ? "on" : "off"])
  }

  function setBool(prop, argsOn, argsOff, on) {
    if (root[prop] === on) return
    Store.setOptimistic(prop, on)
    runCtl(on ? argsOn : argsOff)
  }

  function setNum(prop, prefixArgs, value) {
    var n = Math.round(Number(value))
    if (root[prop] === n) return
    Store.setOptimistic(prop, n)
    runCtl(prefixArgs.concat([String(n)]))
  }

  function pickLightColor(hex) {
    Store.setOptimistic("lightRainbow", false)
    Store.setOptimistic("lightColor", hex)
    runCtl(["light", "color", hex])
  }

  function runLcdAction(action, extraArgs) {
    if (lcdBusy) return
    lcdBusy = true
    if (action === "sync-cat") lcdStatus = strings.t("screen.busyCat")
    else if (action === "sync-clock") lcdStatus = strings.t("screen.busyClock")
    else if (action === "upload-media") lcdStatus = strings.t("screen.busyUpload")
    else lcdStatus = strings.t("screen.busyRestore")
    lcdProc.outputBuffer = ""
    lcdProc.pendingAction = action
    var cmd = ["python3", root.lcdHelperPath, "--json", action]
    if (extraArgs && extraArgs.length > 0) cmd = cmd.concat(extraArgs)
    lcdProc.command = cmd
    lcdProc.running = true
  }

  function pickAndUploadMedia() {
    if (lcdBusy || filePickProc.running) return
    filePickProc.outputBuffer = ""
    filePickProc.command = [
      "sh", "-c",
      "if command -v zenity >/dev/null 2>&1; then " +
        "zenity --file-selection --title='Choose Image or GIF for QK100 Mk2 LCD' --file-filter='Images & GIFs | *.png *.jpg *.jpeg *.webp *.gif'; " +
      "elif command -v kdialog >/dev/null 2>&1; then " +
        "kdialog --getopenfilename ~ '*.png *.jpg *.jpeg *.webp *.gif|Images & GIFs'; " +
      "fi"
    ]
    filePickProc.running = true
  }

  function runMatrixLive(args) {
    if (matrixProc.running) return
    matrixProc.outputBuffer = ""
    matrixProc.command = ["python3", root.matrixHelperPath, "--json"].concat(args)
    matrixProc.running = true
  }

  function setMatrixLiveMode(mode) {
    if (mode === "off") {
      root.matrixLiveMode = "off"
      root.matrixLiveStatus = ""
      runMatrixLive(["stop"])
    } else {
      root.matrixLiveMode = mode
      root.matrixLiveStatus = "Starting " + mode + "..."
      runMatrixLive(["start", mode])
    }
  }

  function togglePaintCell(idx) {
    var next = root.paintCells.slice()
    next[idx] = (next[idx].toLowerCase() === root.paintColor.toLowerCase()) ? "#000000" : root.paintColor
    root.paintCells = next
  }

  function clearPaintGrid() {
    var next = []
    for (var i = 0; i < 25; i++) next.push("#000000")
    root.paintCells = next
  }

  function fillPaintGrid() {
    var next = []
    for (var i = 0; i < 25; i++) next.push(root.paintColor)
    root.paintCells = next
  }

  function sendPaintGrid() {
    var hex = ""
    for (var i = 0; i < 25; i++) {
      var c = String(root.paintCells[i] || "#000000").replace("#", "")
      hex += (c.length === 6 ? c : "000000")
    }
    root.matrixLiveMode = "custom"
    root.matrixLiveStatus = "Custom 5×5 frame sent"
    runMatrixLive(["frame", hex])
  }

  // ---- Keyboard cursor -----------------------------------------------------
  property bool cursorActive: false
  property string cursorRow: "lightMode"
  property int colorIndex: 0

  readonly property var cursorRows: {
    var rows = []
    if (showLight) {
      rows.push("lightOn")
      if (lightOn) {
        rows.push("lightMode", "lightBrightness", "lightSpeed", "lightRainbow", "lightColor")
        if (hasExtended) rows.push("lightDirection")
      }
    }
    if (showLogo) {
      rows.push("logoOn")
      if (logoOn) rows.push("logoMode", "logoBrightness")
    }
    if (showSide) {
      rows.push("sideOn")
      if (sideOn) rows.push("sideMode", "sideBrightness")
    }
    if (hasExtended) rows.push("pickupOn")
    if (hasMatrix) {
      rows.push("matrixOn")
      if (matrixOn) rows.push("matrixMode", "matrixBrightness")
    }
    rows.push("osMode", "winLock", "nkro", "snapTap", "wasdSwap")
    if (protocolVer > 1) rows.push("fSwitch")
    rows.push("debounce", "sleep")
    return rows
  }
  onCursorRowsChanged: if (cursorRows.indexOf(cursorRow) < 0 && cursorRows.length > 0) cursorRow = cursorRows[0]

  function anyDropdownOpen() {
    return (effectDropdown && effectDropdown.popupOpen)
      || (logoDropdown && logoDropdown.popupOpen)
      || (sideDropdown && sideDropdown.popupOpen)
      || (sleepDropdown && sleepDropdown.popupOpen)
  }

  function closeAllDropdowns() {
    if (effectDropdown) effectDropdown.close()
    if (logoDropdown) logoDropdown.close()
    if (sideDropdown) sideDropdown.close()
    if (sleepDropdown) sleepDropdown.close()
  }

  function setCursor(key) {
    if (anyDropdownOpen()) return
    cursorActive = true
    cursorRow = key
  }

  function moveCursor(dy) {
    if (cursorRows.length === 0) return
    var i = cursorRows.indexOf(cursorRow)
    if (i < 0) i = 0
    cursorRow = cursorRows[Math.max(0, Math.min(cursorRows.length - 1, i + dy))]
    if (cursorRow === cursorRows[0] && panelFlick) panelFlick.contentY = 0
  }

  function adjustCursor(dx) {
    var on = dx > 0
    switch (cursorRow) {
    case "lightOn": setBool("lightOn", ["light", "on"], ["light", "off"], on); break
    case "lightBrightness": setNum("lightBrightness", ["light", "brightness"], Math.max(0, Math.min(100, lightBrightness + dx * 5))); break
    case "lightSpeed": setNum("lightSpeed", ["light", "speed"], Math.max(0, Math.min(4, lightSpeed + dx))); break
    case "lightRainbow": setBool("lightRainbow", ["light", "rainbow", "on"], ["light", "rainbow", "off"], on); break
    case "lightColor": colorIndex = Math.max(0, Math.min(colorSwatches.length - 1, colorIndex + dx)); break
    case "lightDirection": setNum("lightDirection", ["light", "direction"], on ? 1 : 0); break
    case "logoOn": setBool("logoOn", ["logo", "on"], ["logo", "off"], on); break
    case "logoBrightness": setNum("logoBrightness", ["logo", "brightness"], Math.max(0, Math.min(100, logoBrightness + dx * 5))); break
    case "sideOn": setBool("sideOn", ["side", "on"], ["side", "off"], on); break
    case "sideBrightness": setNum("sideBrightness", ["side", "brightness"], Math.max(0, Math.min(100, sideBrightness + dx * 5))); break
    case "pickupOn": setBool("pickupOn", ["pickup", "on"], ["pickup", "off"], on); break
    case "matrixOn": setBool("matrixOn", ["matrix", "on"], ["matrix", "off"], on); break
    case "matrixMode": setNum("matrixMode", ["matrix", "mode"], Math.max(0, Math.min(2, matrixMode + dx))); break
    case "matrixBrightness": setNum("matrixBrightness", ["matrix", "brightness"], Math.max(0, Math.min(100, matrixBrightness + dx * 5))); break
    case "osMode": setBool("macMode", ["os", "mac"], ["os", "win"], on); break
    case "winLock": setBool("winLock", ["winlock", "on"], ["winlock", "off"], on); break
    case "nkro": setBool("nkro", ["nkro", "on"], ["nkro", "off"], on); break
    case "snapTap": setBool("snapTap", ["snaptap", "on"], ["snaptap", "off"], on); break
    case "wasdSwap": setBool("wasdSwap", ["wasd", "on"], ["wasd", "off"], on); break
    case "fSwitch": setBool("fSwitch", ["fswitch", "on"], ["fswitch", "off"], on); break
    case "debounce": setNum("debounce", ["debounce"], Math.max(0, Math.min(3, debounce + dx))); break
    }
  }

  function activateCursor() {
    switch (cursorRow) {
    case "lightOn": toggleBacklight(); break
    case "lightMode": if (effectDropdown) effectDropdown.toggle(); break
    case "lightRainbow": setBool("lightRainbow", ["light", "rainbow", "on"], ["light", "rainbow", "off"], !lightRainbow); break
    case "lightColor": pickLightColor(colorSwatches[colorIndex]); break
    case "lightDirection": setNum("lightDirection", ["light", "direction"], lightDirection === 0 ? 1 : 0); break
    case "logoOn": setBool("logoOn", ["logo", "on"], ["logo", "off"], !logoOn); break
    case "logoMode": if (logoDropdown) logoDropdown.toggle(); break
    case "sideOn": setBool("sideOn", ["side", "on"], ["side", "off"], !sideOn); break
    case "sideMode": if (sideDropdown) sideDropdown.toggle(); break
    case "pickupOn": setBool("pickupOn", ["pickup", "on"], ["pickup", "off"], !pickupOn); break
    case "matrixOn": setBool("matrixOn", ["matrix", "on"], ["matrix", "off"], !matrixOn); break
    case "matrixMode": setNum("matrixMode", ["matrix", "mode"], (matrixMode + 1) % 3); break
    case "osMode": setBool("macMode", ["os", "mac"], ["os", "win"], !macMode); break
    case "winLock": setBool("winLock", ["winlock", "on"], ["winlock", "off"], !winLock); break
    case "nkro": setBool("nkro", ["nkro", "on"], ["nkro", "off"], !nkro); break
    case "snapTap": setBool("snapTap", ["snaptap", "on"], ["snaptap", "off"], !snapTap); break
    case "wasdSwap": setBool("wasdSwap", ["wasd", "on"], ["wasd", "off"], !wasdSwap); break
    case "fSwitch": setBool("fSwitch", ["fswitch", "on"], ["fswitch", "off"], !fSwitch); break
    case "debounce": setNum("debounce", ["debounce"], (debounce + 1) % 4); break
    case "sleep": if (sleepDropdown) sleepDropdown.toggle(); break
    }
  }

  function ensureCursorVisible(item) {
    if (!item || !panelFlick || !panelColumn) return
    var maxY = Math.max(0, panelFlick.contentHeight - panelFlick.height)
    if (maxY <= 0) return
    var margin = Commons.Style.space(6)
    var top = item.mapToItem(panelColumn, 0, 0).y
    var bottom = top + item.height
    if (top < panelFlick.contentY + margin) panelFlick.contentY = Math.max(0, Math.min(maxY, top - margin))
    else if (bottom > panelFlick.contentY + panelFlick.height - margin)
      panelFlick.contentY = Math.max(0, Math.min(maxY, bottom + margin - panelFlick.height))
  }

  Process {
    id: ctlProc
    property string outputBuffer: ""
    stdout: SplitParser {
      onRead: function(line) {
        ctlProc.outputBuffer += line
      }
    }
    onExited: {
      Store.finishExec(ctlProc.outputBuffer)
    }
  }

  Process {
    id: lcdProc
    property string outputBuffer: ""
    property string pendingAction: ""
    stdout: SplitParser {
      onRead: function(line) {
        lcdProc.outputBuffer += line
      }
    }
    onExited: {
      root.lcdBusy = false
      var trimmed = String(lcdProc.outputBuffer || "").trim()
      try {
        var res = JSON.parse(trimmed)
        if (res && res.ok) {
          if (lcdProc.pendingAction === "sync-cat") root.lcdStatus = strings.t("screen.doneCat")
          else if (lcdProc.pendingAction === "sync-clock") root.lcdStatus = strings.t("screen.doneClock")
          else if (lcdProc.pendingAction === "upload-media") root.lcdStatus = strings.t("screen.doneUpload").arg(String((res.slot || 0) + 1))
          else root.lcdStatus = strings.t("screen.doneRestore")
        } else {
          root.lcdStatus = root.plainSafe(res && res.error ? res.error : "LCD action failed")
        }
      } catch (e) {
        root.lcdStatus = "LCD action failed"
      }
    }
  }

  Process {
    id: filePickProc
    property string outputBuffer: ""
    stdout: SplitParser {
      onRead: function(line) {
        filePickProc.outputBuffer += line
      }
    }
    onExited: {
      var chosen = String(filePickProc.outputBuffer || "").trim()
      if (chosen !== "") {
        root.runLcdAction("upload-media", [chosen, "--slot", String(root.uploadSlot)])
      }
    }
  }

  Process {
    id: matrixProc
    property string outputBuffer: ""
    stdout: SplitParser {
      onRead: function(line) {
        matrixProc.outputBuffer += line
      }
    }
    onExited: {
      var trimmed = String(matrixProc.outputBuffer || "").trim()
      try {
        var res = JSON.parse(trimmed)
        if (res) {
          root.matrixLiveMode = res.active ? String(res.mode || "off") : (res.mode === "custom" ? "custom" : "off")
          if (res.active && res.mode === "cpu_gpu" && res.cpu !== undefined) {
            root.matrixLiveStatus = "CPU " + res.cpu + "% · RAM " + res.ram + "% · GPU " + res.gpu + "%"
          } else if (res.active && res.mode === "mic_alert") {
            root.matrixLiveStatus = res.mic_live ? "MIC LIVE (pulsing red)" : "Mic idle (guard active)"
          } else if (res.active && res.mode === "pomodoro" && res.remaining_sec !== undefined) {
            var mins = Math.floor(res.remaining_sec / 60)
            var secs = res.remaining_sec % 60
            root.matrixLiveStatus = "Pomodoro: " + mins + "m " + (secs < 10 ? "0" : "") + secs + "s left"
          } else if (res.active) {
            root.matrixLiveStatus = "Live widget active: " + root.plainSafe(res.mode)
          } else if (res.mode === "custom") {
            root.matrixLiveStatus = "Custom 5×5 frame active"
          } else {
            root.matrixLiveStatus = ""
          }
        }
      } catch (e) {}
    }
  }

  onOpenedChanged: {
    if (opened) {
      cursorActive = false
      cursorRow = cursorRows.length > 0 ? cursorRows[0] : "osMode"
      if (panelFlick) panelFlick.contentY = 0
      refresh()
      if (hasMatrix) runMatrixLive(["status"])
    } else {
      closeAllDropdowns()
    }
  }

  Component.onCompleted: {
    Store.register(root)
    if (Store.isLeader(root)) refresh()
  }
  Component.onDestruction: Store.unregister(root)

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "\u{F030C}"
    opacity: root.deviceConnected ? 1.0 : 0.45
    tooltipText: root.barTooltipText()
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton && root.deviceConnected && root.showLight) {
        root.toggleBacklight()
      } else {
        root.toggle()
      }
    }
  }

  // ---- Layout metrics ------------------------------------------------------
  readonly property int rowInset: Commons.Style.space(6)
  readonly property int rowHeight: Commons.Style.space(30)
  readonly property int panelWidth: panel.fittedContentWidth(Commons.Style.space(390))
  readonly property int controlColumn: Math.round((panelWidth - rowInset * 2) * 0.58)

  // ---- Inline components ---------------------------------------------------
  component Txt: Text {
    textFormat: Text.PlainText
    color: root.foreground
    font.family: root.fontFamily
    font.pixelSize: Commons.Style.font.body
    elide: Text.ElideRight
  }

  component Segmented: Row {
    id: seg
    property var options: []
    property string value: ""
    property bool hasCursor: false
    property real fontSize: Commons.Style.font.bodySmall
    property real padY: Commons.Style.space(4)
    readonly property int chipWidth: options.length > 0
      ? Math.floor((width - spacing * (options.length - 1)) / options.length)
      : 0

    signal picked(string value)
    signal chipHovered(int index)

    spacing: Commons.Style.spacing.sm

    Repeater {
      model: seg.options
      delegate: Button {
        required property var modelData
        required property int index
        width: index === seg.options.length - 1
          ? seg.width - (seg.chipWidth + seg.spacing) * index
          : seg.chipWidth
        text: modelData.label
        selected: modelData.value === seg.value
        hasCursor: seg.hasCursor && selected
        bordered: true
        horizontalPadding: Commons.Style.spacing.sm
        verticalPadding: seg.padY
        foreground: root.foreground
        background: root.background
        accent: root.accent
        fontFamily: root.fontFamily
        fontSize: seg.fontSize
        onClicked: seg.picked(modelData.value)
        onHovered: function(isHovered) { if (isHovered) seg.chipHovered(index) }
      }
    }
  }

  component SettingRow: CursorSurface {
    id: row
    property string rowKey: ""
    property string label: ""
    property bool clickable: false
    property int controlWidth: root.controlColumn
    default property alias control: slot.data

    signal activated()

    width: parent ? parent.width : 0
    implicitHeight: root.rowHeight
    foreground: root.foreground
    accent: root.accent
    hasCursor: root.cursorActive && root.cursorRow === rowKey
    onHasCursorChanged: if (hasCursor) root.ensureCursorVisible(row)

    MouseArea {
      anchors.fill: parent
      enabled: row.clickable
      cursorShape: row.clickable ? Qt.PointingHandCursor : Qt.ArrowCursor
      onClicked: row.activated()
    }

    Txt {
      anchors.left: parent.left
      anchors.leftMargin: root.rowInset
      anchors.right: slot.left
      anchors.rightMargin: Commons.Style.space(8)
      anchors.verticalCenter: parent.verticalCenter
      text: row.label
    }

    Item {
      id: slot
      anchors.right: parent.right
      anchors.rightMargin: root.rowInset
      anchors.top: parent.top
      anchors.bottom: parent.bottom
      width: row.controlWidth
    }

    HoverHandler {
      onHoveredChanged: if (hovered) root.setCursor(row.rowKey)
    }
  }

  component SwitchRow: SettingRow {
    id: switchRow
    property bool checked: false
    clickable: true

    ToggleSwitch {
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      checked: switchRow.checked
      interactive: false
      trackHeight: Commons.Style.space(20)
      foreground: root.foreground
      accent: root.accent
    }
  }

  component SegmentedRow: SettingRow {
    id: segRow
    property alias options: rowSeg.options
    property alias value: rowSeg.value
    signal picked(string value)

    Segmented {
      id: rowSeg
      anchors.left: parent.left
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      onPicked: function(v) { segRow.picked(v) }
    }
  }

  component DropdownRow: SettingRow {
    id: dropRow
    property alias options: rowDropdown.options
    property string value: ""
    readonly property alias popupOpen: rowDropdown.popupOpen
    function open() { rowDropdown.open() }
    function close() { rowDropdown.close() }
    function toggle() { rowDropdown.toggle() }

    signal picked(string value)

    Dropdown {
      id: rowDropdown
      anchors.left: parent.left
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      showLabel: false
      rowHeight: Commons.Style.space(26)
      popupRowHeight: Commons.Style.space(26)
      foreground: root.foreground
      background: root.background
      accent: root.accent
      fontFamily: root.fontFamily
      hasCursor: dropRow.hasCursor
      onHovered: function(h) { if (h) root.setCursor(dropRow.rowKey) }
      onChanged: function(v) { dropRow.picked(v) }
      onPopupOpenChanged: {
        if (!popupOpen && root.opened && panel.loadedContent) panel.loadedContent.forceActiveFocus()
      }
      Binding {
        target: rowDropdown
        property: "value"
        value: dropRow.value
      }
    }
  }

  component SliderRow: SettingRow {
    id: sliderRow
    property alias value: rowSlider.value
    property alias minimum: rowSlider.minimum
    property alias maximum: rowSlider.maximum
    property alias step: rowSlider.step
    property string valueText: ""
    readonly property alias liveValue: rowSlider.liveValue

    signal committed(real value)

    PanelSlider {
      id: rowSlider
      bar: root.bar
      anchors.left: parent.left
      anchors.right: rowValue.left
      anchors.rightMargin: Commons.Style.space(6)
      anchors.verticalCenter: parent.verticalCenter
      minimum: 0
      maximum: 100
      step: 5
      integer: true
      onReleased: function(v) { sliderRow.committed(Math.round(v)) }
    }

    Txt {
      id: rowValue
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      width: Commons.Style.space(40)
      horizontalAlignment: Text.AlignRight
      text: sliderRow.valueText !== ""
        ? sliderRow.valueText
        : strings.t("value.percent").arg(Commons.I18n.formatNumber(Math.round(rowSlider.liveValue)))
      color: root.dim
      font.pixelSize: Commons.Style.font.caption
      font.bold: true
    }
  }

  component SectionTitle: PanelSectionHeader {
    foreground: root.foreground
    fontFamily: root.fontFamily
    bottomPadding: Commons.Style.space(4)
  }

  // ---- Panel ---------------------------------------------------------------
  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: panel.loadedContent
    contentWidth: root.panelWidth
    contentHeight: panel.fittedContentHeight(panel.loadedContentHeight, Commons.Style.space(760))

    content: PanelKeyCatcher {
      id: keyCatcher
      property alias panelFlick: panelFlick
      property alias panelColumn: column
      property alias effectDropdown: effectRow
      property alias logoDropdown: logoModeRow
      property alias sideDropdown: sideModeRow
      property alias sleepDropdown: sleepRow
      blocked: root.anyDropdownOpen()
      implicitHeight: column.implicitHeight
      anchors.fill: parent
      onMoveRequested: function(dx, dy) {
        if (!root.cursorActive) { root.cursorActive = true; return }
        if (dy !== 0) root.moveCursor(dy)
        else if (dx !== 0) root.adjustCursor(dx)
      }
      onActivateRequested: if (root.cursorActive) root.activateCursor()
      onCloseRequested: root.close()
      onTabRequested: function(direction) { root.switchPanel(direction) }
      onTextKey: function(t) {
        if (t === "r" || t === "R") root.refresh()
        else if ((t === "l" || t === "L") && root.deviceConnected && root.showLight) root.toggleBacklight()
      }

      Flickable {
        id: panelFlick
        anchors.fill: parent
        contentWidth: width
        contentHeight: column.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        flickableDirection: Flickable.VerticalFlick
        interactive: contentHeight > height && !root.anyDropdownOpen()
        ScrollBar.vertical: ScrollBar { policy: panelFlick.interactive ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }

        Column {
          id: column
          width: panelFlick.width
          spacing: Commons.Style.space(10)

          // ---- Hero --------------------------------------------------------
          PanelHero {
            width: parent.width
            title: root.heroTitleText()
            meta: root.heroMetaText()
            foreground: root.foreground
            fontFamily: root.fontFamily
            iconComponent: Component {
              Text {
                textFormat: Text.PlainText
                text: "\u{F030C}"
                color: root.deviceConnected ? root.accent : root.dim
                font.family: root.fontFamily
                font.pixelSize: Commons.Style.font.display
              }
            }
            trailingControl: Component {
              ToggleSwitch {
                id: rgbMasterSwitch
                visible: root.deviceConnected && root.showLight
                checked: root.lightOn
                hasCursor: root.cursorActive && root.cursorRow === "lightOn"
                foreground: root.foreground
                accent: root.accent
                onHovered: function(isHovered) { if (isHovered) root.setCursor("lightOn") }
                onToggled: root.toggleBacklight()

                PanelToolTip {
                  visible: rgbMasterSwitch.containsMouse
                  text: strings.t("tooltip.backlightToggle")
                  fontFamily: root.fontFamily
                }
              }
            }
          }

          Txt {
            visible: root.deviceError !== ""
            width: parent.width
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            text: root.deviceError === "permission"
              ? strings.t("error.permission")
              : root.plainSafe(root.deviceError)
            color: root.urgent
            font.pixelSize: Commons.Style.font.caption
          }

          Button {
            visible: !root.deviceConnected || root.deviceError !== ""
            x: root.rowInset
            width: parent.width - root.rowInset * 2
            text: strings.t("action.refresh")
            bordered: true
            foreground: root.foreground
            background: root.background
            accent: root.accent
            fontFamily: root.fontFamily
            onClicked: root.refresh()
          }

          // ---- Connected controls ------------------------------------------
          Column {
            visible: root.deviceConnected && root.deviceError === ""
            width: parent.width
            spacing: Commons.Style.space(10)

            // ---- Top Page Tabs (RGB | Matrix | LCD | Modes) ----------------
            Row {
              x: root.rowInset
              width: parent.width - root.rowInset * 2
              spacing: Commons.Style.space(4)

              Repeater {
                model: root.visibleTabs
                delegate: Rectangle {
                  required property var modelData
                  readonly property bool isCurrent: root.activeTab === modelData.value
                  width: Math.floor((parent.width - parent.spacing * (root.visibleTabs.length - 1)) / root.visibleTabs.length)
                  height: Commons.Style.space(28)
                  color: isCurrent
                    ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.24)
                    : tabMouse.containsMouse
                      ? Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.08)
                      : Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.03)
                  border.width: 1
                  border.color: isCurrent
                    ? root.accent
                    : Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.16)

                  Txt {
                    anchors.centerIn: parent
                    text: modelData.label
                    color: isCurrent ? root.foreground : root.dim
                    font.pixelSize: Commons.Style.font.caption
                    font.bold: isCurrent
                  }

                  MouseArea {
                    id: tabMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                      root.closeAllDropdowns()
                      root.activeTab = modelData.value
                      if (panelFlick) panelFlick.contentY = 0
                      if (modelData.value === "matrix") root.runMatrixLive(["status"])
                    }
                  }
                }
              }
            }

            // ==== PAGE 1: RGB & ACCENT ======================================
            Column {
              visible: root.activeTab === "rgb"
              width: parent.width
              spacing: Commons.Style.space(10)

              // ---- Backlight RGB -------------------------------------------
              Column {
                visible: root.showLight
                width: parent.width
                spacing: Commons.Style.space(2)

                PanelSeparator { foreground: root.foreground }

                SectionTitle { text: strings.t("section.backlight") }

                DropdownRow {
                  id: effectRow
                  visible: root.lightOn
                  rowKey: "lightMode"
                  label: strings.t("backlight.mode")
                  value: String(root.lightMode)
                  options: root.backlightOptions
                  onPicked: function(v) { root.setNum("lightMode", ["light", "mode"], Number(v)) }
                }

                SliderRow {
                  visible: root.lightOn
                  rowKey: "lightBrightness"
                  label: strings.t("backlight.brightness")
                  value: root.lightBrightness
                  onCommitted: function(v) { root.setNum("lightBrightness", ["light", "brightness"], v) }
                }

                SliderRow {
                  id: speedSliderRow
                  visible: root.lightOn
                  rowKey: "lightSpeed"
                  label: strings.t("backlight.speed")
                  minimum: 0
                  maximum: 4
                  step: 1
                  value: root.lightSpeed
                  valueText: strings.t("value.speed").arg(Commons.I18n.formatNumber(Math.round(speedSliderRow.liveValue)))
                  onCommitted: function(v) { root.setNum("lightSpeed", ["light", "speed"], v) }
                }

                SwitchRow {
                  visible: root.lightOn
                  rowKey: "lightRainbow"
                  label: strings.t("backlight.rainbow")
                  checked: root.lightRainbow
                  onActivated: root.setBool("lightRainbow", ["light", "rainbow", "on"], ["light", "rainbow", "off"], !root.lightRainbow)
                }

                SettingRow {
                  visible: root.lightOn
                  rowKey: "lightColor"
                  label: strings.t("backlight.color")

                  Row {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: Commons.Style.space(6)

                    Repeater {
                      model: root.colorSwatches
                      delegate: Rectangle {
                        required property string modelData
                        required property int index
                        width: Commons.Style.space(18)
                        height: Commons.Style.space(18)
                        radius: width / 2
                        color: modelData
                        border.width: (!root.lightRainbow && root.lightColor.toLowerCase() === modelData.toLowerCase())
                          || (root.cursorActive && root.cursorRow === "lightColor" && root.colorIndex === index) ? 2 : 1
                        border.color: (!root.lightRainbow && root.lightColor.toLowerCase() === modelData.toLowerCase())
                          ? root.foreground
                          : Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.35)

                        MouseArea {
                          anchors.fill: parent
                          cursorShape: Qt.PointingHandCursor
                          onClicked: {
                            root.colorIndex = index
                            root.pickLightColor(modelData)
                          }
                        }
                      }
                    }
                  }
                }

                SegmentedRow {
                  visible: root.lightOn && root.hasExtended
                  rowKey: "lightDirection"
                  label: strings.t("backlight.direction")
                  value: String(root.lightDirection)
                  options: [
                    { value: "0", label: strings.t("direction.forward") },
                    { value: "1", label: strings.t("direction.reverse") }
                  ]
                  onPicked: function(v) { root.setNum("lightDirection", ["light", "direction"], Number(v)) }
                }
              }

              // ---- Logo & Accent Lighting ----------------------------------
              Column {
                visible: root.hasAccentSection
                width: parent.width
                spacing: Commons.Style.space(2)

                PanelSeparator { foreground: root.foreground }

                SectionTitle { text: strings.t("section.accent") }

                SwitchRow {
                  visible: root.showLogo
                  rowKey: "logoOn"
                  label: strings.t("logo.enable")
                  checked: root.logoOn
                  onActivated: root.setBool("logoOn", ["logo", "on"], ["logo", "off"], !root.logoOn)
                }

                DropdownRow {
                  id: logoModeRow
                  visible: root.showLogo && root.logoOn
                  rowKey: "logoMode"
                  label: strings.t("logo.mode")
                  value: String(root.logoMode)
                  options: root.logoOptions
                  onPicked: function(v) { root.setNum("logoMode", ["logo", "mode"], Number(v)) }
                }

                SliderRow {
                  visible: root.showLogo && root.logoOn
                  rowKey: "logoBrightness"
                  label: strings.t("logo.brightness")
                  value: root.logoBrightness
                  onCommitted: function(v) { root.setNum("logoBrightness", ["logo", "brightness"], v) }
                }

                SwitchRow {
                  visible: root.showSide
                  rowKey: "sideOn"
                  label: strings.t("side.enable")
                  checked: root.sideOn
                  onActivated: root.setBool("sideOn", ["side", "on"], ["side", "off"], !root.sideOn)
                }

                DropdownRow {
                  id: sideModeRow
                  visible: root.showSide && root.sideOn
                  rowKey: "sideMode"
                  label: strings.t("side.mode")
                  value: String(root.sideMode)
                  options: root.sideOptions
                  onPicked: function(v) { root.setNum("sideMode", ["side", "mode"], Number(v)) }
                }

                SliderRow {
                  visible: root.showSide && root.sideOn
                  rowKey: "sideBrightness"
                  label: strings.t("side.brightness")
                  value: root.sideBrightness
                  onCommitted: function(v) { root.setNum("sideBrightness", ["side", "brightness"], v) }
                }

                SwitchRow {
                  visible: root.hasExtended
                  rowKey: "pickupOn"
                  label: strings.t("pickup.enable")
                  checked: root.pickupOn
                  onActivated: root.setBool("pickupOn", ["pickup", "on"], ["pickup", "off"], !root.pickupOn)
                }
              }
            }

            // ==== PAGE 2: DEDICATED 5x5 DOT-MATRIX ==========================
            Column {
              visible: root.activeTab === "matrix" && root.hasMatrix
              width: parent.width
              spacing: Commons.Style.space(8)

              Column {
                width: parent.width
                spacing: Commons.Style.space(2)

                PanelSeparator { foreground: root.foreground }

                SectionTitle { text: strings.t("section.matrix") }

                SwitchRow {
                  rowKey: "matrixOn"
                  label: strings.t("matrix.enable")
                  checked: root.matrixOn
                  onActivated: root.setBool("matrixOn", ["matrix", "on"], ["matrix", "off"], !root.matrixOn)
                }

                SegmentedRow {
                  visible: root.matrixOn
                  rowKey: "matrixMode"
                  label: strings.t("matrix.mode")
                  value: String(root.matrixMode)
                  options: [
                    { value: "0", label: "Type" },
                    { value: "1", label: "Meteor" },
                    { value: "2", label: "Code" }
                  ]
                  onPicked: function(v) {
                    if (root.matrixLiveMode !== "off") root.setMatrixLiveMode("off")
                    root.setNum("matrixMode", ["matrix", "mode"], Number(v))
                  }
                }

                SliderRow {
                  visible: root.matrixOn
                  rowKey: "matrixBrightness"
                  label: strings.t("matrix.brightness")
                  value: root.matrixBrightness
                  onCommitted: function(v) { root.setNum("matrixBrightness", ["matrix", "brightness"], v) }
                }

                SettingRow {
                  visible: root.matrixOn
                  rowKey: "matrixColor"
                  label: strings.t("matrix.color")

                  Row {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: Commons.Style.space(6)

                    Repeater {
                      model: root.colorSwatches
                      delegate: Rectangle {
                        required property string modelData
                        width: Commons.Style.space(18)
                        height: Commons.Style.space(18)
                        radius: width / 2
                        color: modelData
                        border.width: root.matrixColor.toLowerCase() === modelData.toLowerCase() ? 2 : 1
                        border.color: root.matrixColor.toLowerCase() === modelData.toLowerCase()
                          ? root.foreground
                          : Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.35)

                        MouseArea {
                          anchors.fill: parent
                          cursorShape: Qt.PointingHandCursor
                          onClicked: {
                            Store.setOptimistic("matrixColor", modelData)
                            root.runCtl(["matrix", "color", modelData])
                          }
                        }
                      }
                    }
                  }
                }
              }

              // ---- Live 5x5 Widgets (Zero Flash Wear) ----------------------
              Column {
                visible: root.matrixOn
                width: parent.width
                spacing: Commons.Style.space(6)

                PanelSeparator { foreground: root.foreground }

                SectionTitle { text: strings.t("section.matrixLive") }

                Row {
                  x: root.rowInset
                  width: parent.width - root.rowInset * 2
                  spacing: Commons.Style.space(4)

                  Repeater {
                    model: [
                      { value: "off", label: strings.t("matrix.live.off") },
                      { value: "cpu_gpu", label: strings.t("matrix.live.cpu") },
                      { value: "mic_alert", label: strings.t("matrix.live.mic") },
                      { value: "pomodoro", label: strings.t("matrix.live.pomo") },
                      { value: "notify", label: strings.t("matrix.live.pulse") }
                    ]
                    delegate: Rectangle {
                      required property var modelData
                      readonly property bool selected: root.matrixLiveMode === modelData.value
                      width: Math.floor((parent.width - parent.spacing * 4) / 5)
                      height: Commons.Style.space(26)
                      color: selected
                        ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.24)
                        : liveBtnMouse.containsMouse
                          ? Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.08)
                          : Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.03)
                      border.width: 1
                      border.color: selected ? root.accent : Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.16)

                      Txt {
                        anchors.centerIn: parent
                        text: modelData.label
                        color: selected ? root.foreground : root.dim
                        font.pixelSize: Commons.Style.font.caption
                        font.bold: selected
                      }

                      MouseArea {
                        id: liveBtnMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.setMatrixLiveMode(modelData.value)
                      }
                    }
                  }
                }

                Txt {
                  visible: root.matrixLiveStatus !== ""
                  x: root.rowInset
                  width: parent.width - root.rowInset * 2
                  text: root.matrixLiveStatus
                  color: root.accent
                  font.pixelSize: Commons.Style.font.caption
                }
              }

              // ---- Interactive 5x5 Pixel Painter ---------------------------
              Column {
                visible: root.matrixOn
                width: parent.width
                spacing: Commons.Style.space(8)

                PanelSeparator { foreground: root.foreground }

                SectionTitle { text: strings.t("section.matrixPaint") }

                Row {
                  x: root.rowInset
                  width: parent.width - root.rowInset * 2
                  spacing: Commons.Style.space(14)

                  Grid {
                    columns: 5
                    rows: 5
                    spacing: Commons.Style.space(4)

                    Repeater {
                      model: 25
                      delegate: Rectangle {
                        required property int index
                        readonly property string cellHex: root.paintCells[index] || "#000000"
                        width: Commons.Style.space(24)
                        height: Commons.Style.space(24)
                        radius: Commons.Style.space(4)
                        color: cellHex === "#000000"
                          ? Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.07)
                          : cellHex
                        border.width: 1
                        border.color: cellHex === "#000000"
                          ? Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.22)
                          : root.foreground

                        MouseArea {
                          anchors.fill: parent
                          cursorShape: Qt.PointingHandCursor
                          onClicked: root.togglePaintCell(index)
                        }
                      }
                    }
                  }

                  Column {
                    width: parent.width - Commons.Style.space(140) - parent.spacing
                    spacing: Commons.Style.space(8)
                    anchors.verticalCenter: parent.verticalCenter

                    Grid {
                      columns: 4
                      spacing: Commons.Style.space(6)
                      Repeater {
                        model: root.colorSwatches
                        delegate: Rectangle {
                          required property string modelData
                          width: Commons.Style.space(18)
                          height: Commons.Style.space(18)
                          radius: width / 2
                          color: modelData
                          border.width: root.paintColor.toLowerCase() === modelData.toLowerCase() ? 2 : 1
                          border.color: root.paintColor.toLowerCase() === modelData.toLowerCase()
                            ? root.foreground
                            : Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.35)
                          MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.paintColor = modelData
                          }
                        }
                      }
                    }

                    Button {
                      width: parent.width
                      text: strings.t("matrix.paint.send")
                      bordered: true
                      foreground: root.foreground
                      background: root.background
                      accent: root.accent
                      fontFamily: root.fontFamily
                      onClicked: root.sendPaintGrid()
                    }

                    Row {
                      width: parent.width
                      spacing: Commons.Style.space(4)

                      Button {
                        width: Math.floor((parent.width - parent.spacing) / 2)
                        text: strings.t("matrix.paint.fill")
                        bordered: true
                        foreground: root.foreground
                        background: root.background
                        accent: root.accent
                        fontFamily: root.fontFamily
                        onClicked: root.fillPaintGrid()
                      }

                      Button {
                        width: parent.width - Math.floor((parent.width - parent.spacing) / 2) - parent.spacing
                        text: strings.t("matrix.paint.clear")
                        bordered: true
                        foreground: root.foreground
                        background: root.background
                        accent: root.accent
                        fontFamily: root.fontFamily
                        onClicked: root.clearPaintGrid()
                      }
                    }
                  }
                }
              }
            }

            // ==== PAGE 3: DEDICATED LCD SCREEN ==============================
            Column {
              visible: root.activeTab === "lcd" && root.hasExtended
              width: parent.width
              spacing: Commons.Style.space(8)

              Column {
                width: parent.width
                spacing: Commons.Style.space(2)

                PanelSeparator { foreground: root.foreground }

                SectionTitle { text: strings.t("section.screen") }

                SegmentedRow {
                  rowKey: "lcdPage"
                  label: strings.t("screen.page")
                  value: String(root.lcdPage)
                  options: [
                    { value: "0", label: strings.t("screen.page.clock") },
                    { value: "1", label: strings.t("screen.page.custom") },
                    { value: "2", label: strings.t("screen.page.cat") },
                    { value: "3", label: strings.t("screen.page.extra") }
                  ]
                  onPicked: function(v) { root.setNum("lcdPage", ["lcd", "page"], Number(v)) }
                }

                SegmentedRow {
                  rowKey: "lcdIsland"
                  label: strings.t("screen.island")
                  value: String(root.lcdIsland)
                  options: [
                    { value: "0", label: "1" },
                    { value: "1", label: "2" },
                    { value: "2", label: "3" }
                  ]
                  onPicked: function(v) { root.setNum("lcdIsland", ["lcd", "island"], Number(v)) }
                }
              }

              Column {
                width: parent.width
                spacing: Commons.Style.space(6)

                PanelSeparator { foreground: root.foreground }

                SectionTitle { text: strings.t("section.screenTheme") }

                Button {
                  x: root.rowInset
                  width: parent.width - root.rowInset * 2
                  text: strings.t("screen.syncCat")
                  enabled: !root.lcdBusy
                  bordered: true
                  foreground: root.foreground
                  background: root.background
                  accent: root.accent
                  fontFamily: root.fontFamily
                  onClicked: root.runLcdAction("sync-cat")
                }

                Row {
                  x: root.rowInset
                  width: parent.width - root.rowInset * 2
                  spacing: Commons.Style.spacing.sm

                  Button {
                    width: Math.floor((parent.width - parent.spacing) / 2)
                    text: strings.t("screen.syncClock")
                    enabled: !root.lcdBusy
                    bordered: true
                    foreground: root.foreground
                    background: root.background
                    accent: root.accent
                    fontFamily: root.fontFamily
                    onClicked: root.runLcdAction("sync-clock")
                  }

                  Button {
                    width: parent.width - Math.floor((parent.width - parent.spacing) / 2) - parent.spacing
                    text: strings.t("screen.restoreCat")
                    enabled: !root.lcdBusy
                    bordered: true
                    foreground: root.foreground
                    background: root.background
                    accent: root.accent
                    fontFamily: root.fontFamily
                    onClicked: root.runLcdAction("restore-stock")
                  }
                }
              }

              Column {
                width: parent.width
                spacing: Commons.Style.space(6)

                PanelSeparator { foreground: root.foreground }

                SectionTitle { text: strings.t("section.screenMedia") }

                SegmentedRow {
                  rowKey: "uploadSlot"
                  label: strings.t("screen.slot")
                  value: String(root.uploadSlot)
                  options: [
                    { value: "0", label: "Slot 1" },
                    { value: "1", label: "Slot 2" }
                  ]
                  onPicked: function(v) { root.uploadSlot = Number(v) }
                }

                Button {
                  x: root.rowInset
                  width: parent.width - root.rowInset * 2
                  text: strings.t("screen.uploadMedia")
                  enabled: !root.lcdBusy
                  bordered: true
                  foreground: root.foreground
                  background: root.background
                  accent: root.accent
                  fontFamily: root.fontFamily
                  onClicked: root.pickAndUploadMedia()
                }
              }

              Txt {
                visible: root.lcdStatus !== ""
                x: root.rowInset
                width: parent.width - root.rowInset * 2
                wrapMode: Text.WordWrap
                elide: Text.ElideNone
                text: root.lcdStatus
                color: root.lcdBusy ? root.accent : root.dim
                font.pixelSize: Commons.Style.font.caption
              }
            }

            // ==== PAGE 4: KEYBOARD & MODES ==================================
            Column {
              visible: root.activeTab === "modes"
              width: parent.width
              spacing: Commons.Style.space(2)

              PanelSeparator { foreground: root.foreground }

              SectionTitle { text: strings.t("section.keyboard") }

              SegmentedRow {
                rowKey: "osMode"
                label: strings.t("keyboard.os")
                value: root.macMode ? "mac" : "win"
                options: [
                  { value: "win", label: strings.t("os.win") },
                  { value: "mac", label: strings.t("os.mac") }
                ]
                onPicked: function(v) { root.setBool("macMode", ["os", "mac"], ["os", "win"], v === "mac") }
              }

              SwitchRow {
                rowKey: "winLock"
                label: strings.t("keyboard.winLock")
                checked: root.winLock
                onActivated: root.setBool("winLock", ["winlock", "on"], ["winlock", "off"], !root.winLock)
              }

              SwitchRow {
                rowKey: "nkro"
                label: strings.t("keyboard.nkro")
                checked: root.nkro
                onActivated: root.setBool("nkro", ["nkro", "on"], ["nkro", "off"], !root.nkro)
              }

              SwitchRow {
                rowKey: "snapTap"
                label: strings.t("keyboard.snapTap")
                checked: root.snapTap
                onActivated: root.setBool("snapTap", ["snaptap", "on"], ["snaptap", "off"], !root.snapTap)
              }

              SwitchRow {
                rowKey: "wasdSwap"
                label: strings.t("keyboard.wasdSwap")
                checked: root.wasdSwap
                onActivated: root.setBool("wasdSwap", ["wasd", "on"], ["wasd", "off"], !root.wasdSwap)
              }

              SwitchRow {
                visible: root.protocolVer > 1
                rowKey: "fSwitch"
                label: strings.t("keyboard.fSwitch")
                checked: root.fSwitch
                onActivated: root.setBool("fSwitch", ["fswitch", "on"], ["fswitch", "off"], !root.fSwitch)
              }

              SegmentedRow {
                rowKey: "debounce"
                label: strings.t("keyboard.debounce")
                value: String(root.debounce)
                options: [
                  { value: "0", label: "1ms" },
                  { value: "1", label: "2ms" },
                  { value: "2", label: "4ms" },
                  { value: "3", label: "8ms" }
                ]
                onPicked: function(v) { root.setNum("debounce", ["debounce"], Number(v)) }
              }

              DropdownRow {
                id: sleepRow
                rowKey: "sleep"
                label: strings.t("keyboard.sleep")
                value: root.sleepKeyFor(root.sleepSec)
                options: root.sleepOptions
                onPicked: function(v) { root.setNum("sleepSec", ["sleep"], Number(v)) }
              }
            }
          }
        }
      }
    }
  }
}
