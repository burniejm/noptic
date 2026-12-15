import random
from pathlib import Path

import numpy as np
import pytest

from noptic.decoder import StreamDecoder, strip_ftdi_status
from noptic.geometry import DEFAULT as G

ROOT = Path(__file__).resolve().parent.parent


def make_frame(seed: int) -> bytes:
    """Synthetic frame with the observed layout: sync row, header row, 254 image rows."""
    rng = np.random.default_rng(seed)
    f = np.zeros((G.rows_per_frame, G.stride), np.uint8)
    img = rng.integers(1, 256, (G.image_rows, G.content_x[1] - G.content_x[0]), dtype=np.uint8)
    f[2:, G.content_x[0] : G.content_x[1]] = img
    # byte 342 of row n repeats byte 18 of row n+1
    f[1:-1, G.content_x[1] - 1] = f[2:, G.content_x[0]]
    return f.tobytes()


def expected_pixels(frame: bytes) -> np.ndarray:
    f = np.frombuffer(frame, np.uint8).reshape(G.rows_per_frame, G.stride)
    return f[2:, G.crop_x[0] : G.crop_x[1]]


def stream(n, repeat=1, lead=12345):
    frames = [make_frame(i) for i in range(n)]
    junk = np.random.default_rng(99).integers(1, 256, lead, dtype=np.uint8).tobytes()
    return junk + b"".join(f for f in frames for _ in range(repeat)), frames


def packetize(payload: bytes, status=b"\x32\x60") -> bytes:
    return b"".join(status + payload[i : i + 510] for i in range(0, len(payload), 510))


def decode_chunks(data: bytes, sizes):
    d = StreamDecoder()
    out, i = [], 0
    while i < len(data):
        n = next(sizes)
        out += d.feed(data[i : i + n])
        i += n
    return d, out


def test_strip_full_short_and_status_only_packets():
    body = bytes(range(256)) * 4
    # A short packet always ends a USB bulk transfer, so it can only be last.
    transfer = b"\x01\x02" + body[:510] + b"\x01\x02" + body[510:600]
    assert strip_ftdi_status(transfer) == body[:600]
    assert strip_ftdi_status(b"\x01\x02" + body[:510] + b"\x01\x02") == body[:510]
    assert strip_ftdi_status(b"\x01\x02") == b""


@pytest.mark.parametrize("chunk", [1, 7, 510, 512, 16320, 65536, "random"])
def test_arbitrary_chunk_boundaries(chunk):
    data, frames = stream(6)
    rnd = random.Random(chunk if chunk != "random" else 0)
    sizes = iter(lambda: rnd.randint(1, 40000) if chunk == "random" else chunk, None)
    d, out = decode_chunks(data, sizes)
    # the last frame needs the following sync row before it is emitted
    assert len(out) == len(frames) - 1
    for fr, src in zip(out, frames):
        np.testing.assert_array_equal(fr.pixels, expected_pixels(src))
    assert d.stats.sync_acquired == 1 and d.stats.sync_lost == 0


def test_repeated_frames_marked_not_unique():
    data, _ = stream(4, repeat=3)
    d, out = decode_chunks(data, iter(lambda: 9000, None))
    assert [f.unique for f in out] == [True, False, False] * 3 + [True, False]


def test_recovers_from_dropped_bytes_midstream():
    data, frames = stream(8)
    cut = len(data) // 2
    damaged = data[:cut] + data[cut + 777 :]  # lose part of a frame, shifting alignment
    d, out = decode_chunks(damaged, iter(lambda: 4096, None))
    assert d.stats.sync_lost >= 1 and d.stats.sync_acquired == 2
    got = {fr.pixels.tobytes() for fr in out}
    # every frame not touched by the cut (and not the final one) is still delivered intact
    intact = [f for i, f in enumerate(frames[:-1]) if not (i == 3)]
    for f in intact:
        assert expected_pixels(f).tobytes() in got


@pytest.mark.parametrize("lost", [1, 5, 20, 41])
def test_small_byte_loss_never_yields_shifted_frames(lost):
    # A loss shorter than the zero run around the sync row used to pass the sync check,
    # leaving the decoder "locked" at the wrong column phase: every later frame came out
    # shifted sideways with a black strip of padding on one edge.
    data, frames = stream(8)
    cut = 12345 + 3 * G.frame_bytes + 100_000  # inside frame 3
    damaged = data[:cut] + data[cut + lost :]
    d, out = decode_chunks(damaged, iter(lambda: 4096, None))
    valid = {expected_pixels(f).tobytes() for f in frames}
    assert all(fr.pixels.tobytes() in valid for fr in out)
    got = {fr.pixels.tobytes() for fr in out}
    for f in frames[4:-1]:
        assert expected_pixels(f).tobytes() in got


def test_no_sync_keeps_buffer_bounded():
    d = StreamDecoder()
    junk = np.random.default_rng(1).integers(1, 256, 2_000_000, dtype=np.uint8).tobytes()
    for i in range(0, len(junk), 65536):
        assert d.feed(junk[i : i + 65536]) == []
        assert len(d._buf) <= G.frame_bytes * 2
    assert not d.locked


def test_packetized_through_ftdi_stripping():
    data, frames = stream(5)
    raw = packetize(data)
    d = StreamDecoder()
    out = []
    for i in range(0, len(raw), 16384):  # transfers are whole packets
        out += d.feed(strip_ftdi_status(raw[i : i + 16384]))
    assert len(out) == 4 and d.stats.sync_lost == 0


@pytest.mark.skipif(not (ROOT / "noptic_payload.bin").exists(), reason="capture not present")
def test_regression_real_capture():
    data = (ROOT / "noptic_payload.bin").read_bytes()
    d, out = decode_chunks(data, iter(lambda: 65280, None))
    assert d.stats.sync_lost == 0 and d.stats.sync_acquired == 1
    assert len(out) == 824 and d.stats.unique == 300
    assert out[0].pixels.shape == (254, 323)


@pytest.mark.skipif(not (ROOT / "noptic_raw.bin").exists(), reason="capture not present")
def test_raw_capture_matches_payload():
    raw = (ROOT / "noptic_raw.bin").read_bytes()
    payload = (ROOT / "noptic_payload.bin").read_bytes()
    assert strip_ftdi_status(raw[: 512 * 1000]) == payload[: 510 * 1000]
