#!/usr/bin/env python3
"""100% local, offline USB HID controller for Qwertykeys / Neo / OwLab keyboards.

Speaks directly to vendor 0x36B0 keyboards exposing the raw-HID configuration
interface (Usage Page 0xFF60, Usage 0x61) over /dev/hidraw* using only Python's
standard library — zero network access, zero third-party dependencies.
"""

from __future__ import annotations

import errno
import fcntl
import glob
import json
import os
import re
import select
import sys
import time
from typing import Any

VENDOR_ID = 0x36B0
HID_REPORT_PREFIX = 0xAA  # 170
EXTENDED_V2_PIDS = {0x3059, 0x305A, 0x3081}

KNOWN_PIDS: dict[int, str] = {
    0x3059: "QK100 Mk2",
    0x3081: "QK100 Mk2 ISO",
    0x305A: "QK75 AIR",
    0x3112: "Neo Code 80",
    0x311C: "Neo Code 80",
    0x3110: "Neo Code 108",
    0x311B: "Neo Code 108",
    0x307E: "Neo Code 75 ISO",
    0x314D: "Neo Code 75",
    0x307F: "Neo Code 98 ISO",
    0x314F: "Neo Code 98",
    0x31BA: "OWARIA80",
    0x31D2: "OW80",
}

CMD_START_COMM = 16
CMD_STOP_COMM = 17
CMD_GET_DEVICEINFO = 18
CMD_GET_FUNCINFO = 20
CMD_SET_FUNCINFO = 21
CMD_GET_BATTERY_STATUS = 48

ACK_OK = 85  # 0x55
CHUNK_SIZE = 56

BACKLIGHT_MODES: dict[int, str] = {
    1: "Wave",
    2: "Spectrum",
    3: "Breathing",
    4: "Static",
    5: "Afterglow",
    6: "Ripple",
    7: "Windmill",
    8: "Waterfall",
    9: "Marquee",
    10: "Fountain",
    11: "Sound Wave",
    12: "Candy",
    13: "Raindrop",
    15: "Row Flash",
    16: "Key Flash",
    17: "Dual Trace",
    18: "Cross",
    19: "Starlight",
    253: "Custom",
}

LOGO_MODES: dict[int, str] = {
    1: "Rainbow",
    2: "Spectrum",
    3: "Breathing",
    4: "Static",
    5: "Gradient",
}

SIDE_MODES: dict[int, str] = {
    1: "Mode 1",
    2: "Mode 2",
    3: "Mode 3",
    4: "Static",
}

MATRIX_MODES: dict[int, str] = {
    0: "Typewriter",
    1: "Meteor",
    2: "Code Rain",
}


def _sanitize_text(val: str, max_len: int = 48) -> str:
    cleaned = re.sub(r"[\x00-\x1f\x7f<>]", "", str(val or "")).strip()
    return cleaned[:max_len]


def find_hidraw_device() -> tuple[str, int, str] | None:
    """Locate any connected Qwertykeys/Neo/OwLab (0x36B0) raw-HID config interface.

    Strictly matches the vendor raw-HID interface (bInterfaceClass=03,
    bInterfaceSubClass=00, bInterfaceProtocol=00, Usage Page 0xFF60 / Usage 0x61)
    so boot keyboard and NKRO keystroke hidraw nodes are never opened.
    """
    for sys_dir in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        uevent_path = os.path.join(sys_dir, "device", "uevent")
        rd_path = os.path.join(sys_dir, "device", "report_descriptor")
        usb_if_dir = os.path.realpath(os.path.join(sys_dir, "device", ".."))
        try:
            uevent = open(uevent_path, "r", encoding="utf-8", errors="ignore").read()
            m_id = re.search(r"HID_ID=[0-9A-Fa-f]+:0*([0-9A-Fa-f]+):0*([0-9A-Fa-f]+)", uevent)
            if not m_id:
                continue
            vid = int(m_id.group(1), 16)
            pid = int(m_id.group(2), 16)
            if vid != VENDOR_ID:
                continue
            # Ensure this is the non-boot vendor HID interface (03/00/00)
            iface_cls = open(os.path.join(usb_if_dir, "bInterfaceClass"), "r", encoding="utf-8").read().strip()
            iface_sub = open(os.path.join(usb_if_dir, "bInterfaceSubClass"), "r", encoding="utf-8").read().strip()
            iface_pro = open(os.path.join(usb_if_dir, "bInterfaceProtocol"), "r", encoding="utf-8").read().strip()
            if (iface_cls, iface_sub, iface_pro) != ("03", "00", "00"):
                continue
            rd = open(rd_path, "rb").read()
            if rd[:5] != bytes([0x06, 0x60, 0xFF, 0x09, 0x61]):
                continue
            m_name = re.search(r"HID_NAME=(.+)", uevent)
            raw_name = m_name.group(1).strip() if m_name else ""
            raw_name = re.sub(r"^RDMCTMZT\s+", "", raw_name, flags=re.I)
            friendly = KNOWN_PIDS.get(pid) or _sanitize_text(raw_name) or f"Qwertykeys ({pid:04X})"
            return "/dev/" + os.path.basename(sys_dir), pid, friendly
        except OSError:
            continue
    return None


