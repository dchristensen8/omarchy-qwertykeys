#!/usr/bin/env python3
"""Offline Omarchy theme-syncer for the QK100 Mk2 tapping-cat LCD screen.

Recolors the stock IGM tapping-cat sprite pack (cat.stock.bin) to match the
active Omarchy theme's colors.toml, syncs LCD clock + time/battery/icon colors,
and flashes it directly over local USB HID (1919:1919) — zero browser/cloud.
"""

from __future__ import annotations

import datetime
import fcntl
import glob
import json
import math
import os
import re
import select
import struct
import sys
import time
from typing import Any

KB_VENDOR_ID = 0x36B0
LCD_VENDOR_ID = 0x1919
LCD_PRODUCT_ID = 0x1919

BACKUP_DIR = os.path.expanduser("~/.local/share/omarchy-qwertykeys/backups")
STOCK_CAT_PATH = os.path.join(BACKUP_DIR, "cat.stock.bin")
STOCK_LCD_CFG_PATH = os.path.join(BACKUP_DIR, "lcd_config.stock.json")

THEME_PATHS = [
    os.path.expanduser("~/.local/state/omarchy/current/theme/colors.toml"),
    os.path.expanduser("~/.config/omarchy/current/theme/colors.toml"),
]


def _parse_hex(s: str, default: tuple[int, int, int]) -> tuple[int, int, int]:
    m = re.search(r"#?([0-9a-fA-F]{6})", str(s or ""))
    if not m:
        return default
    h = m.group(1)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def load_omarchy_theme() -> dict[str, Any]:
    """Read active Omarchy theme colors.toml with sensible dark defaults."""
    raw: dict[str, str] = {}
    theme_path = ""
    for p in THEME_PATHS:
        if os.path.isfile(p):
            theme_path = p
            for line in open(p, "r", encoding="utf-8", errors="ignore"):
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                raw[k.strip()] = v.strip().strip('"').strip("'")
            break

    bg = _parse_hex(raw.get("background", ""), (14, 17, 26))
    dark_bg = _parse_hex(raw.get("darker_background", raw.get("dark_background", "")), (max(0, bg[0] - 8), max(0, bg[1] - 8), max(0, bg[2] - 8)))
    light_bg = _parse_hex(raw.get("lighter_background", ""), (min(255, bg[0] + 16), min(255, bg[1] + 20), min(255, bg[2] + 18)))
    fg = _parse_hex(raw.get("foreground", ""), (236, 244, 239))
    accent = _parse_hex(raw.get("accent", ""), (0, 255, 120))
    cyan = _parse_hex(raw.get("cyan", raw.get("bright_cyan", "")), (0, 234, 255))
    yellow = _parse_hex(raw.get("yellow", raw.get("bright_yellow", "")), (255, 188, 31))
    green = _parse_hex(raw.get("green", raw.get("bright_green", "")), (12, 223, 135))
    magenta = _parse_hex(raw.get("magenta", raw.get("bright_magenta", "")), (194, 81, 251))
    selection = _parse_hex(raw.get("selection", raw.get("selection_background", "")), light_bg)
    mode = raw.get("mode", "dark").lower()

    return {
        "path": theme_path,
        "mode": mode,
        "bg": bg,
        "dark_bg": dark_bg,
        "light_bg": light_bg,
        "fg": fg,
        "accent": accent,
        "cyan": cyan,
        "yellow": yellow,
        "green": green,
        "magenta": magenta,
        "selection": selection,
    }


def _lerp_rgb(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(round(a[0] + (b[0] - a[0]) * t)),
        int(round(a[1] + (b[1] - a[1]) * t)),
        int(round(a[2] + (b[2] - a[2]) * t)),
    )


def _rgb_to_be565(r: int, g: int, b: int) -> tuple[int, int]:
    v = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
    return (v >> 8) & 0xFF, v & 0xFF


