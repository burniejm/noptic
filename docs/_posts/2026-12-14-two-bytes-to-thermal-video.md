---
layout: post
title: "From two bytes to live thermal video"
---

I picked up a NOPTIC night-vision system at a police surplus auction. It's meant for a car: a thermal camera head on a coax cable and an ECU box that turns its signal into video for a dashboard screen.

I want a handheld thermal viewer, partly to check my house for drafts and leaks, and partly because a thermal camera is just cool. I could buy one. I'd rather build one and learn something along the way. The plan is roughly pistol-shaped, with a Raspberry Pi, a touchscreen and a Ryobi 18 V tool battery for power.

I'm doing this with AI help. I worked through everything up to the first decoded image in a conversation with ChatGPT, then moved to Claude Code for frame sync, the live viewer and the Raspberry Pi port.

![The thermal camera head from the front. The round window is the infrared lens.]({{ "/assets/camera-head.jpg" | relative_url }})

![The back of the camera head, with its label and a US export-control notice. Serial number blurred.]({{ "/assets/camera-label.jpg" | relative_url }})

The camera's label carries a US export-control notice: thermal imagers are regulated hardware. This project doesn't send any hardware anywhere. It only publishes software that reads the video this unit already outputs.

The ECU has a composite (RCA) video output, so the obvious route would be a USB video grabber. It also has a mini-USB port, so before buying anything I opened the box up.

## What's inside

![The ECU board, marked "NOPTIC ECU Rev 2.0".]({{ "/assets/ecu-board.jpg" | relative_url }})

![Side view: composite (RCA) output on the left, mini-USB in the middle, camera connector on the right.]({{ "/assets/ecu-side.jpg" | relative_url }})

The parts that matter:

- **U4, Altera Cyclone III FPGA:** does the video processing.
- **U9, ISSI IS61WV51216BLL:** 8 Mbit of SRAM next to the FPGA, almost certainly a frame buffer. That turns out to matter later.
- **U6, FTDI FT232HL:** a high-speed USB 2.0 interface chip. Most people know FTDI chips as USB-to-serial converters, but the FT232H also has a *synchronous FIFO* mode: an 8-bit parallel bus to an FPGA at up to 40 MB/s.
- **U10, Analog Devices ADV7125:** a video DAC, which presumably drives the analog output.
- **U3, Linear LT3694:** a regulator for the board's power supplies.

Two more chips (U5 and U11) are partly covered in glue, and I haven't identified them yet.

An FPGA wired to a USB chip capable of FIFO mode was a strong hint that the USB port carries more than diagnostics. NOPTIC's installation manual for the NV3 system confirmed it: it describes the USB connection as a digital video output for a computer. I couldn't find the original viewing software anywhere, so I'd have to write my own.

## Two bytes in ten seconds

Plugged into a Mac, the ECU shows up with FTDI's vendor ID but a custom product ID and custom names:

| | |
|---|---|
| VID:PID | `0403:7DE0` (a stock FT232H is `0403:6014`) |
| Manufacturer / Product | JSX / NOPTIC Spotlight System |
| Interface | vendor-specific, bulk IN `0x81`, bulk OUT `0x02` |

