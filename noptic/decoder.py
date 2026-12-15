"""Streaming frame decoder: payload bytes in (arbitrary chunking), raw frames out.

Works on the byte stream rather than USB packet boundaries, so a short or
status-only USB packet that shifts row alignment is recovered by re-sync.
"""

from dataclasses import dataclass, field

import numpy as np

from .geometry import DEFAULT, Geometry


def strip_ftdi_status(data, packet_size: int = 512) -> bytes:
    """Remove the 2 FTDI modem-status bytes at the start of every USB packet in one transfer.

    `data` must be exactly one bulk transfer (packets are only aligned within a transfer).
    Status-only packets (2 bytes) contribute nothing.
    """
    a = np.frombuffer(data, dtype=np.uint8)
    full = len(a) // packet_size
    body = a[: full * packet_size].reshape(full, packet_size)[:, 2:].tobytes()
    tail = a[full * packet_size + 2 :]
    return body + tail.tobytes() if len(tail) else body


@dataclass
class DecoderStats:
    frames: int = 0          # frames emitted (including repeats)
    unique: int = 0          # frames that differ from the previous one
    sync_acquired: int = 0   # times lock was (re)acquired
    sync_lost: int = 0       # times an expected sync row was missing
    bytes_in: int = 0
    bytes_discarded: int = 0 # bytes dropped while searching for sync


@dataclass
class Frame:
    pixels: np.ndarray       # uint8 [height, width], a private copy, display-independent
    index: int               # emitted frame counter
    unique: bool             # False if identical to the previous frame (FPGA repeats frames)


class StreamDecoder:
    def __init__(self, geometry: Geometry = DEFAULT, max_buffer_frames: int = 4):
        self.g = geometry
        self.stats = DecoderStats()
        self._buf = bytearray()
        self._pos = None  # offset of the next frame's sync row in _buf, when locked
        self._max_buf = geometry.frame_bytes * max_buffer_frames
        self._last = None

        g = geometry
        pad = np.ones(g.stride, dtype=bool)
        pad[g.content_x[0] : g.content_x[1]] = False
        self._pad_mask = pad

    @property
    def locked(self) -> bool:
        return self._pos is not None

    def reset(self):
        self._buf.clear()
        self._pos = None
        self._last = None

    def feed(self, payload) -> list:
        """Append payload bytes; return the list of complete Frames now available."""
        self._buf += payload
        self.stats.bytes_in += len(payload)
        out = []
        g = self.g
        need = g.frame_bytes + g.stride  # a frame plus the next frame's sync row
        while True:
            if self._pos is None:
                if not self._acquire():
                    break
            p = self._pos
            if len(self._buf) - p < need:
                break
            # The zero run around a sync row is ~200 bytes longer than _is_sync checks, so a
            # small loss of bytes can still pass it at the wrong column phase. Real frames
            # have all-zero padding columns, so also require that: it rejects both a frame
            # torn by a mid-frame loss and a lock that has slipped sideways.
            if not (self._is_sync(p) and self._is_sync(p + g.frame_bytes) and self._padding_clean(p)):
                self.stats.sync_lost += 1
                self._pos = None
                self._drop(p + 1)
                continue
            out.append(self._emit(p))
            self._pos = p + g.frame_bytes
        self._compact()
        return out

    # internals

    def _is_sync(self, off: int) -> bool:
        g = self.g
        n = g.stride * g.sync_rows + g.header_zero_bytes
        return not any(memoryview(self._buf)[off : off + n])

    def _padding_clean(self, p: int) -> bool:
        a = np.frombuffer(self._buf, dtype=np.uint8)  # view; gone on return, before any resize
        return self._pad_score(a, p) == 0

    def _emit(self, p: int) -> Frame:
        g = self.g
        start = p + g.stride * (g.sync_rows + g.header_rows)
        rows = np.frombuffer(self._buf, dtype=np.uint8, count=g.stride * g.image_rows, offset=start)
        pixels = rows.reshape(g.image_rows, g.stride)[:, g.crop_x[0] : g.crop_x[1]].copy()
        unique = self._last is None or not np.array_equal(pixels, self._last)
        self._last = pixels
        self.stats.frames += 1
        self.stats.unique += unique
        return Frame(pixels, self.stats.frames - 1, unique)

    def _acquire(self) -> bool:
        """Search the buffer for a frame sync. On success set _pos and return True."""
        best = self._find_sync()  # numpy views of _buf must be gone before resizing it
        if best is not None:
            self._drop(best)
            self._pos = 0
            self.stats.sync_acquired += 1
            return True
        # No sync yet: keep only a bounded tail that might hold the start of one.
        keep = self.g.frame_bytes + 2 * self.g.stride
        if len(self._buf) > keep:
            self._drop(len(self._buf) - keep)
        return False

    def _find_sync(self):
        g = self.g
        need = g.frame_bytes + g.stride
        a = np.frombuffer(self._buf, dtype=np.uint8)
        nz = np.flatnonzero(a)
        min_run = g.stride * g.sync_rows + g.header_zero_bytes
        for i in np.flatnonzero(np.diff(nz) > min_run):
            run_start, run_end = int(nz[i]) + 1, int(nz[i + 1])  # [run_start, run_end) all zero
            # Valid starts keep sync row + header prefix inside the run. The run normally
            # begins mid-padding of the previous row, so pick the column phase whose
            # padding columns are cleanest across the frame.
            lo, hi = run_start, run_end - min_run
            if hi + need > len(a):
                return None  # wait for more data
            return min(range(lo, hi + 1), key=lambda f: (self._pad_score(a, f), -f))
        return None

    def _pad_score(self, a: np.ndarray, f: int) -> int:
        g = self.g
        start = f + g.stride * (g.sync_rows + g.header_rows)
        rows = a[start : start + g.stride * g.image_rows].reshape(g.image_rows, g.stride)
        return int(np.count_nonzero(rows[:, self._pad_mask]))

    def _drop(self, n: int):
        del self._buf[:n]
        self.stats.bytes_discarded += n
        if self._pos is not None:
            self._pos -= n

    def _compact(self):
        if self._pos is not None and self._pos > 0:
            del self._buf[: self._pos]
            self._pos = 0
        if len(self._buf) > self._max_buf:
            # Should not happen while locked; guard against unbounded growth anyway.
            self.reset()
            self.stats.sync_lost += 1
