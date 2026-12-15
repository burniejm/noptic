"""Snapshots and video recording, shared by the desktop and handheld UIs."""

import time
from datetime import datetime
from pathlib import Path

import cv2


class Rate:
    """Events per second over a sliding ~1 s window, fed with a running count."""

    def __init__(self):
        self.t, self.n, self.value = time.monotonic(), 0, 0.0

    def update(self, count):
        now = time.monotonic()
        if now - self.t >= 1.0:
            self.value = (count - self.n) / (now - self.t)
            self.t, self.n = now, count
        return self.value


class Recorder:
    def __init__(self, out_dir="captures", fps=30):
        self.out_dir = Path(out_dir)
        self.fps = fps          # unique sensor frames arrive at ~30 Hz; one written per new frame
        self._writer = None
        self.path = None

    @property
    def recording(self) -> bool:
        return self._writer is not None

    def snapshot(self, raw, view_bgr) -> Path:
        """Save the unprocessed sensor frame and what was on screen. Returns the raw PNG path."""
        self.out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        raw_path = self.out_dir / f"{stamp}_raw.png"
        cv2.imwrite(str(raw_path), raw)
        cv2.imwrite(str(self.out_dir / f"{stamp}_view.png"), view_bgr)
        return raw_path

    def toggle(self, size) -> Path:
        """Start or stop recording; size is (w, h) of frames passed to write(). Returns the file path."""
        if self._writer is not None:
            self.stop()
            return self.path
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.out_dir / f"{datetime.now():%Y%m%d-%H%M%S}.mp4"
        self._writer = cv2.VideoWriter(str(self.path), cv2.VideoWriter_fourcc(*"mp4v"), self.fps, size)
        return self.path

    def write(self, view_bgr):
        if self._writer is not None:
            self._writer.write(view_bgr)

    def stop(self):
        if self._writer is not None:
            self._writer.release()
            self._writer = None
