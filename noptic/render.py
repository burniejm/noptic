"""Display transforms. Input is a raw uint8 frame, which is never modified."""

import cv2
import numpy as np


def _ironbow_lut() -> np.ndarray:
    # Black -> blue/purple -> red -> orange -> yellow -> white, as BGR.
    stops = [(0, (0, 0, 0)), (40, (110, 0, 30)), (90, (150, 0, 140)), (140, (40, 20, 220)),
             (190, (0, 120, 255)), (230, (60, 220, 255)), (255, (255, 255, 255))]
    lut = np.zeros((256, 3), np.uint8)
    for (x0, c0), (x1, c1) in zip(stops, stops[1:]):
        t = np.linspace(0, 1, x1 - x0 + 1)[:, None]
        lut[x0 : x1 + 1] = (np.array(c0) * (1 - t) + np.array(c1) * t).astype(np.uint8)
    return lut


PALETTES = ["white-hot", "black-hot", "ironbow", "rainbow"]
_IRONBOW = _ironbow_lut()


class Renderer:
    def __init__(self):
        self.palette = 0
        self.auto_contrast = True
        self.smoothing = 0.9      # EMA weight on previous contrast limits (0 = none)
        self.zoom = 1.0           # digital zoom about the centre
        self.flip_h = False
        self.flip_v = False
        self.rotate = 0           # quarter turns clockwise
        self._lo = None
        self._hi = None

    def render(self, raw: np.ndarray, out_size) -> np.ndarray:
        """Raw uint8 [h, w] -> BGR image of out_size (w, h)."""
        img = raw
        if self.auto_contrast:
            lo, hi = np.percentile(raw, (1, 99))
            if self._lo is None:
                self._lo, self._hi = lo, hi
            else:
                k = self.smoothing
                self._lo = k * self._lo + (1 - k) * lo
                self._hi = k * self._hi + (1 - k) * hi
            span = max(self._hi - self._lo, 4.0)
            lut = np.clip((np.arange(256) - self._lo) * 255.0 / span, 0, 255).astype(np.uint8)
            img = lut[img]

        if self.zoom > 1.0:
            h, w = img.shape
            ch, cw = int(h / self.zoom), int(w / self.zoom)
            y0, x0 = (h - ch) // 2, (w - cw) // 2
            img = img[y0 : y0 + ch, x0 : x0 + cw]
        if self.flip_h:
            img = img[:, ::-1]
        if self.flip_v:
            img = img[::-1]
        if self.rotate:
            img = np.rot90(img, -self.rotate)

        name = PALETTES[self.palette]
        if name == "white-hot":
            bgr = cv2.cvtColor(np.ascontiguousarray(img), cv2.COLOR_GRAY2BGR)
        elif name == "black-hot":
            bgr = cv2.cvtColor(np.ascontiguousarray(255 - img), cv2.COLOR_GRAY2BGR)
        elif name == "ironbow":
            bgr = _IRONBOW[img]
        else:
            bgr = cv2.applyColorMap(np.ascontiguousarray(img), cv2.COLORMAP_TURBO)

        return fit(bgr, out_size)

    def render_blank(self, out_size) -> np.ndarray:
        return np.zeros((out_size[1], out_size[0], 3), np.uint8)

    @property
    def palette_name(self):
        return PALETTES[self.palette]


def fit(img: np.ndarray, out_size) -> np.ndarray:
    """Scale preserving aspect ratio and letterbox into out_size (w, h)."""
    ow, oh = out_size
    h, w = img.shape[:2]
    s = min(ow / w, oh / h)
    nw, nh = max(1, int(w * s)), max(1, int(h * s))
    scaled = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
    if (nw, nh) == (ow, oh):
        return scaled
    canvas = np.zeros((oh, ow, 3), np.uint8)
    y, x = (oh - nh) // 2, (ow - nw) // 2
    canvas[y : y + nh, x : x + nw] = scaled
    return canvas
