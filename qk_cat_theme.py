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


def _set_sprite_px(buf: bytearray, off: int, w: int, h: int, x: int, y: int, rgb: tuple[int, int, int], alpha: int = 255) -> None:
    if 0 <= x < w and 0 <= y < h:
        k = off + 4 + (y * w + x) * 3
        hi, lo = _rgb_to_be565(rgb[0], rgb[1], rgb[2])
        buf[k] = hi
        buf[k + 1] = lo
        buf[k + 2] = alpha


def _draw_shades_on_face(buf: bytearray, off: int, w: int, h: int, accent: tuple[int, int, int], cyan: tuple[int, int, int], dark_bg: tuple[int, int, int]) -> None:
    """Draw bold, sharp wrap-around Wayfarer/cyberpunk shades over the 60x40 face sprite."""
    frame_dark = _lerp_rgb((8, 10, 14), dark_bg, 0.35)
    frame_edge = _lerp_rgb((36, 44, 56), accent, 0.45)
    brow_glow = _lerp_rgb(accent, cyan, 0.25)
    lens_top = _lerp_rgb((14, 18, 28), dark_bg, 0.35)
    lens_bot = _lerp_rgb((24, 32, 48), accent, 0.16)
    glint_bright = _lerp_rgb((220, 238, 255), cyan, 0.45)
    glint_soft = _lerp_rgb(cyan, accent, 0.35)

    # Full-width bold browline bar across the top of both lenses (angled +0.16*x)
    for px in range(0, w):
        yt = 4 + int(round(px * 0.16))
        for dy in range(4):
            col = brow_glow if dy == 0 else frame_dark
            _set_sprite_px(buf, off, w, h, px, yt + dy, col, 255)

    # Bold tapered Wayfarer / wrap-around lenses (wider, sharper outer corners,
    # slight inward taper at bottom for a strong masculine silhouette)
    lenses = [
        # (x_left, x_right, depth)
        (1, 27, 17),
        (32, 58, 17),
    ]
    for lx0, lx1, depth in lenses:
        lw = lx1 - lx0
        for px in range(lx0, lx1 + 1):
            yt = 7 + int(round(px * 0.16))
            # Taper bottom edges slightly inward for sharp Wayfarer/aviator angle
            rel = (px - lx0) / max(1, lw)
            taper = 0
            if rel < 0.18:
                taper = int(round((0.18 - rel) * 22))
            elif rel > 0.82:
                taper = int(round((rel - 0.82) * 22))
            yb = yt + depth - taper
            for py in range(yt, yb + 1):
                is_frame = (px <= lx0 + 1) or (px >= lx1 - 1) or (py >= yb - 1)
                if is_frame:
                    col = frame_edge if py == yb else frame_dark
                else:
                    # Smoked vertical gradient inside lens
                    frac = (py - yt) / max(1, yb - yt)
                    col = _lerp_rgb(lens_top, lens_bot, frac)
                _set_sprite_px(buf, off, w, h, px, py, col, 255)

        # Sharp dual diagonal metallic specular reflection slashes across each lens
        for step in range(12):
            for offset_x, thickness, gcol in ((5, 2, glint_bright), (10, 1, glint_soft)):
                gx = lx0 + offset_x + int(step * 0.55)
                gy = 9 + int(round(gx * 0.16)) + step
                if gx < lx1 - 2 and gy < 7 + int(round(gx * 0.16)) + depth - 3:
                    for t in range(thickness):
                        _set_sprite_px(buf, off, w, h, gx + t, gy, gcol, 255)

    # Thick matte nose bridge
    for px in range(27, 33):
        yt = 7 + int(round(px * 0.16))
        for dy in range(4):
            _set_sprite_px(buf, off, w, h, px, yt + dy, frame_dark, 255)


