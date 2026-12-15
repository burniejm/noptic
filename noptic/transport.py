"""USB transport for the NOPTIC ECU (FTDI FT232H, VID:PID 0403:7DE0, custom PID).

Only the FTDI requests documented in docs/PROTOCOL.md are sent. They are volatile
(no EEPROM writes) and a power cycle restores defaults.
"""

import os
import platform
import time

import usb.backend.libusb1
import usb.core
import usb.util

from .decoder import strip_ftdi_status

VID, PID = 0x0403, 0x7DE0
EP_IN = 0x81
INTERFACE = 0
FTDI_INDEX = 1  # wIndex for interface A

# FTDI vendor requests (bmRequestType 0x40)
SIO_SET_LATENCY_TIMER = 0x09
SIO_SET_BITMODE = 0x0B
BITMODE_RESET = 0x0000
BITMODE_SYNC_FIFO = 0x40FF  # mode 0x40 (sync FIFO), all pins mask 0xFF


class DeviceNotFound(RuntimeError):
    pass


def _backend():
    """libusb backend. Normal discovery on Linux; Homebrew locations as a fallback on macOS."""
    be = usb.backend.libusb1.get_backend()
    if be is not None or platform.system() != "Darwin":
        return be
    for prefix in (os.environ.get("HOMEBREW_PREFIX", ""), "/opt/homebrew", "/usr/local"):
        path = os.path.join(prefix, "lib", "libusb-1.0.dylib")
        if prefix and os.path.exists(path):
            return usb.backend.libusb1.get_backend(find_library=lambda _: path)
    return None


class NopticUSB:
    def __init__(self, read_size: int = 16384, timeout_ms: int = 500, latency_ms: int = 2):
        self.read_size = read_size
        self.timeout_ms = timeout_ms
        self.latency_ms = latency_ms
        self.dev = None
        self.transfers = 0
        self.timeouts = 0

    def open(self):
        backend = _backend()
        if backend is None:
            raise RuntimeError("libusb not found (macOS: brew install libusb; Pi: apt install libusb-1.0-0)")
        dev = usb.core.find(idVendor=VID, idProduct=PID, backend=backend)
        if dev is None:
            raise DeviceNotFound("NOPTIC ECU (0403:7DE0) not found: check USB cable and 12 V power")
        try:
            if dev.is_kernel_driver_active(INTERFACE):
                dev.detach_kernel_driver(INTERFACE)
        except (NotImplementedError, usb.core.USBError):
            pass  # macOS / no driver bound
        try:
            usb.util.claim_interface(dev, INTERFACE)
            dev.ctrl_transfer(0x40, SIO_SET_BITMODE, BITMODE_RESET, FTDI_INDEX)
            time.sleep(0.1)
            dev.ctrl_transfer(0x40, SIO_SET_BITMODE, BITMODE_SYNC_FIFO, FTDI_INDEX)
            time.sleep(0.1)
            dev.ctrl_transfer(0x40, SIO_SET_LATENCY_TIMER, self.latency_ms, FTDI_INDEX)
        except usb.core.USBError:
            usb.util.dispose_resources(dev)
            raise
        self.dev = dev
        return self

    def read_payload(self) -> bytes:
        """One bulk transfer with FTDI status bytes stripped. b'' on timeout."""
        try:
            data = self.dev.read(EP_IN, self.read_size, timeout=self.timeout_ms)
        except usb.core.USBTimeoutError:
            self.timeouts += 1
            return b""
        self.transfers += 1
        return strip_ftdi_status(data)

    def close(self):
        dev, self.dev = self.dev, None
        if dev is None:
            return
        try:
            dev.ctrl_transfer(0x40, SIO_SET_BITMODE, BITMODE_RESET, FTDI_INDEX)
        except usb.core.USBError:
            pass  # likely unplugged
        try:
            usb.util.release_interface(dev, INTERFACE)
        except usb.core.USBError:
            pass
        usb.util.dispose_resources(dev)

    def __enter__(self):
        return self.open()

    def __exit__(self, *exc):
        self.close()
