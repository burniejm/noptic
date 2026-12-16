"""Fullscreen touchscreen UI for the handheld (pygame / SDL).

On the Pi it draws straight to the display through KMS/DRM, no desktop needed:
    SDL_VIDEODRIVER=kmsdrm python3 -m noptic.handheld --fullscreen
On the Mac it opens a window of the target screen size for development:
    python -m noptic.handheld --replay noptic_payload.bin

Touch: buttons on the right. Hold INFO for 2 s to quit.
Keys (development): p palette · z zoom · f flip · s snapshot · space record · i info · q/Esc quit
"""

import argparse
import os
import sys
import time

import cv2
import numpy as np

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

from .capture import CaptureWorker, add_source_args, make_source  # noqa: E402
from .geometry import DEFAULT as GEOMETRY  # noqa: E402
from .recording import Rate, Recorder  # noqa: E402
from .render import PALETTES, Renderer  # noqa: E402

ZOOMS = [1.0, 2.0, 4.0]
FLIPS = ["normal", "mirror", "upside down", "rotated 180"]  # (flip_h, flip_v) combinations
QUIT_HOLD_S = 2.0

BG = (12, 12, 14)
BTN = (38, 40, 46)
BTN_ACTIVE = (170, 30, 30)
FG = (235, 235, 235)
DIM = (140, 140, 150)
HUD = (0, 255, 0)


class Button:
    def __init__(self, key, rect):
        self.key, self.rect = key, pygame.Rect(rect)


