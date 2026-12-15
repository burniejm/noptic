"""Regenerate the blog figures in docs/assets/ from a payload capture.

    python -m tools.blog_figures [noptic_payload.bin]

Needs matplotlib (dev only, not used by the viewer).
"""

import sys
from pathlib import Path

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from noptic.decoder import StreamDecoder  # noqa: E402
from noptic.geometry import DEFAULT as G  # noqa: E402
from noptic.render import PALETTES, Renderer  # noqa: E402

OUT = Path("docs/assets")
SERIES = "#257de0"
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"


def style(ax, title, xlabel, ylabel):
    ax.set_title(title, loc="left", color=TEXT, fontsize=12, pad=10)
    ax.set_xlabel(xlabel, color=TEXT2)
    ax.set_ylabel(ylabel, color=TEXT2)
    ax.tick_params(colors=TEXT2, length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ax.spines.values():
        s.set_visible(False)


def stretch(img):
    lo, hi = np.percentile(img, (1, 99))
    return np.clip((img.astype(np.float32) - lo) * 255 / max(hi - lo, 1), 0, 255).astype(np.uint8)


def main(path="noptic_payload.bin"):
    OUT.mkdir(parents=True, exist_ok=True)
    data = np.fromfile(path, np.uint8)
    rows = data[: len(data) // G.stride * G.stride].reshape(-1, G.stride)

    # 1. Naive decode (start at byte 0) vs synced decode.
    naive = rows[: G.rows_per_frame, G.crop_x[0] : G.crop_x[1]]
    frames = StreamDecoder().feed(data[: G.frame_bytes * 3].tobytes())
    synced = frames[0].pixels
    pad = np.full((naive.shape[0], 12), 255, np.uint8)
    side = np.hstack([stretch(naive), pad, np.vstack([stretch(synced), np.zeros((2, synced.shape[1]), np.uint8)])])
    side = cv2.resize(side, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST)
    cv2.imwrite(str(OUT / "before-after-sync.png"), side)

    # 2. Mean brightness by row position within the 256-row cycle.
    n = len(rows) // G.rows_per_frame
    cyc = rows[: n * G.rows_per_frame].reshape(n, G.rows_per_frame, G.stride)[:, :, G.content_x[0] : G.content_x[1]]
    profile = cyc.mean(axis=(0, 2))
    sync_at = int(np.argmin(profile))
    fig, ax = plt.subplots(figsize=(8, 3.2), dpi=150)
    ax.plot(np.arange(G.rows_per_frame), profile, color=SERIES, linewidth=2)
    ax.annotate(f"row {sync_at}: all zero, every frame", xy=(sync_at, 0), xytext=(sync_at + 14, 10), va="center",
                color=TEXT, fontsize=10, arrowprops=dict(arrowstyle="-", color=TEXT2, linewidth=1))
    ax.set_xlim(0, G.rows_per_frame - 1)
    ax.set_ylim(bottom=0)
    style(ax, "Average brightness of each row in the 256-row cycle", "row position in the cycle (stream order)",
          "mean pixel value")
    fig.tight_layout()
    fig.savefig(OUT / "row-profile.png")
    plt.close(fig)

    # 3. Consecutive-frame differences: the repeats.
    dec = StreamDecoder()
    fr = dec.feed(data[: G.frame_bytes * 62].tobytes())[:60]
    diffs = [np.abs(b.pixels.astype(np.int16) - a.pixels).mean() for a, b in zip(fr, fr[1:])]
    fig, ax = plt.subplots(figsize=(8, 3.2), dpi=150)
    x = np.arange(1, len(diffs) + 1)
    ax.vlines(x, 0, diffs, color=SERIES, linewidth=2)
    ax.plot(x, diffs, "o", color=SERIES, markersize=6, markeredgecolor="white", markeredgewidth=1.5)
    style(ax, "Difference from the previous transmitted frame (dots on zero are exact repeats)",
          "transmitted frame number", "mean |change| per pixel")
    ax.set_ylim(-0.05, max(diffs) * 1.15)
    fig.tight_layout()
    fig.savefig(OUT / "frame-repeats.png")
    plt.close(fig)

    # 4. Palettes.
    r = Renderer()
    tiles = []
    for i, name in enumerate(PALETTES):
        r.palette, r._lo = i, None
        t = r.render(synced, (G.width * 2, G.height * 2))
        (tw, th), _ = cv2.getTextSize(name, cv2.FONT_HERSHEY_SIMPLEX, 0.8, 1)
        cv2.rectangle(t, (0, 0), (tw + 20, th + 20), (20, 20, 20), -1)
        cv2.putText(t, name, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 1, cv2.LINE_AA)
        tiles.append(t)
    cv2.imwrite(str(OUT / "palettes.jpg"), np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])]))
    print(f"figures written to {OUT}/ (sync row at cycle position {sync_at}, {sum(d == 0 for d in diffs)} repeats in 59)")


if __name__ == "__main__":
    main(*sys.argv[1:])
