#!/usr/bin/env python3
"""Live 5x5 Dot-Matrix widget engine for Qwertykeys QK100 Mk2 (zero flash wear).

Streams 75-byte (5x5 RGB) frames directly to RAM via CMD 59 + CMD 60 (~2ms)
and cleanly restores built-in animations via CMD 61 when stopped.

Usage:
  qk_matrix_live.py status [--json]
  qk_matrix_live.py start <cpu_gpu|mic_alert|pomodoro|notify> [--minutes 25] [--json]
  qk_matrix_live.py frame <150-hex-chars> [--json]
  qk_matrix_live.py stop [--json]
"""

from __future__ import annotations

import glob
import json
import math
import os
import re
import signal
import subprocess
import sys
import time
from typing import Any

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import qk_hid

RUNTIME_DIR = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
PID_FILE = os.path.join(RUNTIME_DIR, "qk-matrix-live.pid")
STATE_FILE = os.path.join(RUNTIME_DIR, "qk-matrix-live.json")
THEME_TOML = os.path.expanduser("~/.local/state/omarchy/current/theme/colors.toml")


def _hex_to_rgb(s: str, default: tuple[int, int, int]) -> tuple[int, int, int]:
    m = re.search(r"#([0-9a-fA-F]{6})", s)
    if not m:
        return default
    h = m.group(1)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def load_theme_colors() -> dict[str, tuple[int, int, int]]:
    colors = {
        "accent": (122, 162, 247),
        "green": (158, 206, 106),
        "yellow": (224, 175, 104),
        "red": (247, 118, 142),
        "cyan": (125, 207, 255),
        "dim": (28, 36, 54),
    }
    try:
        txt = open(THEME_TOML, "r", encoding="utf-8", errors="ignore").read()
        for key, pat in (
            ("accent", r'accent\s*=\s*"([^"]+)"'),
            ("green", r'color2\s*=\s*"([^"]+)"'),
            ("yellow", r'color3\s*=\s*"([^"]+)"'),
            ("red", r'color1\s*=\s*"([^"]+)"'),
            ("cyan", r'color6\s*=\s*"([^"]+)"'),
        ):
            m = re.search(pat, txt)
            if m:
                colors[key] = _hex_to_rgb(m.group(1), colors[key])
    except OSError:
        pass
    return colors


def _scale(rgb: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    f = max(0.0, min(1.0, factor))
    return int(rgb[0] * f), int(rgb[1] * f), int(rgb[2] * f)


def _grid_to_bytes(grid: list[list[tuple[int, int, int]]]) -> bytes:
    out = bytearray(75)
    idx = 0
    for r in range(5):
        for c in range(5):
            cr, cg, cb = grid[r][c]
            out[idx] = max(0, min(255, int(cr)))
            out[idx + 1] = max(0, min(255, int(cg)))
            out[idx + 2] = max(0, min(255, int(cb)))
            idx += 3
    return bytes(out)


def _blank_grid() -> list[list[tuple[int, int, int]]]:
    return [[(0, 0, 0) for _ in range(5)] for _ in range(5)]


def _read_cpu_pct(prev: tuple[int, int] | None) -> tuple[float, tuple[int, int]]:
    try:
        line = open("/proc/stat", "r", encoding="utf-8").readline()
        parts = [int(x) for x in line.split()[1:9]]
        idle = parts[3] + parts[4]
        total = sum(parts)
        if prev is None:
            return 0.0, (idle, total)
        di = idle - prev[0]
        dt = max(1, total - prev[1])
        return max(0.0, min(100.0, (1.0 - di / dt) * 100.0)), (idle, total)
    except OSError:
        return 0.0, (0, 1)


def _read_ram_pct() -> float:
    try:
        mem: dict[str, int] = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith(("MemTotal:", "MemAvailable:")):
                    k, v = line.split(":", 1)
                    mem[k] = int(v.strip().split()[0])
        total = max(1, mem.get("MemTotal", 1))
        avail = mem.get("MemAvailable", total)
        return max(0.0, min(100.0, (1.0 - avail / total) * 100.0))
    except OSError:
        return 0.0


def _read_gpu_pct() -> float:
    # Try sysfs AMD/Intel first (zero subprocess overhead)
    for p in glob.glob("/sys/class/drm/card*/device/gpu_busy_percent"):
        try:
            return max(0.0, min(100.0, float(open(p).read().strip())))
        except (OSError, ValueError):
            pass
    # Fallback to nvidia-smi
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=1.0,
        ).strip()
        if out:
            return max(0.0, min(100.0, float(out.splitlines()[0].strip())))
    except Exception:
        pass
    return 0.0