class QKHidDevice:
    def __init__(self, path: str, pid: int, name: str) -> None:
        self.path = path
        self.pid = pid
        self.name = name
        self.fd = os.open(path, os.O_RDWR)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX)
        except OSError:
            pass

    def close(self) -> None:
        try:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            os.close(self.fd)
        except OSError:
            pass

    def __enter__(self) -> "QKHidDevice":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def _xfer(self, cmd: int, payload: list[int] | tuple[int, ...] = (), timeout: float = 0.8) -> list[int]:
        pkt = bytearray(65)
        pkt[0] = 0x00  # Linux hidraw report ID 0
        pkt[1] = HID_REPORT_PREFIX
        pkt[2] = cmd & 0xFF
        for i, b in enumerate(payload):
            if 3 + i < 65:
                pkt[3 + i] = b & 0xFF
        os.write(self.fd, pkt)
        deadline = time.monotonic() + timeout
        while True:
            rem = deadline - time.monotonic()
            if rem <= 0:
                raise TimeoutError(f"Timed out waiting for HID response to cmd {cmd}")
            r, _, _ = select.select([self.fd], [], [], rem)
            if not r:
                raise TimeoutError(f"Timed out waiting for HID response to cmd {cmd}")
            resp = list(os.read(self.fd, 64))
            if len(resp) >= 8 and resp[0] == HID_REPORT_PREFIX and resp[1] == (cmd & 0xFF):
                return resp

    def start_comm(self) -> None:
        self._xfer(CMD_START_COMM, [0, 0, 0])

    def stop_comm(self) -> None:
        try:
            self._xfer(CMD_STOP_COMM, [0, 0, 0], timeout=0.3)
        except TimeoutError:
            pass

    def read_device_info(self) -> dict[str, Any]:
        resp = self._xfer(CMD_GET_DEVICEINFO, [0, 0, CHUNK_SIZE])
        if resp[7] != ACK_OK:
            time.sleep(0.05)
            resp = self._xfer(CMD_GET_DEVICEINFO, [0, 0, CHUNK_SIZE])
        n = resp[8:55]
        proto_ver = max(1, n[8])
        pid = (n[5] << 8) | n[4]
        if pid == 0:
            pid = self.pid
        fw = (n[7] << 8) | n[6]

        if proto_ver == 1:
            return {
                "vendor_id": f"0x{((n[3] << 8) | n[2]):04x}",
                "product_id": pid,
                "product_id_hex": f"0x{pid:04x}",
                "firmware_ver": fw,
                "protocol_ver": 1,
                "extended_v2": False,
                "show_light": n[14] == 1,
                "light_max_brightness": max(1, n[16]),
                "light_max_speed": max(1, n[17]),
                "show_logo": n[19] == 1,
                "logo_max_brightness": max(1, n[21]),
                "logo_max_speed": max(1, n[22]),
                "show_side": n[23] == 1,
                "side_max_brightness": max(1, n[25]),
                "side_max_speed": max(1, n[26]),
                "has_matrix": False,
                "matrix_max_brightness": 40,
                "matrix_max_speed": 4,
            }

        return {
            "vendor_id": f"0x{((n[3] << 8) | n[2]):04x}",
            "product_id": pid,
            "product_id_hex": f"0x{pid:04x}",
            "firmware_ver": fw,
            "protocol_ver": proto_ver,
            "extended_v2": pid in EXTENDED_V2_PIDS,
            "show_light": n[14] == 1,
            "light_max_brightness": max(1, n[16]),
            "light_max_speed": max(1, n[17]),
            "show_logo": n[19] == 1,
            "logo_max_brightness": max(1, n[22]),
            "logo_max_speed": max(1, n[23]),
            "show_side": n[25] == 1,
            "side_max_brightness": max(1, n[28]),
            "side_max_speed": max(1, n[29]),
            "has_matrix": n[31] == 1,
            "matrix_max_brightness": max(1, n[35]),
            "matrix_max_speed": max(1, n[36]),
        }

    def read_battery(self) -> dict[str, Any]:
        try:
            resp = self._xfer(CMD_GET_BATTERY_STATUS, [0, 0, 0], timeout=0.4)
            if resp[7] != ACK_OK:
                return {"percent": -1, "charging": False}
            return {
                "percent": max(0, min(100, int(resp[8]))),
                "charging": bool(resp[9]),
            }
        except TimeoutError:
            return {"percent": -1, "charging": False}

    def read_func_raw(self, info: dict[str, Any]) -> list[int]:
        if info["protocol_ver"] == 1:
            read_len = 42
        elif info["extended_v2"]:
            read_len = 76
        else:
            read_len = 59
        raw: list[int] = []
        offset = 0
        while offset < read_len:
            length = min(CHUNK_SIZE, read_len - offset)
            resp = self._xfer(CMD_GET_FUNCINFO, [offset & 0xFF, (offset >> 8) & 0xFF, length])
            if resp[7] != ACK_OK:
                time.sleep(0.05)
                resp = self._xfer(CMD_GET_FUNCINFO, [offset & 0xFF, (offset >> 8) & 0xFF, length])
            if resp[7] != ACK_OK:
                raise RuntimeError(f"GET_FUNCINFO failed at offset {offset} (status={resp[7]})")
            raw.extend(resp[8 : 8 + length])
            offset += length
        return raw

    def write_func_raw(self, info: dict[str, Any], raw: list[int]) -> None:
        if info["protocol_ver"] == 1:
            write_len = 42
        elif info["extended_v2"]:
            write_len = 128
        else:
            write_len = 64
        buf = [0] * write_len
        for i, v in enumerate(raw[:write_len]):
            buf[i] = v & 0xFF
        offset = 0
        while offset < write_len:
            length = min(CHUNK_SIZE, write_len - offset)
            chunk = buf[offset : offset + length]
            payload = [offset & 0xFF, (offset >> 8) & 0xFF, length, 0, 0, 0, *chunk]
            resp = self._xfer(CMD_SET_FUNCINFO, payload)
            if resp[7] != ACK_OK:
                raise RuntimeError(f"SET_FUNCINFO failed at offset {offset} (status={resp[7]})")
            offset += length


    def write_matrix_frame(self, rgb75: bytes | list[int]) -> None:
        buf = list(rgb75[:75])
        if len(buf) < 75:
            buf.extend([0] * (75 - len(buf)))
        r0 = self._xfer(59, [0, 0, 56, 0, 0, 0, *buf[:56]])
        r1 = self._xfer(59, [56, 0, 19, 0, 0, 0, *buf[56:75]])
        rs = self._xfer(60, [0, 0, 56, 0])
        if r0[7] != ACK_OK or r1[7] != ACK_OK or rs[7] != ACK_OK:
            raise RuntimeError(f"Matrix frame sync failed ({r0[7]}, {r1[7]}, {rs[7]})")

    def close_matrix_sync(self) -> None:
        self._xfer(61, [0, 0, 56, 0])


