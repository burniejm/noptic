
import usb.core
import usb.util

dev = usb.core.find(
    idVendor=0x0403,
    idProduct=0x7DE0
)

if dev is None:
    raise RuntimeError("NOPTIC not found")

print(dev)

for cfg in dev:
    for intf in cfg:
        print(f"Interface: {intf.bInterfaceNumber}")
        print(f"Class: {intf.bInterfaceClass:#04x}")

        for ep in intf:
            print(
                f"Endpoint: {ep.bEndpointAddress:#04x}, "
                f"Attributes: {ep.bmAttributes:#04x}, "
                f"Packet size: {ep.wMaxPacketSize}"
            )
