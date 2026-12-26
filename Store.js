.pragma library

// Shared state and coalesced HID command queue across every mounted
// dchristensen8.qwertykeys bar widget (one per monitor), so slider and toggle
// edits never race on /dev/hidraw*.

var listeners = []
var leader = null
var pendingCmds = []
var running = false

var state = {
  deviceConnected: false,
  deviceError: "",
  deviceName: "Qwertykeys Hub",
  firmwareVer: 0,
  protocolVer: 2,
  batteryPct: -1,
  charging: false,
  showLight: true,
  showLogo: false,
  showSide: false,
  hasMatrix: false,
  hasExtended: false,
  lightOn: true,
  lightMode: 16,
  lightModeName: "Key Flash",
  lightBrightness: 100,
  lightSpeed: 3,
  lightRainbow: true,
  lightColor: "#ff0000",
  lightDirection: 0,
  logoOn: true,
  logoMode: 5,
  logoBrightness: 100,
  sideOn: true,
  sideMode: 1,
  sideBrightness: 100,
  pickupOn: false,
  matrixOn: false,
  matrixMode: 2,
  matrixBrightness: 15,
  matrixColor: "#ff0000",
  lcdPage: 0,
  lcdIsland: 0,
  nkro: true,
  macMode: false,
  winLock: false,
  wasdSwap: false,
  debounce: 3,
  fSwitch: false,
  snapTap: false,
  sleepSec: 180
}

var FIELD_MAP = [
  ["device_name", "deviceName", "str"],
  ["firmware_ver", "firmwareVer", "num"],
  ["protocol_ver", "protocolVer", "num"],
  ["battery_pct", "batteryPct", "num"],
  ["charging", "charging", "bool"],
  ["show_light", "showLight", "bool"],
  ["show_logo", "showLogo", "bool"],
  ["show_side", "showSide", "bool"],
  ["has_matrix", "hasMatrix", "bool"],
  ["has_extended", "hasExtended", "bool"],
  ["light_on", "lightOn", "bool"],
  ["light_mode", "lightMode", "num"],
  ["light_mode_name", "lightModeName", "str"],
  ["light_brightness", "lightBrightness", "num"],
  ["light_speed", "lightSpeed", "num"],
  ["light_rainbow", "lightRainbow", "bool"],
  ["light_color", "lightColor", "str"],
  ["light_direction", "lightDirection", "num"],
  ["logo_on", "logoOn", "bool"],
  ["logo_mode", "logoMode", "num"],
  ["logo_brightness", "logoBrightness", "num"],
  ["side_on", "sideOn", "bool"],
  ["side_mode", "sideMode", "num"],
  ["side_brightness", "sideBrightness", "num"],
  ["pickup_on", "pickupOn", "bool"],
  ["matrix_on", "matrixOn", "bool"],
  ["matrix_mode", "matrixMode", "num"],
  ["matrix_brightness", "matrixBrightness", "num"],
  ["matrix_color", "matrixColor", "str"],
  ["lcd_page", "lcdPage", "num"],
  ["lcd_island", "lcdIsland", "num"],
  ["nkro", "nkro", "bool"],
  ["mac_mode", "macMode", "bool"],
  ["win_lock", "winLock", "bool"],
  ["wasd_swap", "wasdSwap", "bool"],
  ["debounce", "debounce", "num"],
  ["f_switch", "fSwitch", "bool"],
  ["snap_tap", "snapTap", "bool"],
  ["sleep_sec", "sleepSec", "num"]
]

function cmdSlot(args) {
  if (!args || args.length === 0) return ""
  if (args[0] === "status") return "status"
  if (args[0] === "light" || args[0] === "logo" || args[0] === "side" || args[0] === "matrix" || args[0] === "pickup" || args[0] === "lcd") {
    var sub = args.length > 1 ? args[1] : ""
    if (sub === "on" || sub === "off") return args[0] + "_on"
    return args[0] + "_" + sub
  }
  return args[0]
}

function isLeader(panel) {
  return leader === panel
}

function register(panel) {
  if (listeners.indexOf(panel) < 0) listeners.push(panel)
  if (!leader) leader = panel
  panel.syncFromStore(state)
}

function unregister(panel) {
  listeners = listeners.filter(function(p) { return p !== panel })
  if (leader === panel) {
    var wasRunning = running
    running = false
    leader = listeners.length > 0 ? listeners[0] : null
    if (leader) {
      if (wasRunning) enqueue(["status"], leader)
      else if (pendingCmds.length > 0) drainNext()
    }
  }
}

function broadcast() {
  for (var i = 0; i < listeners.length; i++) {
    listeners[i].syncFromStore(state)
  }
}

function setOptimistic(prop, value) {
  state[prop] = value
  broadcast()
}

function hasPendingSlot(slot) {
  for (var i = 0; i < pendingCmds.length; i++) {
    if (cmdSlot(pendingCmds[i]) === slot) return true
  }
  return false
}

function enqueue(args, runner) {
  if (!leader) leader = runner
  if (running) {
    var slot = cmdSlot(args)
    pendingCmds = pendingCmds.filter(function(c) { return cmdSlot(c) !== slot })
    pendingCmds.push(args)
    return
  }
  running = true
  leader.execCli(args)
}

function drainNext() {
  if (!leader || running || pendingCmds.length === 0) return
  var next = pendingCmds.shift()
  running = true
  leader.execCli(next)
}

function applySnapshot(raw) {
  var trimmed = String(raw || "").trim()
  if (!trimmed) return
  var data
  try {
    data = JSON.parse(trimmed)
  } catch (e) {
    return
  }
  state.deviceConnected = Boolean(data.connected)
  state.deviceError = data.error ? String(data.error) : ""
  if (data.device_name) state.deviceName = String(data.device_name)
  if (!state.deviceConnected) {
    broadcast()
    return
  }
  var st = data.state
  if (st && typeof st === "object") {
    for (var i = 0; i < FIELD_MAP.length; i++) {
      var key = FIELD_MAP[i][0]
      var prop = FIELD_MAP[i][1]
      var kind = FIELD_MAP[i][2]
      if (st[key] === null || st[key] === undefined) continue
      if (hasPendingSlot(key)) continue
      if (kind === "bool") state[prop] = Boolean(st[key])
      else if (kind === "str") state[prop] = String(st[key])
      else state[prop] = Number(st[key])
    }
  }
  broadcast()
}

function finishExec(raw) {
  running = false
  applySnapshot(raw)
  drainNext()
}