def _u24_le_decode(b0: int, b1: int, b2: int) -> int:
    return (b2 << 16) | (b1 << 8) | b0


def _u24_le_encode(val: int) -> tuple[int, int, int]:
    val = max(0, min(0xFFFFFF, int(val)))
    return val & 0xFF, (val >> 8) & 0xFF, (val >> 16) & 0xFF


def _rgb_hex(r: int, g: int, b: int) -> str:
    return f"#{r & 0xFF:02x}{g & 0xFF:02x}{b & 0xFF:02x}"


def _parse_rgb_hex(s: str) -> tuple[int, int, int]:
    s = s.strip().lstrip("#")
    if len(s) != 6:
        raise ValueError(f"Expected 6-digit hex color (e.g. ff00aa), got: {s}")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def _parse_bool(s: str) -> bool:
    v = s.strip().lower()
    if v in ("1", "true", "on", "yes"):
        return True
    if v in ("0", "false", "off", "no"):
        return False
    raise ValueError(f"Expected on/off, got: {s}")


def decode_state(name: str, info: dict[str, Any], raw: list[int], bat: dict[str, Any]) -> dict[str, Any]:
    v1 = info["protocol_ver"] == 1
    ext = info["extended_v2"] and len(raw) >= 65
    l_max_b = info["light_max_brightness"]
    l_max_s = info["light_max_speed"]
    lg_max_b = info["logo_max_brightness"]
    lg_max_s = info["logo_max_speed"]
    sd_max_b = info["side_max_brightness"]
    sd_max_s = info["side_max_speed"]
    m_max_b = info["matrix_max_brightness"]
    m_max_s = info["matrix_max_speed"]

    # Common indices 0..28 across v1 and v2/v3
    state: dict[str, Any] = {
        "device_name": _sanitize_text(name),
        "product_id": info["product_id_hex"],
        "firmware_ver": info["firmware_ver"],
        "protocol_ver": info["protocol_ver"],
        "battery_pct": bat["percent"],
        "charging": bat["charging"],
        # Capabilities
        "show_light": info["show_light"],
        "show_logo": info["show_logo"],
        "show_side": info["show_side"],
        "has_matrix": info["has_matrix"],
        "has_extended": ext,
        # Backlight (active-low: 0 = ON, 1 = OFF)
        "light_on": raw[1] == 0,
        "light_mode": raw[2],
        "light_mode_name": BACKLIGHT_MODES.get(raw[2], f"Mode {raw[2]}"),
        "light_brightness": round(raw[3] * 100 / l_max_b),
        "light_speed": max(0, min(l_max_s, l_max_s - raw[4])),
        "light_rainbow": raw[5] != 0,
        "light_color": _rgb_hex(raw[7], raw[8], raw[9]),
        "light_direction": raw[61] if ext else 0,
        # Logo bar (active-low: 0 = ON, 1 = OFF)
        "logo_on": raw[11] == 0,
        "logo_mode": raw[12],
        "logo_mode_name": LOGO_MODES.get(raw[12], f"Mode {raw[12]}"),
        "logo_brightness": round(raw[13] * 100 / lg_max_b),
        "logo_speed": max(0, min(lg_max_s, lg_max_s - raw[14])),
        "logo_rainbow": raw[15] != 0,
        "logo_color": _rgb_hex(raw[17], raw[18], raw[19]),
        "pickup_on": (raw[63] != 0) if ext else False,
        "pickup_direction": raw[64] if ext else 0,
        # Side light (active-low: 0 = ON, 1 = OFF)
        "side_on": raw[20] == 0,
        "side_mode": raw[21],
        "side_mode_name": SIDE_MODES.get(raw[21], f"Mode {raw[21]}"),
        "side_brightness": round(raw[22] * 100 / sd_max_b),
        "side_speed": max(0, min(sd_max_s, sd_max_s - raw[23])),
        "side_rainbow": raw[24] != 0,
        "side_color": _rgb_hex(raw[26], raw[27], raw[28]),
    }

    if v1:
        state.update({
            "matrix_on": False,
            "matrix_mode": 0,
            "matrix_mode_name": "Typewriter",
            "matrix_brightness": 0,
            "matrix_speed": 0,
            "matrix_rainbow": False,
            "matrix_color": "#ffffff",
            "nkro": raw[29] != 0,
            "mac_mode": raw[30] != 0,
            "win_lock": raw[31] != 0,
            "wasd_swap": raw[32] != 0,
            "debounce": raw[33],
            "layer": raw[34],
            "f_switch": False,
            "sleep_sec": _u24_le_decode(raw[35], raw[36], raw[37]),
            "deep_sleep_sec": _u24_le_decode(raw[38], raw[39], raw[40]),
            "snap_tap": raw[41] != 0,
            "numlock_mode": False,
        })
    else:
        state.update({
            # Dot-matrix light switch is active-low (0 = ON, 1 = OFF), matching backlight/logo/side
            "matrix_on": raw[29] == 0,
            "matrix_mode": raw[30],
            "matrix_mode_name": MATRIX_MODES.get(raw[30], f"Mode {raw[30]}"),
            "matrix_brightness": round(raw[31] * 100 / m_max_b),
            "matrix_speed": max(0, min(m_max_s, m_max_s - raw[32])),
            "matrix_rainbow": raw[33] != 0,
            "matrix_color": _rgb_hex(raw[35], raw[36], raw[37]),
            "nkro": raw[38] != 0,
            "mac_mode": raw[39] != 0,
            "win_lock": raw[40] != 0,
            "wasd_swap": raw[41] != 0,
            "debounce": raw[42],
            "layer": raw[43],
            "f_switch": raw[44] == 1,
            "sleep_sec": _u24_le_decode(raw[46], raw[47], raw[48]),
            "deep_sleep_sec": _u24_le_decode(raw[49], raw[50], raw[51]),
            "snap_tap": raw[58] == 1,
            "numlock_mode": (raw[62] == 1) if ext else False,
            "lcd_page": raw[59] if ext else 0,
            "lcd_island": raw[60] if ext else 0,
        })
    return state