def recolor_cat_igm(stock_bytes: bytes, theme: dict[str, Any]) -> bytes:
    """Recolor stock IGM cat.bin into a sleek, masculine Omarchy-themed cyber-cat."""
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
    fg = theme["fg"]
    sel = theme["selection"]
    is_dark = theme["mode"] != "light"

    # 1. Sprite 0 (172x320 background): clean Omarchy cyber-grid backdrop (no hearts/stars)
    off0, sz0, _, _, w0, h0 = entries[0]
    grid_col = _lerp_rgb(bg, accent, 0.15) if is_dark else _lerp_rgb(bg, accent, 0.12)
    for py in range(h0):
        row_bg = _lerp_rgb(dark_bg, light_bg, (py / max(1, h0 - 1)) * 0.65) if is_dark else _lerp_rgb(bg, light_bg, (py / max(1, h0 - 1)) * 0.5)
        is_grid_y = (py % 16 == 8)
        for px in range(w0):
            if 6 <= py <= 8 and 16 <= px <= 156:
                nr, ng, nb = accent
            elif is_grid_y or (px % 16 == 8):
                nr, ng, nb = grid_col
            else:
                nr, ng, nb = row_bg
            k = off0 + 4 + (py * w0 + px) * 3
            hi, lo = _rgb_to_be565(nr, ng, nb)
            out[k] = hi
            out[k + 1] = lo

    # 2a. Table / desk (sprite 89): matte dark charcoal-slate on dark themes,
    #     clean light surface on light themes, with crisp theme-accent top rim.
    if 89 < count:
        off, sz, _, _, sw, sh = entries[89]
        pstart = off + 4
        table_fill = _lerp_rgb((66, 72, 82), dark_bg, 0.18) if is_dark else _lerp_rgb((238, 240, 244), bg, 0.20)
        table_edge = _lerp_rgb(accent, cyan, 0.20) if is_dark else _lerp_rgb(accent, dark_bg, 0.25)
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
            nr, ng, nb = table_edge if sat > 0.16 else table_fill
            hi, lo = _rgb_to_be565(nr, ng, nb)
            out[k] = hi
            out[k + 1] = lo

    # 2b. Mini-keyboard (sprite 90): sleek matte dark chassis + theme-accent case & bright keycaps
    if 90 < count:
        off, sz, _, _, sw, sh = entries[90]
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
            mx, mn = max(r, g, b), min(r, g, b)
            sat = (mx - mn) / (mx + 1.0)
            if sat > 0.14:
                nr, ng, nb = _lerp_rgb((28, 34, 46), accent, 0.58 if lum > 0.60 else 0.28)
            else:
                nr, ng, nb = _lerp_rgb((44, 52, 66), fg, 0.45 + lum * 0.48)
            hi, lo = _rgb_to_be565(nr, ng, nb)
            out[k] = hi
            out[k + 1] = lo

    # 3. Clock circle dial (sprite 87): deep OLED dark dial + glowing accent/cyan double ring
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
                nr, ng, nb = _lerp_rgb(accent, cyan, 0.35 if b >= r else 0.0)
            else:
                nr, ng, nb = _lerp_rgb(dark_bg, bg, 0.55) if is_dark else _lerp_rgb(bg, fg, 0.05)
            hi, lo = _rgb_to_be565(nr, ng, nb)
            out[k] = hi
            out[k + 1] = lo

    # 4. Cat body, paws, face & shades (all remaining sprites):
    #    Cool steel-silver fur (high contrast on dark cyber-grid), blush cheeks
    #    erased, crisp dark-steel + accent outlines, and sleek cyber-shades on face sprites.
    fur_hi = _lerp_rgb((222, 228, 238), fg, 0.35) if is_dark else _lerp_rgb((236, 240, 246), bg, 0.08)
    fur_lo = _lerp_rgb((156, 166, 182), sel, 0.25) if is_dark else _lerp_rgb((180, 188, 200), sel, 0.25)
    outline_col = _lerp_rgb((36, 44, 58), accent, 0.55)
    mouth_col = _lerp_rgb((22, 26, 36), dark_bg, 0.40)

    for sidx in range(1, count):
        if sidx in (87, 89, 90):
            continue
        off, sz, _, _, sw, sh = entries[sidx]
        pstart = off + 4
        for py in range(sh):
            for px in range(sw):
                k = pstart + (py * sw + px) * 3
                if out[k + 2] < 16:
                    continue
                v = (out[k] << 8) | out[k + 1]
                r = ((v >> 11) & 0x1F) * 255 // 31
                g = ((v >> 5) & 0x3F) * 255 // 63
                b = (v & 0x1F) * 255 // 31
                lum = (r * 0.299 + g * 0.587 + b * 0.114) / 255.0
                mx, mn = max(r, g, b), min(r, g, b)
                sat = (mx - mn) / (mx + 1.0)

                # Erase the cutesy pink blush ovals on the cat's head (sprite 84)
                if sidx == 84 and (40 <= py <= 76) and ((20 <= px <= 58) or (80 <= px <= 124)) and sat > 0.12 and r > b:
                    nr, ng, nb = fur_hi
                elif 13 <= sidx <= 21:
                    # Face/mouth sprite -> crisp dark charcoal
                    nr, ng, nb = mouth_col
                elif sat > 0.16:
                    t = min(1.0, (sat - 0.12) * 3.0)
                    nr, ng, nb = _lerp_rgb(fur_lo, outline_col, t)
                else:
                    t = max(0.0, min(1.0, (lum - 0.45) / 0.55))
                    nr, ng, nb = _lerp_rgb(fur_lo, fur_hi, t)
                hi, lo = _rgb_to_be565(nr, ng, nb)
                out[k] = hi
                out[k + 1] = lo

        # Overlay sleek angled cyber-shades onto all animated face sprites (13..21)
        if 13 <= sidx <= 21:
            _draw_shades_on_face(out, off, sw, sh, accent, cyan, dark_bg)

    return bytes(out)


