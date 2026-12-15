
import usb.core
import usb.util
import usb.backend.libusb1
import subprocess
import time

prefix = subprocess.check_output(
    ["brew", "--prefix", "libusb"],
    text=True
).strip()

backend = usb.backend.libusb1.get_backend(
    find_library=lambda x: f"{prefix}/lib/libusb-1.0.dylib"
)

dev = usb.core.find(
    idVendor=0x0403,
    idProduct=0x7DE0,
    backend=backend
)

if dev is None:
    raise RuntimeError("NOPTIC not found")

print("NOPTIC connected")

raw = bytearray()
payload = bytearray()
transfers = 0
timeouts = 0
duration = 10

try:
    usb.util.claim_interface(dev, 0)

    # Reset FTDI bit mode
    dev.ctrl_transfer(0x40, 0x0B, 0x0000, 1)
    time.sleep(0.1)

    # Enable synchronous FIFO mode (0x40)
    dev.ctrl_transfer(0x40, 0x0B, 0x40FF, 1)
    time.sleep(0.1)

    # Set latency timer to 2 ms
    dev.ctrl_transfer(0x40, 0x09, 2, 1)

    print("Synchronous FIFO mode requested")

    print(f"Listening for {duration} seconds...")
    start = time.monotonic()

    while time.monotonic() - start < duration:
        try:
            data = bytes(dev.read(
                0x81,
                16384,
                timeout=500
            ))

            raw.extend(data)
            transfers += 1

            # FTDI prepends two status bytes
            # to each USB packet.
            for offset in range(0, len(data), 512):
                packet = data[offset:offset + 512]
                if len(packet) > 2:
                    payload.extend(packet[2:])

        except usb.core.USBTimeoutError:
            timeouts += 1

finally:
    usb.util.dispose_resources(dev)

elapsed = time.monotonic() - start

with open("noptic_raw.bin", "wb") as f:
    f.write(raw)

with open("noptic_payload.bin", "wb") as f:
    f.write(payload)

print(f"\nCapture complete")
print(f"Transfers: {transfers}")
print(f"Timeouts: {timeouts}")
print(f"Raw bytes: {len(raw):,}")
print(f"Payload bytes: {len(payload):,}")
print(f"Throughput: {len(payload)/elapsed:,.0f} B/s")
print(f"First 128 payload bytes:")
print(payload[:128].hex(" "))