def apply_command(info: dict[str, Any], raw: list[int], args: list[str]) -> bool:
    """Mutate raw funcInfo bytes in place. Returns True if modified."""
    if not args or args[0] == "status":
        return False

    cmd = args[0].lower()
    sub = args[1].lower() if len(args) > 1 else ""
    val = args[2] if len(args) > 2 else ""

    v1 = info["protocol_ver"] == 1
    ext = info["extended_v2"] and len(raw) >= 65
    l_max_b = info["light_max_brightness"]
    l_max_s = info["light_max_speed"]
    lg_max_b = info["logo_max_brightness"]
    lg_max_s = info["logo_max_speed"]
    sd_max_b = info["side_max_brightness"]
    sd_max_s = info["side_max_speed"]
    m_max_b = info["matrix_max_brightness"]
    m_max_s = info["matrix_max_speed"]

    if cmd == "light":
        if sub in ("on", "off"):
            raw[1] = 0 if sub == "on" else 1
        elif sub == "mode":
            raw[2] = max(0, min(255, int(val)))
        elif sub == "brightness":
            raw[3] = round(max(0, min(100, int(val))) * l_max_b / 100)
        elif sub == "speed":
            raw[4] = l_max_s - max(0, min(l_max_s, int(val)))
        elif sub == "rainbow":
            raw[5] = 1 if _parse_bool(val) else 0
        elif sub == "color":
            r, g, b = _parse_rgb_hex(val)
            raw[5] = 0
            raw[7], raw[8], raw[9] = r, g, b
        elif sub == "direction" and ext:
            raw[61] = 1 if int(val) else 0
        else:
            raise ValueError(f"Unknown light subcommand: {sub}")
        return True

    if cmd == "logo":
        if sub in ("on", "off"):
            raw[11] = 0 if sub == "on" else 1
        elif sub == "mode":
            raw[12] = max(1, min(5, int(val)))
        elif sub == "brightness":
            raw[13] = round(max(0, min(100, int(val))) * lg_max_b / 100)
        elif sub == "speed":
            raw[14] = lg_max_s - max(0, min(lg_max_s, int(val)))
        elif sub == "rainbow":
            raw[15] = 1 if _parse_bool(val) else 0
        elif sub == "color":
            r, g, b = _parse_rgb_hex(val)
            raw[15] = 0
            raw[17], raw[18], raw[19] = r, g, b
        else:
            raise ValueError(f"Unknown logo subcommand: {sub}")
        return True

    if cmd == "side":
        if sub in ("on", "off"):
            raw[20] = 0 if sub == "on" else 1
        elif sub == "mode":
            raw[21] = max(1, min(10, int(val)))
        elif sub == "brightness":
            raw[22] = round(max(0, min(100, int(val))) * sd_max_b / 100)
        elif sub == "speed":
            raw[23] = sd_max_s - max(0, min(sd_max_s, int(val)))
        elif sub == "rainbow":
            raw[24] = 1 if _parse_bool(val) else 0
        elif sub == "color":
            r, g, b = _parse_rgb_hex(val)
            raw[24] = 0
            raw[26], raw[27], raw[28] = r, g, b
        else:
            raise ValueError(f"Unknown side subcommand: {sub}")
        return True

    if cmd == "pickup" and ext:
        if sub in ("on", "off"):
            raw[63] = 1 if sub == "on" else 0
        elif sub == "direction":
            raw[64] = 1 if int(val) else 0
        else:
            raise ValueError(f"Unknown pickup subcommand: {sub}")
        return True

    if cmd == "matrix" and not v1:
        if sub in ("on", "off"):
            raw[29] = 0 if sub == "on" else 1
        elif sub == "mode":
            raw[30] = max(0, min(2, int(val)))
        elif sub == "brightness":
            raw[31] = round(max(0, min(100, int(val))) * m_max_b / 100)
        elif sub == "speed":
            raw[32] = m_max_s - max(0, min(m_max_s, int(val)))
        elif sub == "rainbow":
            raw[33] = 1 if _parse_bool(val) else 0
        elif sub == "color":
            r, g, b = _parse_rgb_hex(val)
            raw[33] = 0
            raw[35], raw[36], raw[37] = r, g, b
        else:
            raise ValueError(f"Unknown matrix subcommand: {sub}")
        return True

    # Keyboard mode indices differ between protocol v1 and v2/v3
    idx_nkro = 29 if v1 else 38
    idx_mac = 30 if v1 else 39
    idx_winlock = 31 if v1 else 40
    idx_wasd = 32 if v1 else 41
    idx_debounce = 33 if v1 else 42
    idx_layer = 34 if v1 else 43
    idx_sleep = 35 if v1 else 46
    idx_deepsleep = 38 if v1 else 49
    idx_snaptap = 41 if v1 else 58

    if cmd == "os":
        raw[idx_mac] = 1 if sub in ("mac", "macos") else 0
        return True
    if cmd == "winlock":
        raw[idx_winlock] = 1 if _parse_bool(sub) else 0
        return True
    if cmd == "nkro":
        raw[idx_nkro] = 1 if _parse_bool(sub) else 0
        return True
    if cmd == "wasd":
        raw[idx_wasd] = 1 if _parse_bool(sub) else 0
        return True
    if cmd == "debounce":
        raw[idx_debounce] = max(0, min(3, int(sub)))
        return True
    if cmd == "layer":
        raw[idx_layer] = max(0, min(3, int(sub)))
        return True
    if cmd == "fswitch" and not v1:
        raw[44] = 1 if _parse_bool(sub) else 0
        return True
    if cmd == "snaptap":
        raw[idx_snaptap] = 1 if _parse_bool(sub) else 0
        return True
    if cmd == "numlock" and ext:
        raw[62] = 1 if _parse_bool(sub) else 0
        return True
    if cmd == "lcd" and ext:
        if sub == "page":
            raw[59] = max(0, min(3, int(val)))
        elif sub == "island":
            raw[60] = max(0, min(2, int(val)))
        else:
            raise ValueError(f"Unknown lcd subcommand: {sub}")
        return True
    if cmd == "sleep":
        b0, b1, b2 = _u24_le_encode(int(sub))
        raw[idx_sleep], raw[idx_sleep + 1], raw[idx_sleep + 2] = b0, b1, b2
        return True
    if cmd == "deepsleep":
        b0, b1, b2 = _u24_le_encode(int(sub))
        raw[idx_deepsleep], raw[idx_deepsleep + 1], raw[idx_deepsleep + 2] = b0, b1, b2
        return True

    raise ValueError(f"Unknown command: {' '.join(args)}")


