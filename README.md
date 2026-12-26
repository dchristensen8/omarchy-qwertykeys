# Qwertykeys Hub (`dchristensen8.qwertykeys`)

A **100% local, offline** Omarchy shell bar plugin and keyboard-driven control panel for **Qwertykeys, Neo, and OwLab** (`0x36B0`) mechanical keyboards.

Talks directly to the keyboard's vendor raw-HID interface (`Usage Page 0xFF60`, `Usage 0x61`) over `/dev/hidraw*` using only Python's standard library — **no browser, no cloud, zero network requests**.

## Features

- **Bar Icon & Live Tooltip:** Shows connection state, live battery percentage + charging status, and current RGB effect. Left-click opens the control panel; right-click toggles backlight RGB.
- **Auto-Detected Hardware Capabilities:** Automatically reads the connected board's capabilities and shows only the sections your keyboard supports:
  - **Backlight RGB:** All 19 onboard effects, brightness, speed, rainbow cycle, 8 quick solid color swatches, and effect direction.
  - **Accent Lighting & Dot-Matrix:** Logo bar toggle/effect/brightness, side light toggle/effect/brightness, audio-reactive pickup bar toggle, and 5×5 dot-matrix mode (`Type`, `Meteor`, `Code`) & brightness.
  - **Keyboard & Performance Modes:** Win/Linux vs macOS layout, Win Lock, N-Key Rollover (NKRO), Snap Tap (SOCD), WASD ↔ Arrows swap, F-Row media mode, debounce (`1ms`–`8ms`), and sleep timeout.
  - **LCD Screen & Theme-Synced Tapping Cat (QK100 Mk2 / QK75 AIR):** One-click **Sync Cat to Theme** recolors the stock tapping-cat sprites to match your active Omarchy `colors.toml` palette, plus **Sync Clock** (`0xAA 0x17` RTC + LCD colors) and **Restore Stock**.
- **Keyboard-First Navigation:** Navigate with `j`/`k` or `Up`/`Down`, adjust sliders/segments with `h`/`l` or `Left`/`Right`, activate with `Enter`/`Space`, toggle RGB with `l`, refresh with `r`, switch panels with `Tab`, close with `Esc`.

## Supported Keyboards

Works with USB-C wired Qwertykeys / Neo / OwLab keyboards using vendor ID `0x36B0` and the `0xAA` raw-HID configuration protocol, including:

- **QK100 Mk2** (`36B0:3059` — tested live) & **QK100 Mk2 ISO** (`36B0:3081`)
- **QK75 AIR** (`36B0:305A`)
- **Neo Code 75 / 80 / 98 / 108** (ANSI & ISO: `307E`, `307F`, `3110`, `3112`, `311B`, `311C`, `314D`, `314F`)
- **OWARIA80** (`31BA`), **OW80** (`31D2`), and other `36B0:*` QK Hub-compatible boards

> **Note:** Keyboard must be connected via **wired USB-C** (2.4GHz dongle and Bluetooth do not tunnel the raw-HID configuration channel).

## Dependencies

- Omarchy 4.5 / 4.6+ (`omarchy-shell`)
- `python3` (standard library only — no `pip` packages required)
- A `udev` rule granting your desktop session `uaccess` permission to `36b0` `hidraw` devices

## Installation

### 1. Install the plugin

```bash
git clone https://github.com/dchristensen8/omarchy-qwertykeys.git \
  ~/.config/omarchy/plugins/dchristensen8.qwertykeys
omarchy-shell shell rescanPlugins
omarchy bar put dchristensen8.qwertykeys --section right
```

### 2. Add the `udev` rule (one-time)

Linux restricts `/dev/hidraw*` to root by default. Create `/etc/udev/rules.d/62-qwertykeys.rules` (numbered before `73-seat-late.rules` so `uaccess` grants your active session ACL **only** to the exact raw-HID configuration channel matching both interface `03/00/00` and the report descriptor checked by `qk_hid.py` / `qk_cat_theme.py` — never boot/NKRO keyboard interfaces or raw `/dev/bus/usb` device nodes):

```bash
sudo tee /etc/udev/rules.d/62-qwertykeys.rules >/dev/null <<'EOF'
# Qwertykeys / Neo / OwLab (0x36b0): exact raw-HID config channel only (03/00/00 + Usage Page 0xFF60 Usage 0x61)
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="36b0", ENV{QK_VENDOR}="1"
SUBSYSTEM=="hidraw", ENV{QK_VENDOR}=="1", ATTRS{bInterfaceClass}=="03", ATTRS{bInterfaceSubClass}=="00", ATTRS{bInterfaceProtocol}=="00", PROGRAM="/usr/bin/hexdump -vn5 -e '5/1 \"%02x\"' /sys%p/device/report_descriptor", RESULT=="0660ff0961", TAG+="uaccess"

# Optional QK100 Mk2 LCD MCU (1919:1919): exact LCD raw-HID interface only (03/00/00 + Usage Page 0x00FF Usage 0x01)
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1919", ATTRS{idProduct}=="1919", ENV{QK_LCD}="1"
SUBSYSTEM=="hidraw", ENV{QK_LCD}=="1", ATTRS{bInterfaceClass}=="03", ATTRS{bInterfaceSubClass}=="00", ATTRS{bInterfaceProtocol}=="00", PROGRAM="/usr/bin/hexdump -vn5 -e '5/1 \"%02x\"' /sys%p/device/report_descriptor", RESULT=="06ff000901", TAG+="uaccess"
EOF
sudo udevadm control --reload-rules && sudo udevadm trigger --subsystem-match=hidraw
```

Unplug and replug your USB-C cable if the device was already connected.

## CLI Usage

The bundled `qk_hid.py` helper can also be run directly from the terminal:

```bash
python3 ~/.config/omarchy/plugins/dchristensen8.qwertykeys/qk_hid.py status
python3 ~/.config/omarchy/plugins/dchristensen8.qwertykeys/qk_hid.py light color 00d4ff
python3 ~/.config/omarchy/plugins/dchristensen8.qwertykeys/qk_hid.py snaptap on
```

## Removal

```bash
omarchy bar remove dchristensen8.qwertykeys
rm -rf ~/.config/omarchy/plugins/dchristensen8.qwertykeys
sudo rm -f /etc/udev/rules.d/62-qwertykeys.rules
omarchy-shell shell rescanPlugins
```

## License

MIT — see [LICENSE](LICENSE).
