"""Desktop thermal viewer (OpenCV window), for development on the Mac.

    python -m noptic.viewer                          # live from the ECU over USB
    python -m noptic.viewer --replay noptic_payload.bin
    python -m noptic.viewer --replay noptic_raw.bin --raw

Keys: q/Esc quit · p palette · a auto-contrast · +/- zoom · h/v flip · r rotate
      d HUD · s snapshot · space start/stop recording · f fullscreen

For the touchscreen handheld, see noptic.handheld.
"""

import argparse

import cv2

from .capture import CaptureWorker, add_source_args, make_source
from .recording import Rate, Recorder
from .render import PALETTES, Renderer

WINDOW = "NOPTIC"


def _hud(img, lines):
    y = 18
    for line in lines:
        cv2.putText(img, line, (8, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(img, line, (8, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 1, cv2.LINE_AA)
        y += 18


def main(argv=None):
    ap = argparse.ArgumentParser(description="NOPTIC desktop thermal viewer")
    add_source_args(ap)
    ap.add_argument("--size", default="968x762", help="window size WxH (default ~3x sensor)")
    ap.add_argument("--fullscreen", action="store_true")
    ap.add_argument("--out", default="captures", help="folder for snapshots and recordings")
    args = ap.parse_args(argv)

    size = tuple(int(v) for v in args.size.lower().split("x"))
    worker = CaptureWorker(make_source(args))
    worker.start()

    r = Renderer()
    rec = Recorder(args.out)
    show_hud = True
    fullscreen = args.fullscreen
    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW, *size)
    if fullscreen:
        cv2.setWindowProperty(WINDOW, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)

    mb_rate, tx_rate, uniq_rate, disp_rate = Rate(), Rate(), Rate(), Rate()
    shown_seq, displayed, dropped = 0, 0, 0
    view = r.render_blank(size)

    try:
        while True:
            snap = worker.snapshot()
            if snap.frame is not None and snap.seq != shown_seq:
                dropped += snap.seq - shown_seq - 1 if shown_seq else 0
                shown_seq = snap.seq
                view = r.render(snap.frame.pixels, size)
                displayed += 1
                rec.write(view)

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
                    + ("  REC" if rec.recording else ""),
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
                print(f"snapshot saved: {rec.snapshot(snap.frame.pixels, view)}")
            elif key == ord(" "):
                was = rec.recording
                path = rec.toggle(size)
                print(f"{'recording saved' if was else 'recording to'}: {path}")
    except KeyboardInterrupt:
        pass
    finally:
        rec.stop()
        worker.stop()
        worker.join(timeout=2.0)
        cv2.destroyAllWindows()
        s = worker.snapshot()
        print(f"frames {s.frames} unique {s.unique} sync-lost {s.sync_lost} "
              f"resyncs {s.sync_acquired} reconnects {s.reconnects} ui-dropped {dropped}")


if __name__ == "__main__":
    main()
