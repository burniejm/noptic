# noptic

Live digital video from a NOPTIC automotive night-vision ECU over its mini-USB
port (FTDI FT232H, `0403:7DE0`), on macOS now and a Raspberry Pi later.

Not affiliated with or endorsed by NOPTIC. Use at your own risk with hardware you own.

## Setup

```sh
brew install libusb            # Pi / Debian: sudo apt install libusb-1.0-0
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
```

Call the venv interpreter directly (`./.venv/bin/python`). The shell's `python` has picked the wrong interpreter on this Mac before.

## Run

```sh
./.venv/bin/python -m noptic.viewer                           # live from the ECU
./.venv/bin/python -m noptic.viewer --replay noptic_payload.bin
./.venv/bin/python -m noptic.handheld                         # touchscreen UI in an 800x480 window
./.venv/bin/python -m tools.probe --seconds 10                # headless stats, no window
./.venv/bin/python -m pytest -q tests
```

| Key | Action |
|---|---|
| q / Esc | quit |
| p | cycle palette (white-hot, black-hot, ironbow, rainbow) |
| a | toggle auto contrast |
| + / - | digital zoom |
| h / v / r | flip horizontal / flip vertical / rotate 90° |
| d | toggle diagnostics overlay |
| s | snapshot (raw sensor PNG + rendered PNG into `captures/`) |
| space | start/stop MP4 recording |
| f | fullscreen |

The desktop viewer above uses OpenCV. `noptic.handheld` is the touchscreen UI for the device. Its buttons are PALETTE, ZOOM, FLIP, SNAP, REC and INFO, and holding INFO for 2 s quits. It responds to the keys `p z f s` space `i q` as well.

## Raspberry Pi

Tested on a Raspberry Pi 4B with Raspberry Pi OS Lite (64-bit, Debian 13 "trixie"), driving an HDMI monitor. The probe holds sync at about 10 MB/s and 30 unique fps, the same as on the Mac. The 4.3" DSI touchscreen is not tested yet.

Flash **Raspberry Pi OS Lite (64-bit)** with Raspberry Pi Imager, and turn on SSH in its settings. Then, on the Pi:

```sh
sudo apt install -y git
git clone https://github.com/burniejm/noptic.git ~/noptic && cd ~/noptic
sudo ./deploy/install.sh            # apt packages, udev rule for 0403:7de0, systemd unit
# log out and back in, then:
python3 -m tools.probe --seconds 10 # headless check: expect ~30 unique fps, sync lost 0
SDL_VIDEODRIVER=kmsdrm python3 -m noptic.handheld --fullscreen
sudo systemctl enable --now noptic  # start at boot
```

The UI draws straight to the display through KMS/DRM, so use Raspberry Pi OS Lite or boot to the console rather than the desktop. Snapshots and recordings go to `~/captures`.

Until the touchscreen is fitted, an HDMI monitor (on HDMI 0, next to the power socket) and a USB keyboard work: the UI fills the monitor at its own resolution, and the `p z f s` space `i q` keys control it.

## Layout

- `noptic/transport.py`: USB discovery, FTDI sync-FIFO setup, reads, cleanup
- `noptic/decoder.py`: FTDI status stripping and a streaming frame decoder with automatic sync
- `noptic/geometry.py`: stream geometry constants
- `noptic/capture.py`: background capture thread, USB/replay sources, reconnect handling
- `noptic/render.py`: contrast, palettes and transforms (display only)
- `noptic/viewer.py`: OpenCV desktop viewer (development)
- `noptic/handheld.py`: fullscreen touchscreen UI (pygame/SDL)
- `noptic/recording.py`: snapshots, MP4 recording, rate counters
- `deploy/`: Pi install script, udev rule, systemd unit
- `docs/`: build-log blog (GitHub Pages, Jekyll) and `docs/PROTOCOL.md`; `tools/blog_figures.py` regenerates its charts
- `tools/probe.py`: headless live diagnostics
- `capture.py`, `decode.py`, `noptic.py`: the original experiment scripts, kept for reference

See [`docs/PROTOCOL.md`](docs/PROTOCOL.md) for the protocol findings and open questions.
