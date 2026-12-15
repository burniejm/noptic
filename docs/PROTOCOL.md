# NOPTIC ECU USB video protocol (observed)

These notes come from captures of one NOPTIC Night Vision ECU (PCB "NOPTIC ECU Rev 2.0", FTDI FT232HL + Altera Cyclone III FPGA). They describe observed behaviour, not an official specification. Other hardware revisions may differ.

## USB device

| Field | Value |
|---|---|
| VID:PID | `0403:7DE0` (FTDI vendor ID, custom product ID) |
| Manufacturer / Product | `JSX` / `NOPTIC Spotlight System` |
| Speed | USB 2.0 high speed |
| Interface | 0, vendor specific `FF/FF/FF` |
| Endpoints | bulk IN `0x81`, bulk OUT `0x02`, 512-byte max packet |

This is not a UVC camera. Because the product ID is custom, standard FTDI drivers do not bind to it, and it is accessed directly through libusb.

## Initialisation

Before initialisation the device returns only FTDI status packets. The three standard FTDI vendor requests below start video streaming. All are volatile: nothing is written to EEPROM, and a power cycle restores the defaults.

| Request | bmRequestType | bRequest | wValue | wIndex |
|---|---|---|---|---|
| Reset bit mode | `0x40` | `0x0B` (SET_BITMODE) | `0x0000` | 1 |
| Synchronous FIFO mode, mask `0xFF` | `0x40` | `0x0B` (SET_BITMODE) | `0x40FF` | 1 |
| Latency timer 2 ms | `0x40` | `0x09` (SET_LATENCY_TIMER) | 2 | 1 |

Wait about 100 ms after each bit-mode request. Nothing has to be sent on bulk OUT. On exit, `noptic` sends the bit-mode reset again.

## Transport framing

Every USB packet of up to 512 bytes starts with 2 FTDI modem-status bytes (observed: `32 60`). Strip them per packet, inside each bulk transfer, before joining the data. A short packet, including a 2-byte status-only packet, ends a transfer. The resulting payload is a continuous byte stream at about 9–10 MB/s.

## Frame format

| Item | Value |
|---|---|
| Row stride | 510 bytes |
| Rows per frame | 256 (130,560 bytes) |
| Row 0 | all zero (**frame sync**) |
| Row 1 | zero except the last one or two data bytes (header/blanking) |
| Rows 2–255 | 254 image rows |
| Bytes 0–17 and 343–509 of every row | always zero (padding) |
| Bytes 18–342 | data; byte 342 of row *n* repeats byte 18 of row *n+1* |
| Displayed crop | bytes 19–341, giving a **323×254** 8-bit image |

No other row in the stream is ever entirely zero, so the decoder syncs on a zero run at least 810 bytes long (one sync row plus the start of the header). It picks the column phase whose padding columns are all zero, then on every frame checks that the expected sync row is present.

In practice each 510-byte packet payload carries exactly one row. The decoder does not depend on that.

## Frame rate

The sensor delivers **30 unique frames per second**. The FPGA re-sends each frame several times, so the transmitted frame rate (about 65–90 frames/s) depends on how fast the host reads. Consecutive repeats are byte-for-byte identical. Different frames differ by sensor noise even when the scene is static.

## Pixel data

Pixels are 8-bit and contrast-scaled by the ECU frame by frame: every frame's minimum is 0 and its maximum is about 250–255. No gain, offset or other metadata appears in the padding or header bytes. **The stream is not radiometric**, and pixel values cannot be converted to temperatures.

## Open questions

- Native sensor resolution versus the 323×254 data area (are there border columns or rows?).
- Whether bulk OUT accepts commands (untested on purpose).
- Behaviour of other ECU or firmware revisions.