class Handheld:
    def __init__(self, args):
        self.args = args
        self.renderer = Renderer()
        self.recorder = Recorder(args.out)
        self.worker = CaptureWorker(make_source(args))
        self.zoom_i = 0
        self.flip_i = 0
        self.show_info = False
        self.toast, self.toast_until = "", 0.0
        self.press_key, self.press_t = None, 0.0
        self.finger = None
        self.shown_seq = 0
        self.displayed = 0
        self.view_bgr = None
        self.rates = [Rate() for _ in range(3)]

    # layout

    def layout(self, w, h):
        aspect = GEOMETRY.width / GEOMETRY.height
        img_w = min(int(h * aspect), w - 150)
        img_w -= img_w % 2  # even sizes keep video codecs happy
        self.image_rect = pygame.Rect(0, 0, img_w, h)
        keys = ["palette", "zoom", "flip", "snap", "rec", "info"]
        panel_x, bh = img_w, h // len(keys)
        self.buttons = [Button(k, (panel_x + 4, i * bh + 4, w - panel_x - 8, bh - 8)) for i, k in enumerate(keys)]
        self.font = pygame.font.Font(None, max(24, bh * 2 // 5))
        self.small = pygame.font.Font(None, max(18, h // 20))
        self.big = pygame.font.Font(None, max(28, h // 12))

    def label(self, key):
        r = self.renderer
        return {
            "palette": ("PALETTE", PALETTES[r.palette]),
            "zoom": ("ZOOM", f"{ZOOMS[self.zoom_i]:.0f}x"),
            "flip": ("FLIP", FLIPS[self.flip_i]),
            "snap": ("SNAP", ""),
            "rec": ("STOP" if self.recorder.recording else "REC", "recording" if self.recorder.recording else ""),
            "info": ("INFO", "hold to quit"),
        }[key]

    # actions

    def act(self, key):
        r = self.renderer
        if key == "palette":
            r.palette = (r.palette + 1) % len(PALETTES)
        elif key == "zoom":
            self.zoom_i = (self.zoom_i + 1) % len(ZOOMS)
            r.zoom = ZOOMS[self.zoom_i]
        elif key == "flip":
            self.flip_i = (self.flip_i + 1) % len(FLIPS)
            r.flip_h, r.flip_v = bool(self.flip_i & 1), bool(self.flip_i & 2)
        elif key == "snap":
            snap = self.worker.snapshot()
            if snap.frame is not None and self.view_bgr is not None:
                path = self.recorder.snapshot(snap.frame.pixels, self.view_bgr)
                self.say(f"saved {path.name}")
            else:
                self.say("no image yet")
        elif key == "rec":
            was = self.recorder.recording
            path = self.recorder.toggle(self.image_rect.size)
            self.say(f"saved {path.name}" if was else "recording")
        elif key == "info":
            self.show_info = not self.show_info

    def say(self, text, seconds=2.0):
        self.toast, self.toast_until = text, time.monotonic() + seconds

    # drawing

    def draw(self, screen):
        snap = self.worker.snapshot()
        if snap.frame is not None and snap.seq != self.shown_seq:
            self.shown_seq = snap.seq
            self.view_bgr = self.renderer.render(snap.frame.pixels, self.image_rect.size)
            self.recorder.write(self.view_bgr)
            self.displayed += 1

        screen.fill(BG)
        if self.view_bgr is not None:
            rgb = cv2.cvtColor(self.view_bgr, cv2.COLOR_BGR2RGB)
            screen.blit(pygame.image.frombuffer(rgb.tobytes(), self.image_rect.size, "RGB"), self.image_rect)
        if snap.frame is None or not snap.locked:
            self.center_text(screen, "Waiting for camera" if snap.frame is None else "Signal lost",
                             snap.error or snap.status)

        for b in self.buttons:
            active = (b.key == "rec" and self.recorder.recording) or (b.key == self.press_key)
            pygame.draw.rect(screen, BTN_ACTIVE if active else BTN, b.rect, border_radius=10)
            title, sub = self.label(b.key)
            t = self.font.render(title, True, FG)
            cy = b.rect.centery - (t.get_height() // 3 if sub else 0)
            screen.blit(t, t.get_rect(center=(b.rect.centerx, cy)))
            if sub:
                s = self.small.render(sub, True, DIM)
                screen.blit(s, s.get_rect(center=(b.rect.centerx, cy + t.get_height() * 0.8)))

        if self.show_info:
            mb, uq, sh = self.rates
            lines = [
                f"{snap.status}  {'LOCKED' if snap.locked else 'SEARCHING'}",
                f"USB {mb.update(snap.bytes_in) / 1e6:.1f} MB/s",
                f"sensor {uq.update(snap.unique):.1f} fps  shown {sh.update(self.displayed):.1f} fps",
                f"sync lost {snap.sync_lost}  reconnects {snap.reconnects}",
                f"timeouts {snap.timeouts}",
            ]
            for i, line in enumerate(lines):
                screen.blit(self.small.render(line, True, HUD), (8, 8 + i * self.small.get_linesize()))

        if self.recorder.recording and int(time.monotonic() * 2) % 2:
            pygame.draw.circle(screen, (230, 0, 0), (self.image_rect.right - 20, 20), 9)

        if time.monotonic() < self.toast_until:
            t = self.font.render(self.toast, True, FG)
            box = t.get_rect(midbottom=(self.image_rect.centerx, self.image_rect.bottom - 12)).inflate(20, 10)
            pygame.draw.rect(screen, (0, 0, 0), box, border_radius=8)
            screen.blit(t, t.get_rect(center=box.center))

    def center_text(self, screen, title, detail):
        t = self.big.render(title, True, FG)
        screen.blit(t, t.get_rect(center=(self.image_rect.centerx, self.image_rect.centery - 20)))
        if detail:
            d = self.small.render(detail[:70], True, DIM)
            screen.blit(d, d.get_rect(center=(self.image_rect.centerx, self.image_rect.centery + 20)))

    # input

    def button_at(self, pos):
        return next((b.key for b in self.buttons if b.rect.collidepoint(pos)), None)

    def handle(self, ev) -> bool:
        """Returns False to quit."""
        if self.args.debug_input and ev.type != pygame.VIDEOEXPOSE:
            print(pygame.event.event_name(ev.type), ev.dict, flush=True)
        if ev.type == pygame.QUIT:
            return False
        # Touch arrives as FINGER* events with 0..1 coordinates. SDL may also synthesize mouse
        # events from them (ev.touch is True) but doesn't reliably under kmsdrm, so use the
        # finger events and ignore the synthesized ones to avoid double taps.
        if ev.type in (pygame.FINGERDOWN, pygame.FINGERUP):
            down = ev.type == pygame.FINGERDOWN
            if not down and ev.finger_id != self.finger:
                return True  # a lift from a finger other than the latest press
            self.finger = ev.finger_id if down else None
            w, h = self.screen_size
            pos = (int(ev.x * w), int(ev.y * h))
        elif ev.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP) and ev.button == 1:
            if getattr(ev, "touch", False):
                return True
            pos, down = ev.pos, ev.type == pygame.MOUSEBUTTONDOWN
        else:
            pos = None
        if pos is not None:
            if down:
                self.press_key, self.press_t = self.button_at(pos), time.monotonic()
            else:
                key, self.press_key = self.press_key, None
                if key and key == self.button_at(pos):
                    self.act(key)
            return True
        if ev.type == pygame.KEYDOWN:
            if ev.key in (pygame.K_q, pygame.K_ESCAPE):
                return False
            k = {pygame.K_p: "palette", pygame.K_z: "zoom", pygame.K_f: "flip", pygame.K_s: "snap",
                 pygame.K_SPACE: "rec", pygame.K_i: "info"}.get(ev.key)
            if k:
                self.act(k)
        return True

    def run(self):
        pygame.init()
        w, h = (int(v) for v in self.args.size.lower().split("x"))
        flags = pygame.FULLSCREEN if self.args.fullscreen else 0
        screen = pygame.display.set_mode((0, 0) if self.args.fullscreen else (w, h), flags)
        pygame.display.set_caption("NOPTIC")
        if self.args.fullscreen:
            pygame.mouse.set_visible(False)
        self.screen_size = screen.get_size()
        self.layout(*self.screen_size)
        self.worker.start()
        clock = pygame.time.Clock()
        start = time.monotonic()
        try:
            while True:
                if not all(self.handle(ev) for ev in pygame.event.get()):
                    break
                if self.press_key == "info" and time.monotonic() - self.press_t > QUIT_HOLD_S:
                    break
                self.draw(screen)
                pygame.display.flip()
                clock.tick(60)
                if self.args.exit_after and time.monotonic() - start > self.args.exit_after:
                    if self.args.screenshot:
                        pygame.image.save(screen, self.args.screenshot)
                    break
        except KeyboardInterrupt:
            pass
        finally:
            self.recorder.stop()
            self.worker.stop()
            self.worker.join(timeout=2.0)
            pygame.quit()
            s = self.worker.snapshot()
            print(f"frames {s.frames} unique {s.unique} shown {self.displayed} sync-lost {s.sync_lost} "
                  f"reconnects {s.reconnects}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="NOPTIC handheld touchscreen UI")
    add_source_args(ap)
    ap.add_argument("--size", default="800x480", help="window size WxH when not fullscreen")
    ap.add_argument("--fullscreen", action="store_true", help="use the whole display (Pi)")
    ap.add_argument("--out", default=os.environ.get("NOPTIC_OUT", "captures"),
                    help="folder for snapshots and recordings")
    ap.add_argument("--debug-input", action="store_true", help="print every input event SDL delivers")
    ap.add_argument("--exit-after", type=float, help=argparse.SUPPRESS)  # testing
    ap.add_argument("--screenshot", help=argparse.SUPPRESS)              # testing, with --exit-after
    Handheld(ap.parse_args(argv)).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
