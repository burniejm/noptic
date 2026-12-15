"""Live thermal viewer.

    python -m noptic.viewer                          # live from the ECU over USB
    python -m noptic.viewer --replay noptic_payload.bin
    python -m noptic.viewer --replay noptic_raw.bin --raw

Keys: q/Esc quit · p palette · a auto-contrast · +/- zoom · h/v flip · r rotate
      d HUD · s snapshot · space start/stop recording · f fullscreen
"""

import argparse
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from .capture import CaptureWorker, FileSource, UsbSource
from .render import PALETTES, Renderer

WINDOW = "NOPTIC"


class Rate:
    """Events per second over a sliding ~1 s window."""

    def __init__(self):
        self.t, self.n, self.value = time.monotonic(), 0, 0.0

    def update(self, count):
        now = time.monotonic()
        if now - self.t >= 1.0:
            self.value = (count - self.n) / (now - self.t)
            self.t, self.n = now, count
        return self.value


def _hud(img, lines):
    y = 18
    for line in lines:
        cv2.putText(img, line, (8, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(img, line, (8, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 1, cv2.LINE_AA)
        y += 18


def main(argv=None):
    ap = argparse.ArgumentParser(description="NOPTIC live thermal viewer")
    ap.add_argument("--replay", help="replay a capture file instead of live USB")
    ap.add_argument("--raw", action="store_true", help="replay file still contains FTDI status bytes")
    ap.add_argument("--dump", help="also write the live stripped payload stream to this file")
    ap.add_argument("--size", default="968x762", help="window size WxH (default ~3x sensor)")
    ap.add_argument("--fullscreen", action="store_true")
    ap.add_argument("--read-size", type=int, default=65536, help="USB bulk read size in bytes")
    ap.add_argument("--out", default="captures", help="folder for snapshots and recordings")
    args = ap.parse_args(argv)

    size = tuple(int(v) for v in args.size.lower().split("x"))
    out_dir = Path(args.out)

    if args.replay:
        source = FileSource(args.replay, raw=args.raw)
    else:
        source = UsbSource(read_size=args.read_size, dump_path=args.dump)
    worker = CaptureWorker(source)
    worker.start()

    r = Renderer()
    show_hud = True
    fullscreen = args.fullscreen
    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW, *size)
    if fullscreen:
        cv2.setWindowProperty(WINDOW, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)

    mb_rate, tx_rate, uniq_rate, disp_rate = Rate(), Rate(), Rate(), Rate()
    shown_seq, displayed, dropped = 0, 0, 0
    writer, rec_path = None, None
    blank = np.zeros((size[1], size[0], 3), np.uint8)
    view = blank

    try:
        while True:
            snap = worker.snapshot()
            if snap.frame is not None and snap.seq != shown_seq:
                dropped += snap.seq - shown_seq - 1 if shown_seq else 0
                shown_seq = snap.seq
                view = r.render(snap.frame.pixels, size)
                displayed += 1
                if writer is not None:
                    writer.write(view)

            img = view.copy()
            if show_hud:
                lines = [
                    f"{snap.status}   sync {'LOCKED' if snap.locked else 'SEARCHING'}",
                    f"USB {mb_rate.update(snap.bytes_in) / 1e6:5.1f} MB/s   "
                    f"stream {tx_rate.update(snap.frames):5.1f} fps   "
                    f"unique {uniq_rate.update(snap.unique):5.1f} fps   "
                    f"shown {disp_rate.update(displayed):5.1f} fps",
                    f"sync lost {snap.sync_lost}  resyncs {snap.sync_acquired}  "
                    f"reconnects {snap.reconnects}  timeouts {snap.timeouts}  ui-dropped {dropped}",
                    f"{r.palette_name}  contrast {'auto' if r.auto_contrast else 'linear'}  zoom {r.zoom:.1f}x"
                    + ("  REC" if writer else ""),
                ]
                if snap.error:
                    lines.append(f"capture thread died: {snap.error}")
                _hud(img, lines)
            cv2.imshow(WINDOW, img)

            key = cv2.waitKey(5) & 0xFF
            if key in (ord("q"), 27):
                break
            if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break
            if key == ord("p"):
                r.palette = (r.palette + 1) % len(PALETTES)
            elif key == ord("a"):
                r.auto_contrast = not r.auto_contrast
            elif key in (ord("+"), ord("=")):
                r.zoom = min(r.zoom * 1.25, 8.0)
            elif key in (ord("-"), ord("_")):
                r.zoom = max(r.zoom / 1.25, 1.0)
            elif key == ord("h"):
                r.flip_h = not r.flip_h
            elif key == ord("v"):
                r.flip_v = not r.flip_v
            elif key == ord("r"):
                r.rotate = (r.rotate + 1) % 4
            elif key == ord("d"):
                show_hud = not show_hud
            elif key == ord("f"):
                fullscreen = not fullscreen
                cv2.setWindowProperty(WINDOW, cv2.WND_PROP_FULLSCREEN,
                                      cv2.WINDOW_FULLSCREEN if fullscreen else cv2.WINDOW_NORMAL)
            elif key == ord("s") and snap.frame is not None:
                out_dir.mkdir(exist_ok=True)
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                cv2.imwrite(str(out_dir / f"{stamp}_raw.png"), snap.frame.pixels)  # unprocessed sensor bytes
                cv2.imwrite(str(out_dir / f"{stamp}_view.png"), view)
                print(f"snapshot saved: {out_dir}/{stamp}_*.png")
            elif key == ord(" "):
                if writer is None:
                    out_dir.mkdir(exist_ok=True)
                    rec_path = out_dir / f"{datetime.now():%Y%m%d-%H%M%S}.mp4"
                    # Unique sensor frames arrive at ~30 Hz; one written per new frame.
                    writer = cv2.VideoWriter(str(rec_path), cv2.VideoWriter_fourcc(*"mp4v"), 30, size)
                    print(f"recording to {rec_path}")
                else:
                    writer.release()
                    writer = None
                    print(f"recording saved: {rec_path}")
    except KeyboardInterrupt:
        pass
    finally:
        if writer is not None:
            writer.release()
        worker.stop()
        worker.join(timeout=2.0)
        cv2.destroyAllWindows()
        s = worker.snapshot()
        print(f"frames {s.frames} unique {s.unique} sync-lost {s.sync_lost} "
              f"resyncs {s.sync_acquired} reconnects {s.reconnects} ui-dropped {dropped}")


if __name__ == "__main__":
    main()
