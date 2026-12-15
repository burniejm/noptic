"""Headless live check: capture for N seconds, report throughput / sync / frame rates.

    python -m tools.probe --seconds 10 [--dump session.bin]

No display required, so it is also the first thing to run on the Pi.
"""

import argparse
import time

from noptic.capture import CaptureWorker, UsbSource


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=10)
    ap.add_argument("--read-size", type=int, default=65536)
    ap.add_argument("--dump", help="write stripped payload to this file")
    args = ap.parse_args()

    w = CaptureWorker(UsbSource(read_size=args.read_size, dump_path=args.dump))
    t0 = time.monotonic()
    w.start()
    first_frame = None
    last = w.snapshot()
    while (elapsed := time.monotonic() - t0) < args.seconds:
        time.sleep(1.0)
        s = w.snapshot()
        if first_frame is None and s.frame is not None:
            first_frame = elapsed
        print(f"{elapsed:5.1f}s  {s.status:10.10}  {'LOCK' if s.locked else 'SRCH'}  "
              f"{(s.bytes_in - last.bytes_in) / 1e6:5.2f} MB/s  "
              f"stream {s.frames - last.frames:3d} fps  unique {s.unique - last.unique:3d} fps  "
              f"lost {s.sync_lost}  timeouts {s.timeouts}  reconnects {s.reconnects}")
        last = s
    w.stop()
    w.join(timeout=2)
    s = w.snapshot()
    dt = time.monotonic() - t0
    print(f"\ntotal {s.bytes_in / 1e6:.1f} MB, {s.frames} frames ({s.frames / dt:.1f}/s), "
          f"{s.unique} unique ({s.unique / dt:.1f}/s), sync acquired {s.sync_acquired}, lost {s.sync_lost}, "
          f"first frame after {first_frame}s, error={s.error or 'none'}")


if __name__ == "__main__":
    main()