It isn't a webcam (UVC) device, and because of the custom product ID, the standard FTDI drivers ignore it. That's fine, because PyUSB and libusb can talk to it directly. (The first obstacle was actually Python: Homebrew's Python refuses `pip install` outside a virtual environment, and my shell kept picking the wrong interpreter. Calling `./.venv/bin/python` explicitly fixed it.)

The first experiment only listened. Ten seconds of reading the bulk IN endpoint returned 628 transfers totalling 1,258 bytes. The arithmetic gave it away: FTDI chips start every USB packet with a 2-byte modem-status header, and 628 × 2 = 1,256. Every byte except two (`00 00`) was a status header. The transfers arrived every 15.9 ms, matching FTDI's default 16 ms latency timer, which fires even when there's nothing to send.

So the USB link worked, but no video was coming through. There were three likely explanations:

1. The FT232H needed switching into synchronous FIFO mode.
2. The FPGA needed a proprietary "start video" command.
3. Both.

The first was the cheapest to test, and it only needs standard FTDI requests, nothing NOPTIC-specific:

```python
dev.ctrl_transfer(0x40, 0x0B, 0x0000, 1)  # SET_BITMODE: reset
dev.ctrl_transfer(0x40, 0x0B, 0x40FF, 1)  # SET_BITMODE: synchronous FIFO
dev.ctrl_transfer(0x40, 0x09, 2, 1)       # latency timer: 2 ms
```

These settings don't persist: nothing is written to the chip's EEPROM, and a power cycle undoes them. The next ten-second capture returned **102 MB**, about **10.2 MB/s**. The first bytes after the status header were `23 23 23 … 4a 4a 4c 47 4b 43…`, small numbers that rise and fall gently, the way neighbouring pixels in an image do.

## A red herring, then a picture

10.2 MB/s is suspiciously close to 720×480 8-bit video at 30 fps (10.37 MB/s), and this ECU also generates NTSC video, so the obvious guess was standard-definition frames. Rather than guess widths, I ran an autocorrelation on a 4 MB sample. It found the real structure: the data repeats very strongly every **510 bytes**. That turned out to be exactly what's left of a 512-byte USB packet after the 2-byte status header, because each packet carries one image row. Lay the stream out in 510-byte rows, and a thermal image appears.

The first image came out sliced. A black line ran a quarter of the way down, and everything above it belonged at the bottom:

![Left: decoding from the first byte of the capture. Right: the same data decoded from the frame sync.]({{ "/assets/before-after-sync.png" | relative_url }})

The capture had simply started partway through a frame. Skipping 63 rows, a number estimated from a screenshot, fixed it for that capture. But a magic number would break on the next one. The stream had to contain something that marks where a frame begins.

## The sync row

Averaging every row position across all 825 frames in the capture made it obvious:

![Mean brightness for each row position in the 256-row cycle; one position is zero.]({{ "/assets/row-profile.png" | relative_url }})

The stream repeats every **256 rows**, and one row in each cycle is **completely zero**. That held for all 825 frames, and no other row in 100 MB of data is ever all zero. That row is the frame sync. The row after it is blank as well, and the next 254 rows are the image. Each row has zero padding at both ends, and the image data is 323 pixels wide.

The decoder now finds that zero row on its own, then checks for it on every frame. If it ever goes missing, which could happen if a USB hiccup drops bytes, the decoder searches again and recovers within a couple of frames.

## The 78 fps camera that wasn't

The ECU is labelled 30 Hz, yet the stream carried about 78 frames per second. Comparing each frame with the one before shows why:

![Consecutive transmitted frames: most differences are exactly zero.]({{ "/assets/frame-repeats.png" | relative_url }})

Two out of three bars are exactly zero: the FPGA sends each sensor frame two or three times. That fits the SRAM on the board. The FPGA most likely keeps reading the stored frame out over USB as fast as the host accepts it, until the sensor delivers a new one. Frames that are actually new differ by a little sensor noise even when nothing in the scene moves. Of 824 transmitted frames, 300 were unique: **30 fps**, as labelled. The resend rate also changes with how fast the host reads, between 67 and 88 frames per second in my tests, while the unique rate stays at 30. The viewer drops the repeats.

## No temperatures

The pixels are 8-bit, and the ECU stretches each frame so its coldest point is 0 and its hottest is about 255. That's automatic gain, like a camera's auto-exposure, and there's no metadata in the padding to undo it. The picture shows hotter and colder, but not degrees. For a handheld viewer that's fine: warm things glow.

## Live

Here's the bench setup, in all its glory: a bench supply feeding 12 V to the bare ECU board through alligator clips, the camera head on its coax cable, and a mini-USB cable to the Mac.

![The bench: bench supply at 12.00 V and 0.289 A, the bare ECU board, the camera head, and a USB cable.]({{ "/assets/bench.jpg" | relative_url }})

The supply also answers a battery-sizing question: the ECU and camera together draw **0.289 A at 12 V, about 3.4 W**, while streaming video.

The viewer is a small Python package: USB transport, a streaming decoder, a capture thread, and a renderer with four palettes:

![White-hot, black-hot, ironbow and rainbow palettes.]({{ "/assets/palettes.jpg" | relative_url }})

On the Mac it locks onto the stream on the first frame and shows 30 fps with no sync errors. The decoder runs about 170 times faster than the data arrives, so a Raspberry Pi should have plenty of headroom.

![Live view in white-hot: a hand waving in front of the camera, then a pan across a desk. Warm things are bright.]({{ "/assets/live-viewer.gif" | relative_url }})

## Next

- The Pi 4 port: a touchscreen UI is written and runs in an 800×480 window on the Mac, but it hasn't touched a Pi yet.
- Power: a Ryobi 18 V battery feeding separate 12 V (ECU, about 3.4 W) and 5 V (Pi) supplies, with a low-voltage cutoff and a clean Pi shutdown.
- A 3D-printed pistol-grip enclosure.

Code and the full protocol notes: [github.com/burniejm/noptic](https://github.com/burniejm/noptic).