def _mic_is_live() -> bool:
    try:
        out = subprocess.check_output(
            ["pactl", "list", "source-outputs", "short"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=1.0,
        ).strip()
        # Any non-monitor active capture stream means an app is reading a microphone
        return bool(out)
    except Exception:
        return False


def _draw_bar(grid: list[list[tuple[int, int, int]]], col: int, pct: float, colors: dict[str, tuple[int, int, int]], base_col: tuple[int, int, int]) -> None:
    level = pct / 20.0  # 0.0 .. 5.0 rows
    for row_from_bottom in range(5):
        r = 4 - row_from_bottom
        fill = max(0.0, min(1.0, level - row_from_bottom))
        if fill <= 0.02:
            continue
        if row_from_bottom >= 4:
            c = colors["red"]
        elif row_from_bottom == 3:
            c = colors["yellow"]
        else:
            c = base_col
        grid[r][col] = _scale(c, 0.25 + 0.75 * fill)


def _send_frame(rgb75: bytes) -> bool:
    found = qk_hid.find_hidraw_device()
    if not found:
        return False
    path, pid, name = found
    try:
        with qk_hid.QKHidDevice(path, pid, name) as dev:
            dev.start_comm()
            try:
                dev.write_matrix_frame(rgb75)
            finally:
                dev.stop_comm()
        return True
    except Exception:
        return False


def _close_sync() -> None:
    found = qk_hid.find_hidraw_device()
    if not found:
        return
    path, pid, name = found
    try:
        with qk_hid.QKHidDevice(path, pid, name) as dev:
            dev.start_comm()
            try:
                dev.close_matrix_sync()
            finally:
                dev.stop_comm()
    except Exception:
        pass


def _is_pid_running(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def get_status() -> dict[str, Any]:
    if os.path.isfile(PID_FILE):
        try:
            pid = int(open(PID_FILE, "r", encoding="utf-8").read().strip())
            if _is_pid_running(pid):
                st: dict[str, Any] = {"active": True, "pid": pid, "mode": "unknown"}
                if os.path.isfile(STATE_FILE):
                    try:
                        st.update(json.load(open(STATE_FILE, "r", encoding="utf-8")))
                    except Exception:
                        pass
                st["active"] = True
                st["pid"] = pid
                return st
        except Exception:
            pass
    return {"active": False, "pid": 0, "mode": "off"}


def stop_running(restore_sync: bool = True) -> None:
    if os.path.isfile(PID_FILE):
        try:
            pid = int(open(PID_FILE, "r", encoding="utf-8").read().strip())
            if _is_pid_running(pid) and pid != os.getpid():
                os.kill(pid, signal.SIGTERM)
                for _ in range(20):
                    if not _is_pid_running(pid):
                        break
                    time.sleep(0.05)
        except Exception:
            pass
        try:
            os.remove(PID_FILE)
        except OSError:
            pass
    try:
        os.remove(STATE_FILE)
    except OSError:
        pass
    if restore_sync:
        _close_sync()


def _write_state(data: dict[str, Any]) -> None:
    try:
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, STATE_FILE)
    except OSError:
        pass


def run_daemon(mode: str, minutes: int = 25) -> int:
    running = True

    def _on_term(*_: Any) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, _on_term)
    signal.signal(signal.SIGINT, _on_term)

    with open(PID_FILE, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))

    start_ts = time.monotonic()
    total_sec = max(60, minutes * 60)
    notified_done = False
    cpu_prev: tuple[int, int] | None = None
    tick = 0
    theme_check_ts = 0.0
    colors = load_theme_colors()

    _write_state({"mode": mode, "started": time.time(), "minutes": minutes})

    try:
        while running:
            now = time.monotonic()
            if now - theme_check_ts > 4.0:
                colors = load_theme_colors()
                theme_check_ts = now

            grid = _blank_grid()

            if mode == "cpu_gpu":
                cpu, cpu_prev = _read_cpu_pct(cpu_prev)
                ram = _read_ram_pct()
                gpu = _read_gpu_pct()
                _draw_bar(grid, 0, cpu, colors, colors["accent"])
                _draw_bar(grid, 1, cpu, colors, colors["accent"])
                _draw_bar(grid, 2, ram, colors, colors["cyan"])
                _draw_bar(grid, 3, gpu, colors, colors["green"])
                _draw_bar(grid, 4, gpu, colors, colors["green"])
                _write_state({"mode": mode, "cpu": round(cpu), "ram": round(ram), "gpu": round(gpu)})
                sleep_s = 0.75

            elif mode == "mic_alert":
                live = _mic_is_live()
                pulse = 0.55 + 0.45 * math.sin(tick * 0.8)
                if live:
                    red = _scale(colors["red"], pulse)
                    # Bold 5x5 ON-AIR diamond / cross alert
                    coords = [
                        (0, 2), (1, 1), (1, 2), (1, 3),
                        (2, 0), (2, 1), (2, 2), (2, 3), (2, 4),
                        (3, 1), (3, 2), (3, 3), (4, 2),
                    ]
                    for r, c in coords:
                        grid[r][c] = red
                else:
                    # Subtle calm center dot in theme accent
                    grid[2][2] = _scale(colors["accent"], 0.25 + 0.15 * pulse)
                _write_state({"mode": mode, "mic_live": live})
                sleep_s = 0.45

            elif mode == "pomodoro":
                elapsed = now - start_ts
                rem = max(0.0, total_sec - elapsed)
                done_leds = min(25, int((elapsed / total_sec) * 25.0))
                pulse = 0.4 + 0.6 * (0.5 + 0.5 * math.sin(tick * 0.9))
                if rem <= 0.0:
                    # Finished -> gentle pulsing green checkmark
                    if not notified_done:
                        notified_done = True
                        try:
                            subprocess.Popen(
                                ["notify-send", "Pomodoro Complete", f"{minutes} min focus session finished!"],
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                            )
                        except OSError:
                            pass
                    grn = _scale(colors["green"], pulse)
                    for r, c in [(2, 0), (3, 1), (4, 2), (3, 3), (2, 4), (1, 4)]:
                        grid[r][c] = grn
                else:
                    for idx in range(25):
                        r, c = divmod(idx, 5)
                        if idx < done_leds:
                            grid[r][c] = _scale(colors["green"], 0.7)
                        elif idx == done_leds:
                            grid[r][c] = _scale(colors["accent"], pulse)
                        else:
                            grid[r][c] = _scale(colors["accent"], 0.08)
                _write_state({"mode": mode, "minutes": minutes, "remaining_sec": int(rem)})
                sleep_s = 0.6

            elif mode == "notify":
                # Ambient breathing accent ring
                pulse = 0.2 + 0.8 * (0.5 + 0.5 * math.sin(tick * 0.45))
                col = _scale(colors["accent"], pulse * 0.7)
                ring = [(0, 1), (0, 2), (0, 3), (1, 0), (1, 4), (2, 0), (2, 4), (3, 0), (3, 4), (4, 1), (4, 2), (4, 3)]
                for r, c in ring:
                    grid[r][c] = col
                grid[2][2] = _scale(colors["cyan"], 1.0 - pulse * 0.5)
                sleep_s = 0.35
            else:
                break

            _send_frame(_grid_to_bytes(grid))
            tick += 1
            end_sleep = time.monotonic() + sleep_s
            while running and time.monotonic() < end_sleep:
                time.sleep(0.08)
    finally:
        try:
            if os.path.isfile(PID_FILE) and int(open(PID_FILE).read().strip()) == os.getpid():
                os.remove(PID_FILE)
        except Exception:
            pass
        _close_sync()
    return 0


