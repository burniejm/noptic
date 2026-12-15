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

## Layout

- `noptic/transport.py`: USB discovery, FTDI sync-FIFO setup, reads, cleanup
- `noptic/decoder.py`: FTDI status stripping and a streaming frame decoder with automatic sync
- `noptic/geometry.py`: stream geometry constants
- `noptic/capture.py`: background capture thread, USB/replay sources, reconnect handling
- `noptic/render.py`: contrast, palettes and transforms (display only)
- `noptic/viewer.py`: OpenCV viewer
- `tools/probe.py`: headless live diagnostics
- `capture.py`, `decode.py`, `noptic.py`: the original experiment scripts, kept for reference

See [`docs/PROTOCOL.md`](docs/PROTOCOL.md) for the protocol findings and open questions.