def main() -> int:
    argv = sys.argv[1:]
    json_mode = False
    if "--json" in argv:
        json_mode = True
        argv = [a for a in argv if a != "--json"]

    found = find_hidraw_device()
    if not found:
        out = {"connected": False, "error": ""}
        print(json.dumps(out) if json_mode else "No Qwertykeys/Neo/OwLab (36B0) keyboard detected")
        return 0 if json_mode else 1

    path, pid, name = found
    # Direct RAM-only 5x5 dot-matrix frame commands (zero flash wear)
    if len(argv) >= 2 and argv[0] == "matrix" and argv[1] in ("frame", "sync-close"):
        try:
            with QKHidDevice(path, pid, name) as dev:
                dev.start_comm()
                try:
                    if argv[1] == "frame":
                        if len(argv) < 3:
                            raise ValueError("Usage: matrix frame <150-hex-chars>")
                        raw_rgb = bytes.fromhex(argv[2].strip())
                        dev.write_matrix_frame(raw_rgb)
                    else:
                        dev.close_matrix_sync()
                finally:
                    dev.stop_comm()
            out = {"connected": True, "ok": True, "action": f"matrix-{argv[1]}"}
            print(json.dumps(out) if json_mode else f"OK: matrix {argv[1]}")
            return 0
        except Exception as exc:
            out = {"connected": True, "ok": False, "error": _sanitize_text(str(exc), 120)}
            print(json.dumps(out) if json_mode else f"Error: {exc}")
            return 0 if json_mode else 1

    try:
        with QKHidDevice(path, pid, name) as dev:
            dev.start_comm()
            try:
                info = dev.read_device_info()
                raw = dev.read_func_raw(info)
                if apply_command(info, raw, argv):
                    dev.write_func_raw(info, raw)
                    dev.stop_comm()
                    time.sleep(0.05)
                    dev.start_comm()
                    raw = dev.read_func_raw(info)
                bat = dev.read_battery()
            finally:
                dev.stop_comm()
    except PermissionError:
        out = {"connected": True, "error": "permission", "device_name": name}
        print(json.dumps(out) if json_mode else f"Permission denied opening {path}")
        return 0 if json_mode else 1
    except OSError as exc:
        err = "permission" if exc.errno in (errno.EACCES, errno.EPERM) else _sanitize_text(str(exc), 120)
        out = {"connected": exc.errno in (errno.EACCES, errno.EPERM), "error": err, "device_name": name}
        print(json.dumps(out) if json_mode else f"HID error: {exc}")
        return 0 if json_mode else 1
    except Exception as exc:
        out = {"connected": True, "error": _sanitize_text(str(exc), 120), "device_name": name}
        print(json.dumps(out) if json_mode else f"Error: {exc}")
        return 0 if json_mode else 1

    state = decode_state(name, info, raw, bat)
    if json_mode:
        print(json.dumps({"connected": True, "error": "", "hidraw": path, "state": state}))
    else:
        chg = " (charging)" if state["charging"] else ""
        bat_str = f"{state['battery_pct']}%{chg}" if state["battery_pct"] >= 0 else "N/A"
        print(f"{state['device_name']} ({path}, {state['product_id']}, fw {state['firmware_ver']}, proto v{state['protocol_ver']})")
        print(f"  Battery:   {bat_str}")
        if state["show_light"]:
            print(f"  Backlight: {'ON' if state['light_on'] else 'OFF'} | {state['light_mode_name']} | {state['light_brightness']}% | spd {state['light_speed']} | {'Rainbow' if state['light_rainbow'] else state['light_color']}")
        if state["show_logo"]:
            print(f"  Logo Bar:  {'ON' if state['logo_on'] else 'OFF'} | {state['logo_mode_name']} | {state['logo_brightness']}%")
        if state["show_side"]:
            print(f"  Side Bar:  {'ON' if state['side_on'] else 'OFF'} | {state['side_mode_name']} | {state['side_brightness']}%")
        if state["has_matrix"]:
            print(f"  Matrix:    {'ON' if state['matrix_on'] else 'OFF'} | {state['matrix_mode_name']} | {state['matrix_brightness']}%")
        print(f"  Modes:     {'Mac' if state['mac_mode'] else 'Win'} | {'NKRO' if state['nkro'] else '6KRO'} | WinLock: {'ON' if state['win_lock'] else 'OFF'} | SnapTap: {'ON' if state['snap_tap'] else 'OFF'} | Debounce: {state['debounce']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