def recolor_cat_igm(stock_bytes: bytes, theme: dict[str, Any]) -> bytes:
    """Recolor stock IGM cat.bin sprites (BG + mini-keyboard) to match theme."""
    magic, ver, count = struct.unpack_from("<4sII", stock_bytes, 0)
    if magic != b"IGM\x00":
        raise ValueError(f"Invalid IGM magic: {magic!r}")

    out = bytearray(stock_bytes)
    entries = [struct.unpack_from("<6I", stock_bytes, 12 + i * 24) for i in range(count)]

    bg = theme["bg"]
    dark_bg = theme["dark_bg"]
    light_bg = theme["light_bg"]
    accent = theme["accent"]
    cyan = theme["cyan"]
    yellow = theme["yellow"]
    magenta = theme["magenta"]
    fg = theme["fg"]
    sel = theme["selection"]

    # 1. Sprite 0 (172x320 starry background): map pastel backdrop to theme gradient
    #    and recolor stars/hearts to accent / yellow / cyan / magenta.
    off0, sz0, _, _, w0, h0 = entries[0]
    pix_start = off0 + 4
    for idx in range(w0 * h0):
        k = pix_start + idx * 3
        v = (out[k] << 8) | out[k + 1]
        r = ((v >> 11) & 0x1F) * 255 // 31
        g = ((v >> 5) & 0x3F) * 255 // 63
        b = (v & 0x1F) * 255 // 31
        mx = max(r, g, b)
        mn = min(r, g, b)
        sat = (mx - mn) / (mx + 1.0)
        if sat > 0.30 and mx > 175:
            # Saturated decorative stars / hearts / diamonds
            if r > 220 and g > 190 and b < 160:
                nr, ng, nb = yellow
            elif r > 210 and b > 140 and g < 185:
                nr, ng, nb = magenta
            elif b > r and g > 160:
                nr, ng, nb = cyan
            else:
                nr, ng, nb = accent
        else:
            # Smooth backdrop gradient derived from original luminance
            lum = (r * 0.299 + g * 0.587 + b * 0.114) / 255.0
            if lum < 0.5:
                nr, ng, nb = _lerp_rgb(dark_bg, bg, lum * 2.0)
            else:
                nr, ng, nb = _lerp_rgb(bg, _lerp_rgb(light_bg, accent, 0.14), (lum - 0.5) * 2.0)
        hi, lo = _rgb_to_be565(nr, ng, nb)
        out[k] = hi
        out[k + 1] = lo

    # 2a. Table / desk (sprite 89): darker gray on dark themes, light surface on
    #     light themes, with the top edge rim accented to the active theme.
    is_dark = theme["mode"] != "light"
    if 89 < count:
        off, sz, _, _, sw, sh = entries[89]
        pstart = off + 4
        table_fill = _lerp_rgb((96, 102, 112), bg, 0.12) if is_dark else _lerp_rgb((238, 240, 244), bg, 0.20)
        table_edge = _lerp_rgb(accent, fg, 0.15) if is_dark else _lerp_rgb(accent, dark_bg, 0.25)
        for idx in range(sw * sh):
            k = pstart + idx * 3
            if out[k + 2] < 16:
                continue
            v = (out[k] << 8) | out[k + 1]
            r = ((v >> 11) & 0x1F) * 255 // 31
            g = ((v >> 5) & 0x3F) * 255 // 63
            b = (v & 0x1F) * 255 // 31
            mx, mn = max(r, g, b), min(r, g, b)
            sat = (mx - mn) / (mx + 1.0)
            if sat > 0.16:
                # Top pink trim line -> theme accent rim
                nr, ng, nb = table_edge
            else:
                # Table top surface -> darker gray on dark themes, light on light themes
                nr, ng, nb = table_fill
            hi, lo = _rgb_to_be565(nr, ng, nb)
            out[k] = hi
            out[k + 1] = lo

    # 2b. Mini-keyboard (sprite 90): tint pastel blue/lavender case to theme accent/selection
    if 90 < count:
        off, sz, _, _, sw, sh = entries[90]
        pstart = off + 4
        for idx in range(sw * sh):
            k = pstart + idx * 3
            if out[k + 2] < 16:  # transparent
                continue
            v = (out[k] << 8) | out[k + 1]
            r = ((v >> 11) & 0x1F) * 255 // 31
            g = ((v >> 5) & 0x3F) * 255 // 63
            b = (v & 0x1F) * 255 // 31
            lum = (r * 0.299 + g * 0.587 + b * 0.114) / 255.0
            mx = max(r, g, b)
            mn = min(r, g, b)
            sat = (mx - mn) / (mx + 1.0)
            if sat > 0.14:
                if lum > 0.72:
                    nr, ng, nb = _lerp_rgb(accent, fg, 0.35)
                elif lum > 0.45:
                    nr, ng, nb = _lerp_rgb(sel, accent, 0.55)
                else:
                    nr, ng, nb = _lerp_rgb(dark_bg, sel, 0.75)
            else:
                nr, ng, nb = _lerp_rgb(light_bg, fg, 0.15 + lum * 0.75)
            hi, lo = _rgb_to_be565(nr, ng, nb)
            out[k] = hi
            out[k + 1] = lo

    # 3. Clock circle dial (sprite 87): dark high-contrast dial interior + glowing
    #    accent/cyan outer ring so the clock digits pop cleanly.
    if 87 < count:
        off, sz, _, _, sw, sh = entries[87]
        pstart = off + 4
        for idx in range(sw * sh):
            k = pstart + idx * 3
            if out[k + 2] < 16:
                continue
            v = (out[k] << 8) | out[k + 1]
            r = ((v >> 11) & 0x1F) * 255 // 31
            g = ((v >> 5) & 0x3F) * 255 // 63
            b = (v & 0x1F) * 255 // 31
            mx, mn = max(r, g, b), min(r, g, b)
            sat = (mx - mn) / (mx + 1.0)
            if sat > 0.14 or mx < 235:
                # Outer ring / rim -> glowing theme accent + cyan
                nr, ng, nb = _lerp_rgb(accent, cyan, 0.35 if b >= r else 0.0)
            else:
                # Inner dial face -> deep theme dark background for crisp clock text
                nr, ng, nb = _lerp_rgb(dark_bg, bg, 0.55) if is_dark else _lerp_rgb(bg, fg, 0.05)
            hi, lo = _rgb_to_be565(nr, ng, nb)
            out[k] = hi
            out[k + 1] = lo

    # 4. Cat body, head, ears, blush, eyes, paws (all remaining sprites):
    #    High-contrast theme-tinted bright fur so the cat pops clearly against
    #    dark backgrounds, with dark eyes/mouth and vivid accent ears/blush/outline.
    fur_hi = _lerp_rgb((255, 255, 255), accent, 0.07) if is_dark else _lerp_rgb((255, 255, 255), bg, 0.06)
    fur_lo = _lerp_rgb((228, 232, 240), accent, 0.16) if is_dark else _lerp_rgb(sel, (255, 255, 255), 0.55)
    outline_col = _lerp_rgb(accent, fg, 0.22) if is_dark else _lerp_rgb(accent, dark_bg, 0.35)
    eye_col = dark_bg if is_dark else dark_bg

    for sidx in range(1, count):
        if sidx in (87, 89, 90):
            continue
        off, sz, _, _, sw, sh = entries[sidx]
        pstart = off + 4
        for idx in range(sw * sh):
            k = pstart + idx * 3
            if out[k + 2] < 16:
                continue
            v = (out[k] << 8) | out[k + 1]
            r = ((v >> 11) & 0x1F) * 255 // 31
            g = ((v >> 5) & 0x3F) * 255 // 63
            b = (v & 0x1F) * 255 // 31
            lum = (r * 0.299 + g * 0.587 + b * 0.114) / 255.0
            mx = max(r, g, b)
            mn = min(r, g, b)
            sat = (mx - mn) / (mx + 1.0)

            if lum < 0.42:
                # Dark eyes / mouth / whiskers -> deep dark contrast on bright fur
                nr, ng, nb = eye_col
            elif sat > 0.14:
                # Pink blush / inner ears / rose outlines vs cool blue/lavender shades
                if r >= b:
                    t = min(1.0, (sat - 0.10) * 3.0)
                    nr, ng, nb = _lerp_rgb(fur_hi, outline_col, t)
                else:
                    t = min(1.0, (sat - 0.10) * 2.6)
                    nr, ng, nb = _lerp_rgb(fur_hi, cyan, t)
            else:
                # Neutral white/cream fur -> crisp theme-tinted bright fur
                t = max(0.0, min(1.0, (lum - 0.42) / 0.58))
                nr, ng, nb = _lerp_rgb(fur_lo, fur_hi, t)
            hi, lo = _rgb_to_be565(nr, ng, nb)
            out[k] = hi
            out[k + 1] = lo

    return bytes(out)