def find_hidraw(vid: int, pid: int | None, rd_prefix: bytes) -> str | None:
    for sys_dir in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        usb_if_dir = os.path.realpath(os.path.join(sys_dir, "device", ".."))
        try:
            ue = open(os.path.join(sys_dir, "device", "uevent"), "r", encoding="utf-8", errors="ignore").read()
            m = re.search(r"HID_ID=[0-9A-Fa-f]+:0*([0-9A-Fa-f]+):0*([0-9A-Fa-f]+)", ue)
            if not m:
                continue
            d_vid, d_pid = int(m.group(1), 16), int(m.group(2), 16)
            if d_vid != vid or (pid is not None and d_pid != pid):
                continue
            iface_cls = open(os.path.join(usb_if_dir, "bInterfaceClass"), "r", encoding="utf-8").read().strip()
            iface_sub = open(os.path.join(usb_if_dir, "bInterfaceSubClass"), "r", encoding="utf-8").read().strip()
            iface_pro = open(os.path.join(usb_if_dir, "bInterfaceProtocol"), "r", encoding="utf-8").read().strip()
            if (iface_cls, iface_sub, iface_pro) != ("03", "00", "00"):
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
                    # Commit SET_FUNCINFO before issuing LIGHT_ON (224)
                    _kb_xfer(fd, 17, [0, 0, 0])
                    time.sleep(0.15)
                    _kb_xfer(fd, 16, [0, 0, 0])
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

    def drain_in(self) -> int:
        drained = 0
        while True:
            r, _, _ = select.select([self.fd], [], [], 0.0)
            if not r:
                break
            try:
                if not os.read(self.fd, 64):
                    break
                drained += 1
            except OSError:
                break
        return drained

    def send_pkt(self, pkt65: bytes | bytearray, timeout: float = 10.0, expect_cmd: int | None = None) -> list[int]:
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
            if not resp:
                continue
            if expect_cmd is not None and len(resp) >= 2 and resp[1] != expect_cmd:
                continue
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

    def flash_slot(self, payload: bytes, slot: int = 2) -> dict[str, Any]:
        # Disassembly of screen_app.bin confirms the 3 MB SPI flash slots:
        #   slot 0 = 0x520000 (Custom GIF/Image 1)
        #   slot 1 = 0x820000 (Custom GIF/Image 2)
        #   slot 2 = 0xB20000 (Typing Cat IGM pack)
        #   - 0xAA 0x18 (slot) erases the 3 MB slot synchronously before replying
        #   - 0xAA 0x19 (slot) writes 56-byte chunks via OUT-only burst streaming
        self.drain_in()
        p_enter = bytearray(65)
        p_enter[1], p_enter[2], p_enter[6] = 0xAA, 27, 56
        self.send_pkt(p_enter, timeout=3.0, expect_cmd=27)

        t_erase0 = time.monotonic()
        blocks = max(1, math.ceil(len(payload) / 65536))
        p_erase = bytearray(65)
        p_erase[1], p_erase[2], p_erase[6], p_erase[7], p_erase[9] = 0xAA, 24, 56, slot & 0xFF, blocks & 0xFF
        r_erase = self.send_pkt(p_erase, timeout=30.0, expect_cmd=24)
        erase_sec = time.monotonic() - t_erase0
        if len(r_erase) > 7 and r_erase[7] == 0x0F:
            raise RuntimeError(f"LCD 0x18 slot-{slot} erase rejected: {r_erase[:10]}")
        if erase_sec < 1.0:
            time.sleep(max(4.0, min(18.0, blocks * 0.65)))

        t_wr0 = time.monotonic()
        addr = 0
        total = len(payload)
        last_off = ((total - 1) // 56) * 56 if total > 0 else 0
        first_resp = None
        last_resp = None
        p_wr = bytearray(65)
        p_wr[1] = 0xAA
        p_wr[2] = 25
        p_wr[7] = slot & 0xFF
        pkt_idx = 0

        for off in range(0, total, 56):
            chunk = payload[off : off + 56]
            ln = len(chunk)
            p_wr[3] = addr & 0xFF
            p_wr[4] = (addr >> 8) & 0xFF
            p_wr[5] = (addr >> 16) & 0xFF
            p_wr[6] = ln
            p_wr[9 : 9 + ln] = chunk
            if ln < 56:
                p_wr[9 + ln : 65] = bytes(56 - ln)

            if off == 0:
                resp = self.send_pkt(p_wr, timeout=20.0, expect_cmd=25)
                if len(resp) > 7 and resp[7] == 0x0F:
                    raise RuntimeError(f"LCD 0x19 slot-{slot} write rejected at addr 0x{addr:x}: {resp[:10]}")
                first_resp = resp[:10]
            elif off == last_off:
                self.drain_in()
                resp = self.send_pkt(p_wr, timeout=10.0, expect_cmd=25)
                if len(resp) > 7 and resp[7] == 0x0F:
                    raise RuntimeError(f"LCD 0x19 slot-{slot} write rejected at addr 0x{addr:x}: {resp[:10]}")
                last_resp = resp[:10]
            else:
                os.write(self.fd, p_wr)
                pkt_idx += 1
                if (pkt_idx & 63) == 0:
                    self.drain_in()
            addr += ln

        write_sec = time.monotonic() - t_wr0
        time.sleep(0.05)
        self.drain_in()

        p_commit = bytearray(65)
        p_commit[1], p_commit[2] = 0xAA, 26
        r_commit = self.send_pkt(p_commit, timeout=10.0, expect_cmd=26)
        self.stop_comm()
        return {
            "erase": r_erase[:10],
            "first_wr": first_resp,
            "last_wr": last_resp,
            "commit": r_commit[:10],
            "erase_sec": round(erase_sec, 2),
            "write_sec": round(write_sec, 2),
        }

    def flash_typing_subject(self, igm_data: bytes) -> dict[str, Any]:
        return self.flash_slot(igm_data, slot=2)

    def register_custom_slot(self, slot: int, payload_size: int, is_gif: bool, fps: int = 2) -> None:
        work = list(self.read_work_area())
        while len(work) < 56:
            work.append(0)
        work[0] = 0
        work[1] = 2
        u = 3 + 5 * (1 if slot else 0)
        work[u] = 0
        work[u + 1] = 1 if is_gif else 0
        work[u + 2] = payload_size & 0xFF
        work[u + 3] = (payload_size >> 8) & 0xFF
        work[u + 4] = (payload_size >> 16) & 0xFF
        sz0 = work[5] | (work[6] << 8) | (work[7] << 16)
        sz1 = work[10] | (work[11] << 8) | (work[12] << 16)
        blk0 = math.ceil(sz0 / 65536) if sz0 > 0 else 0
        blk1 = math.ceil(sz1 / 65536) if sz1 > 0 else 0
        work[2] = min(255, max(1, blk0 + blk1))
        fps_clamped = max(0, min(4, int(fps)))
        work[32] = fps_clamped
        work[33] = fps_clamped
        self.write_work_area(work)


MAX_MEDIA_FILE_BYTES = 25 * 1024 * 1024  # 25 MB input cap
MAX_SOURCE_PIXELS = 16_777_216  # 4096 x 4096 per frame cap
MAX_SCAN_FRAMES = 500


def encode_media_for_lcd(media_path: str, width: int = 172, height: int = 320, max_bytes: int = 2_900_000) -> tuple[bytes, int]:
    """Encode a local PNG/JPG/WEBP/GIF into QK100 Mk2 LVGL RGB565 frames (172x320).

    Streams frames one at a time and caps input file size, dimensions, and frame
    count up front so large animations never retain all full-size frames in RAM.
    """
    from PIL import Image, ImageOps, ImageSequence

    if not os.path.isfile(media_path):
        raise FileNotFoundError(f"Media file not found: {media_path}")
    file_size = os.path.getsize(media_path)
    if file_size > MAX_MEDIA_FILE_BYTES:
        raise ValueError(f"Media file too large ({file_size // (1024 * 1024)} MB; max {MAX_MEDIA_FILE_BYTES // (1024 * 1024)} MB)")

    Image.MAX_IMAGE_PIXELS = MAX_SOURCE_PIXELS
    frame_bytes = 4 + width * height * 2
    max_frames = max(1, max_bytes // frame_bytes)
    hdr = struct.pack("<I", (height << 21) | (width << 10) | 4)

    with Image.open(media_path) as im:
        src_w, src_h = im.size
        if src_w * src_h > MAX_SOURCE_PIXELS:
            raise ValueError(f"Image dimensions too large ({src_w}x{src_h})")

        total_frames = max(1, min(int(getattr(im, "n_frames", 1)), MAX_SCAN_FRAMES))
        if total_frames > max_frames:
            step = total_frames / max_frames
            target_indices = {int(i * step) for i in range(max_frames)}
        else:
            target_indices = set(range(total_frames))
        last_target = max(target_indices)

        chunks: list[bytes] = []
        for idx, frame in enumerate(ImageSequence.Iterator(im)):
            if idx > last_target or idx >= MAX_SCAN_FRAMES:
                break
            if idx not in target_indices:
                continue
            rgb_img = frame.convert("RGB")
            fitted = ImageOps.fit(rgb_img, (width, height), method=Image.Resampling.LANCZOS)
            rgb_img.close()
            rgb = fitted.tobytes()
            fitted.close()
            out = bytearray(width * height * 2)
            j = 0
            for i in range(0, len(rgb), 3):
                v = ((rgb[i] & 0xF8) << 8) | ((rgb[i + 1] & 0xFC) << 3) | (rgb[i + 2] >> 3)
                out[j] = (v >> 8) & 0xFF
                out[j + 1] = v & 0xFF
                j += 2
            chunks.append(hdr + bytes(out))

    if not chunks:
        raise ValueError("Image contains no readable frames")
    return b"".join(chunks), len(chunks)


def open_lcd_device(wait_sec: float = 8.0, safe_page0: bool = False) -> QKLcdDevice:
    rd_sig = bytes([0x06, 0xFF, 0x00, 0x09, 0x01])
    path = find_hidraw(LCD_VENDOR_ID, LCD_PRODUCT_ID, rd_sig)
    if not path:
        # Cycle LCD USB off->on so stale LIGHT_ON state always re-enumerates cleanly
        try:
            kb_set_lcd_usb(False)
            time.sleep(0.8)
        except Exception:
            pass
        kb_set_lcd_usb(True, safe_page0=safe_page0)
        deadline = time.monotonic() + wait_sec
        while time.monotonic() < deadline:
            path = find_hidraw(LCD_VENDOR_ID, LCD_PRODUCT_ID, rd_sig)
            if path:
                time.sleep(0.35)  # let udev uaccess finish applying ACL
                break
            time.sleep(0.2)
    elif safe_page0:
        kb_set_lcd_usb(True, safe_page0=True)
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
            with open_lcd_device(safe_page0=True) as lcd:
                lcd.flash_typing_subject(stock)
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

        if action == "upload-media":
            slot = 0
            fps = 2
            media_path = ""
            i = 1
            while i < len(argv):
                if argv[i] == "--slot" and i + 1 < len(argv):
                    slot = 1 if int(argv[i + 1]) == 1 else 0
                    i += 2
                elif argv[i] == "--fps" and i + 1 < len(argv):
                    fps = max(0, min(4, int(argv[i + 1])))
                    i += 2
                else:
                    media_path = os.path.expanduser(argv[i])
                    i += 1
            if not media_path:
                raise ValueError("Usage: upload-media <path> [--slot 0|1] [--fps 0..4]")
            payload, nframes = encode_media_for_lcd(media_path)
            with open_lcd_device(safe_page0=True) as lcd:
                lcd.register_custom_slot(slot, len(payload), is_gif=(nframes > 1), fps=fps)
                flash_info = lcd.flash_slot(payload, slot=slot)
            try:
                kb_set_lcd_usb(False)
            except Exception:
                pass
            res = {
                "ok": True,
                "action": "upload-media",
                "slot": slot,
                "frames": nframes,
                "bytes": len(payload),
                "erase_sec": flash_info["erase_sec"],
                "write_sec": flash_info["write_sec"],
            }
            print(json.dumps(res) if json_mode else f"Uploaded {nframes} frame(s) ({len(payload)} bytes) to LCD slot {slot}")
            return 0

        if action == "sync-cat":
            themed_igm = recolor_cat_igm(stock, theme)
            with open_lcd_device(safe_page0=True) as lcd:
                lcd.sync_time()
                lcd.set_theme_colors(theme["accent"], theme["green"], theme["cyan"])
                flash_info = lcd.flash_typing_subject(themed_igm)
            try:
                kb_set_lcd_usb(False)
            except Exception:
                pass
            res = {
                "ok": True,
                "action": "sync-cat",
                "bytes": len(themed_igm),
                "erase_sec": flash_info["erase_sec"],
                "write_sec": flash_info["write_sec"],
                "theme": theme["path"],
            }
            print(json.dumps(res) if json_mode else f"Synced tapping cat ({len(themed_igm)} bytes, erase {flash_info['erase_sec']}s, write {flash_info['write_sec']}s) + clock to Omarchy theme")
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