def main() -> int:
    argv = sys.argv[1:]
    json_mode = "--json" in argv
    argv = [a for a in argv if a != "--json"]

    minutes = 25
    if "--minutes" in argv:
        idx = argv.index("--minutes")
        if idx + 1 < len(argv):
            minutes = max(1, min(120, int(argv[idx + 1])))
            del argv[idx : idx + 2]

    cmd = argv[0] if argv else "status"

    if cmd == "_daemon":
        mode = argv[1] if len(argv) > 1 else "cpu_gpu"
        return run_daemon(mode, minutes=minutes)

    if cmd == "status":
        st = get_status()
        print(json.dumps(st) if json_mode else f"Matrix live: {st['mode']} (active={st['active']})")
        return 0

    if cmd == "stop":
        stop_running(restore_sync=True)
        out = {"ok": True, "active": False, "mode": "off"}
        print(json.dumps(out) if json_mode else "Stopped live matrix widget")
        return 0

    if cmd == "frame":
        if len(argv) < 2:
            raise ValueError("Usage: frame <150-hex-chars>")
        stop_running(restore_sync=False)
        raw = bytes.fromhex(argv[1].strip())
        ok = _send_frame(raw)
        out = {"ok": ok, "active": False, "mode": "custom"}
        print(json.dumps(out) if json_mode else ("Updated custom 5x5 frame" if ok else "Keyboard not connected"))
        return 0 if ok else 1

    if cmd == "start":
        mode = argv[1] if len(argv) > 1 else "cpu_gpu"
        if mode not in ("cpu_gpu", "mic_alert", "pomodoro", "notify"):
            raise ValueError(f"Unknown matrix live mode: {mode}")
        stop_running(restore_sync=False)
        proc = subprocess.Popen(
            [sys.executable, os.path.abspath(__file__), "_daemon", mode, "--minutes", str(minutes)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        time.sleep(0.15)
        out = {"ok": True, "active": True, "mode": mode, "pid": proc.pid, "minutes": minutes}
        print(json.dumps(out) if json_mode else f"Started live matrix widget: {mode} (pid {proc.pid})")
        return 0

    raise ValueError(f"Unknown command: {cmd}")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        if "--json" in sys.argv:
            print(json.dumps({"ok": False, "error": str(exc)}))
            sys.exit(0)
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