def find_hidraw(vid: int, pid: int | None, rd_prefix: bytes) -> str | None:
    for sys_dir in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        try:
            ue = open(os.path.join(sys_dir, "device", "uevent"), "r", encoding="utf-8", errors="ignore").read()
            m = re.search(r"HID_ID=[0-9A-Fa-f]+:0*([0-9A-Fa-f]+):0*([0-9A-Fa-f]+)", ue)
            if not m:
                continue
            d_vid, d_pid = int(m.group(1), 16), int(m.group(2), 16)
            if d_vid != vid or (pid is not None and d_pid != pid):
                continue
            rd = open(os.path.join(sys_dir, "device", "report_descriptor"), "rb").read()
            if rd[: len(rd_prefix)] == rd_prefix:
                return "/dev/" + os.path.basename(sys_dir)
        except OSError:
            continue
    return None


def _kb_xfer(fd: int, cmd: int, payload: list[int] = ()) -> list[int]:
    pkt = bytearray(65)
    pkt[0] = 0x00
    pkt[1] = 0xAA
    pkt[2] = cmd & 0xFF
    for i, b in enumerate(payload):
        pkt[3 + i] = b & 0xFF
    os.write(fd, pkt)
    r, _, _ = select.select([fd], [], [], 1.0)
    return list(os.read(fd, 64)) if r else []


