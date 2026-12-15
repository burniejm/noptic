"""Background capture worker: source -> decoder -> latest-frame slot.

The UI only ever sees the newest unique frame; older ones are counted as dropped,
so a slow display can never build an unbounded queue.
"""

import threading
import time
from dataclasses import dataclass

import usb.core

from .decoder import StreamDecoder, strip_ftdi_status
from .geometry import DEFAULT
from .transport import DeviceNotFound, NopticUSB


class UsbSource:
    """Live ECU, reconnecting after unplug / power loss."""

    def __init__(self, read_size=65536, dump_path=None):
        self.read_size = read_size
        self.usb = None
        self.status = "connecting"
        self.dump = open(dump_path, "wb") if dump_path else None

    def read(self) -> bytes:
        if self.usb is None:
            try:
                self.usb = NopticUSB(read_size=self.read_size).open()
                self.status = "connected"
            except DeviceNotFound as e:
                self.status = str(e)
                time.sleep(1.0)
                return b""
            except usb.core.USBError as e:
                # e.g. busy (another viewer has it) or access denied (Linux: udev rule missing)
                self.status = f"cannot open ECU: {e}"
                time.sleep(1.0)
                return b""
        try:
            data = self.usb.read_payload()
        except usb.core.USBError as e:
            self.status = f"USB error: {e}; reconnecting"
            self.usb.close()
            self.usb = None
            time.sleep(0.5)
            raise ConnectionResetError from e
        if self.dump and data:
            self.dump.write(data)
        return data

    @property
    def counters(self):
        u = self.usb
        return (u.transfers, u.timeouts) if u else (0, 0)

    def close(self):
        if self.usb:
            self.usb.close()
        if self.dump:
            self.dump.close()


class FileSource:
    """Replay a captured stream at roughly the live byte rate. Loops at end of file."""

    def __init__(self, path, raw=False, rate=10.2e6, chunk=16384, loop=True):
        self.f = open(path, "rb")
        self.raw, self.rate, self.chunk, self.loop = raw, rate, chunk, loop
        self.status = f"replay {path}"
        self.t0, self.sent = time.monotonic(), 0
        self.counters = (0, 0)

    def read(self) -> bytes:
        data = self.f.read(self.chunk)
        if not data:
            if not self.loop:
                raise EOFError
            self.f.seek(0)
            raise ConnectionResetError  # decoder must resync across the splice
        self.sent += len(data)
        ahead = self.sent / self.rate - (time.monotonic() - self.t0)
        if ahead > 0:
            time.sleep(ahead)
        return strip_ftdi_status(data) if self.raw else data

    def close(self):
        self.f.close()


@dataclass
class Snapshot:
    frame: object = None     # latest decoder.Frame (unique only)
    seq: int = 0             # increments per published frame
    bytes_in: int = 0
    transfers: int = 0
    timeouts: int = 0
    frames: int = 0
    unique: int = 0
    sync_lost: int = 0
    sync_acquired: int = 0
    reconnects: int = 0
    locked: bool = False
    status: str = ""
    error: str = ""


class CaptureWorker(threading.Thread):
    def __init__(self, source, geometry=DEFAULT):
        super().__init__(daemon=True, name="noptic-capture")
        self.source = source
        self.decoder = StreamDecoder(geometry)
        self._lock = threading.Lock()
        self._snap = Snapshot()
        self._stop = threading.Event()
        self._reconnects = 0

    def run(self):
        try:
            while not self._stop.is_set():
                try:
                    data = self.source.read()
                except ConnectionResetError:
                    self.decoder.reset()
                    self._reconnects += 1
                    self._publish(None)
                    continue
                except EOFError:
                    break
                newest = None
                for fr in self.decoder.feed(data) if data else ():
                    if fr.unique:
                        newest = fr
                self._publish(newest)
        except Exception as e:  # surface to UI instead of dying silently
            with self._lock:
                self._snap.error = repr(e)
            raise
        finally:
            self.source.close()

    def _publish(self, frame):
        s, d = self._snap, self.decoder.stats
        with self._lock:
            if frame is not None:
                s.frame = frame
                s.seq += 1
            s.bytes_in, s.frames, s.unique = d.bytes_in, d.frames, d.unique
            s.sync_lost, s.sync_acquired = d.sync_lost, d.sync_acquired
            s.transfers, s.timeouts = self.source.counters
            s.reconnects, s.locked, s.status = self._reconnects, self.decoder.locked, self.source.status

    def snapshot(self) -> Snapshot:
        with self._lock:
            return Snapshot(**vars(self._snap))

    def stop(self):
        self._stop.set()


def add_source_args(ap):
    """Command-line options shared by every front end."""
    ap.add_argument("--replay", help="replay a capture file instead of live USB")
    ap.add_argument("--raw", action="store_true", help="replay file still contains FTDI status bytes")
    ap.add_argument("--dump", help="also write the live stripped payload stream to this file")
    ap.add_argument("--read-size", type=int, default=65536, help="USB bulk read size in bytes")


def make_source(args):
    if args.replay:
        return FileSource(args.replay, raw=args.raw)
    return UsbSource(read_size=args.read_size, dump_path=args.dump)