def kb_set_lcd_usb(enable: bool, safe_page0: bool = False) -> None:
    kb_path = find_hidraw(KB_VENDOR_ID, None, bytes([0x06, 0x60, 0xFF, 0x09, 0x61]))
    if not kb_path:
        raise RuntimeError("Qwertykeys keyboard (36b0) not connected over USB-C")
    fd = os.open(kb_path, os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        _kb_xfer(fd, 16, [0, 0, 0])
        if safe_page0:
            # Switch saved lcdScreenPage off page 2 before erasing slot 0 so an
            # interrupted flash can never stall boot trying to load blank flash.
            fn0 = _kb_xfer(fd, 20, [0, 0, 56])
            fn1 = _kb_xfer(fd, 20, [56, 0, 20])
            if len(fn0) >= 64 and len(fn1) >= 28 and fn0[7] == 85 and fn1[7] == 85:
                raw = fn0[8:64] + fn1[8:28]
                if raw[59] == 2:
                    raw[59] = 0
                    buf = raw + [0] * (128 - len(raw))
                    for off in range(0, 128, 56):
                        ln = min(56, 128 - off)
                        _kb_xfer(fd, 21, [off & 0xFF, off >> 8, ln, 0, 0, 0, *buf[off : off + ln]])
        if enable:
            _kb_xfer(fd, 224, [0, 0, 0])
        else:
            _kb_xfer(fd, 225, [0, 0, 1, 0, 0, 0, 1])
        _kb_xfer(fd, 17, [0, 0, 0])
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(fd)


class QKLcdDevice:
    def __init__(self, path: str) -> None:
        self.path = path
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

    def __enter__(self) -> "QKLcdDevice":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def send_pkt(self, pkt65: bytes | bytearray, timeout: float = 10.0) -> list[int]:
        os.write(self.fd, bytes(pkt65))
        deadline = time.monotonic() + timeout
        while True:
            rem = deadline - time.monotonic()
            if rem <= 0:
                raise TimeoutError(f"LCD HID timeout for cmd 0x{pkt65[2]:02x}")
            r, _, _ = select.select([self.fd], [], [], rem)
            if not r:
                raise TimeoutError(f"LCD HID timeout for cmd 0x{pkt65[2]:02x}")
            resp = list(os.read(self.fd, 64))
            if resp:
                return resp

    def start_comm(self) -> None:
        p = bytearray(65)
        p[1], p[2] = 0xAA, 16
        self.send_pkt(p, timeout=2.0)

    def stop_comm(self) -> None:
        p = bytearray(65)
        p[1], p[2] = 0xAA, 17
        try:
            self.send_pkt(p, timeout=1.0)
        except TimeoutError:
            pass

    def sync_time(self) -> None:
        self.start_comm()
        now = datetime.datetime.now()
        y, mo = now.year, now.month
        wd = (now.weekday() + 1) % 7  # JS getDay(): 0=Sun..6=Sat
        d, h, mi, sec = now.day, now.hour, now.minute, now.second
        p = bytearray(65)
        p[1], p[2], p[6] = 0xAA, 23, 56
        p[9] = (y // 1000) % 10
        p[10] = (y // 100) % 10
        p[11] = (y // 10) % 10
        p[12] = y % 10
        p[13] = (mo // 10) % 10
        p[14] = mo % 10
        p[15] = wd
        p[16] = (d // 10) % 10
        p[17] = d % 10
        p[18] = (h // 10) % 10
        p[19] = h % 10
        p[20] = (mi // 10) % 10
        p[21] = mi % 10
        p[22] = (sec // 10) % 10
        p[23] = sec % 10
        self.send_pkt(p, timeout=2.0)
        self.stop_comm()

    def read_work_area(self) -> list[int]:
        self.start_comm()
        p = bytearray(65)
        p[1], p[2], p[6] = 0xAA, 20, 56
        resp = self.send_pkt(p, timeout=2.0)
        # Logical work area starts at byte 8 in the 64-byte response
        return resp[8:64]

    def write_work_area(self, work56: list[int]) -> None:
        p = bytearray(65)
        p[1], p[2], p[6] = 0xAA, 21, 56
        for i, b in enumerate(work56[:56]):
            p[9 + i] = b & 0xFF
        self.send_pkt(p, timeout=2.0)
        # Commit 0x15 work area to SPI flash 0xFFF000 via 0xAA 0x16
        p_commit = bytearray(65)
        p_commit[1], p_commit[2], p_commit[6] = 0xAA, 22, 56
        self.send_pkt(p_commit, timeout=3.0)
        self.stop_comm()

    def set_theme_colors(self, time_rgb: tuple[int, int, int], bat_rgb: tuple[int, int, int], icon_rgb: tuple[int, int, int]) -> None:
        work = self.read_work_area()
        os.makedirs(BACKUP_DIR, exist_ok=True)
        if not os.path.exists(STOCK_LCD_CFG_PATH):
            with open(STOCK_LCD_CFG_PATH, "w", encoding="utf-8") as f:
                json.dump({"work56": work}, f)
        work = list(work)
        while len(work) < 56:
            work.append(0)
        work[23], work[24], work[25] = time_rgb
        work[26], work[27], work[28] = bat_rgb
        work[29], work[30], work[31] = icon_rgb
        self.write_work_area(work)

    def flash_typing_subject(self, igm_data: bytes, slots: tuple[int, ...] = (0, 1)) -> dict[str, Any]:
        # Match qkcfg.com's tm() + tu() + ts() sequence:
        # 0x1B enter -> for each slot: 0x1D erase + wait >=650ms/block + 0x1E write -> 0x1A commit + 0x11 stop
        p_enter = bytearray(65)
        p_enter[1], p_enter[2], p_enter[6] = 0xAA, 27, 56
        self.send_pkt(p_enter, timeout=3.0)

        blocks = max(1, math.ceil(len(igm_data) / 65536))
        acks: dict[str, Any] = {}
        for slot in slots:
            p_erase = bytearray(65)
            p_erase[1], p_erase[2], p_erase[6], p_erase[7], p_erase[9] = 0xAA, 29, 56, slot & 0xFF, blocks & 0xFF
            r_erase = self.send_pkt(p_erase, timeout=20.0)
            if len(r_erase) > 7 and r_erase[7] == 0x0F:
                raise RuntimeError(f"LCD 0x1D erase rejected (slot {slot}): {r_erase[:10]}")
            # SPI NOR 64KB block erase takes ~650ms/block (matching qkcfg.com's aD formula)
            time.sleep(max(3.0, 0.72 * blocks))

            addr = 0
            total = len(igm_data)
            first_resp = None
            last_resp = None
            for off in range(0, total, 56):
                chunk = igm_data[off : off + 56]
                ln = len(chunk)
                p_wr = bytearray(65)
                p_wr[1] = 0xAA
                p_wr[2] = 30
                p_wr[3] = addr & 0xFF
                p_wr[4] = (addr >> 8) & 0xFF
                p_wr[5] = (addr >> 16) & 0xFF
                p_wr[6] = ln
                p_wr[7] = slot & 0xFF
                p_wr[9 : 9 + ln] = chunk
                resp = self.send_pkt(p_wr, timeout=20.0 if off == 0 else 5.0)
                if len(resp) > 7 and resp[7] == 0x0F:
                    raise RuntimeError(f"LCD 0x1E write rejected at slot {slot} addr 0x{addr:x}: {resp[:10]}")
                if first_resp is None:
                    first_resp = resp[:10]
                last_resp = resp[:10]
                addr += ln
            acks[f"slot{slot}"] = {"erase": r_erase[:10], "first_wr": first_resp, "last_wr": last_resp}

        p_commit = bytearray(65)
        p_commit[1], p_commit[2] = 0xAA, 26
        r_commit = self.send_pkt(p_commit, timeout=10.0)
        self.stop_comm()
        acks["commit"] = r_commit[:10]
        return acks


def open_lcd_device(wait_sec: float = 6.0) -> QKLcdDevice:
    rd_sig = bytes([0x06, 0xFF, 0x00, 0x09, 0x01])
    path = find_hidraw(LCD_VENDOR_ID, LCD_PRODUCT_ID, rd_sig)
    if not path:
        kb_set_lcd_usb(True)
        deadline = time.monotonic() + wait_sec
        while time.monotonic() < deadline:
            path = find_hidraw(LCD_VENDOR_ID, LCD_PRODUCT_ID, rd_sig)
            if path:
                time.sleep(0.35)  # let udev uaccess finish applying ACL
                break
            time.sleep(0.2)
    if not path:
        raise RuntimeError("QK100 Mk2 LCD (1919:1919) did not enumerate on USB")
    return QKLcdDevice(path)


def main() -> int:
    argv = sys.argv[1:]
    json_mode = "--json" in argv
    argv = [a for a in argv if a != "--json"]
    action = argv[0] if argv else "sync-cat"

    try:
        theme = load_omarchy_theme()
        if action == "sync-clock":
            with open_lcd_device() as lcd:
                lcd.sync_time()
                lcd.set_theme_colors(theme["accent"], theme["green"], theme["cyan"])
            try:
                kb_set_lcd_usb(False)
            except Exception:
                pass
            res = {"ok": True, "action": "sync-clock", "theme": theme["path"]}
            print(json.dumps(res) if json_mode else "Synced LCD clock & theme colors")
            return 0

        if not os.path.isfile(STOCK_CAT_PATH):
            raise FileNotFoundError(f"Stock backup not found at {STOCK_CAT_PATH}")
        stock = open(STOCK_CAT_PATH, "rb").read()

        if action == "restore-stock":
            with open_lcd_device() as lcd:
                lcd.flash_typing_subject(stock, slots=(0, 1))
                if os.path.isfile(STOCK_LCD_CFG_PATH):
                    saved = json.load(open(STOCK_LCD_CFG_PATH, "r", encoding="utf-8"))
                    lcd.start_comm()
                    lcd.write_work_area(saved["work56"])
                lcd.sync_time()
            try:
                kb_set_lcd_usb(False)
            except Exception:
                pass
            res = {"ok": True, "action": "restore-stock"}
            print(json.dumps(res) if json_mode else "Restored stock tapping cat & LCD colors")
            return 0

        if action == "sync-cat":
            themed_igm = recolor_cat_igm(stock, theme)
            with open_lcd_device() as lcd:
                lcd.sync_time()
                lcd.set_theme_colors(theme["accent"], theme["green"], theme["cyan"])
                lcd.flash_typing_subject(themed_igm, slots=(0, 1))
            try:
                kb_set_lcd_usb(False)
            except Exception:
                pass
            res = {"ok": True, "action": "sync-cat", "bytes": len(themed_igm), "theme": theme["path"]}
            print(json.dumps(res) if json_mode else f"Synced tapping cat ({len(themed_igm)} bytes) + clock to Omarchy theme")
            return 0

        raise ValueError(f"Unknown action: {action} (expected sync-cat | sync-clock | restore-stock)")
    except Exception as exc:
        if json_mode:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 0
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
