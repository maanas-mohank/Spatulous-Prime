"""Color tracking: tap an object on the video, then follow it frame by frame.

How it works
------------
1. When you tap, a small patch around the tap is sampled. Its colorful pixels
   give the target's hue (color), plus how saturated and bright it must be.
   Grey/white/black spots are rejected: they have no reliable color.
2. Every frame is shrunk to 320x240 and each pixel is tested: is its hue close
   to the target's, and is it colorful and bright enough? That gives a mask.
3. The mask is cleaned up and split into blobs. The best blob is the biggest
   one, with a bonus for being near where the target was last seen (so the
   tracker doesn't jump to another block of a similar color).

Output (all positions normalised so they don't depend on the resolution):
    cx    -1 (left edge) .. +1 (right edge)   -> steering
    area  0..1 fraction of the frame           -> rough distance
"""

import logging
import math
import threading
import time

import cv2
import numpy as np

from robot import config

log = logging.getLogger(__name__)

PROC_W, PROC_H = 320, 240
_OPEN = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
_CLOSE = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))


def _prepare(frame):
    small = cv2.resize(frame, (PROC_W, PROC_H), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (5, 5), 0)
    return cv2.cvtColor(small, cv2.COLOR_BGR2HSV)


def _hue_distance(hues, center):
    """Distance on the hue circle (OpenCV hue runs 0..179 and wraps: red is at both ends)."""
    d = np.abs(hues.astype(np.int16) - int(center))
    return np.minimum(d, 180 - d)


class ColorTarget:
    def __init__(self, hue, tol, s_min, v_min, rgb):
        self.hue, self.tol, self.s_min, self.v_min = hue, tol, s_min, v_min
        self.rgb = rgb

    def mask(self, hsv):
        h, s, v = cv2.split(hsv)
        ok = (_hue_distance(h, self.hue) <= self.tol) & (s >= self.s_min) & (v >= self.v_min)
        return ok.astype(np.uint8) * 255

    def hex(self):
        return "#%02x%02x%02x" % self.rgb

    def describe(self):
        return f"hue {self.hue} +/-{self.tol}, sat>={self.s_min}, bright>={self.v_min}"


def learn_target(frame, x, y):
    """Build a ColorTarget from a tap at normalised (x, y). Returns (target, message)."""
    hsv = _prepare(frame)
    px, py = int(x * (PROC_W - 1)), int(y * (PROC_H - 1))
    r = config.TRACK_PATCH_RADIUS
    patch = hsv[max(0, py - r):py + r + 1, max(0, px - r):px + r + 1].reshape(-1, 3)
    if patch.size == 0:
        return None, "Tap inside the video."

    colorful = patch[(patch[:, 1] >= config.TRACK_MIN_SAT) & (patch[:, 2] >= config.TRACK_MIN_VAL)]
    if len(colorful) < 0.4 * len(patch):
        return None, "That spot isn't colorful enough (grey, white or dark). Tap right on the block."

    # Average hue on the circle, so red (near 0 and near 179) averages correctly.
    angles = colorful[:, 0].astype(np.float64) * (2 * math.pi / 180)
    mean = math.atan2(np.sin(angles).mean(), np.cos(angles).mean())
    hue = int(round((mean * 180 / (2 * math.pi)) % 180)) % 180

    spread = float(np.percentile(_hue_distance(colorful[:, 0], hue), 90))
    tol = int(np.clip(spread + config.TRACK_HUE_MARGIN, 8, 22))
    s_med, v_med = float(np.median(colorful[:, 1])), float(np.median(colorful[:, 2]))
    s_min = int(max(config.TRACK_MIN_SAT * 0.85, s_med * 0.45))
    v_min = int(max(config.TRACK_MIN_VAL * 0.8, v_med * 0.35))

    bgr = cv2.cvtColor(np.uint8([[[hue, int(s_med), int(v_med)]]]), cv2.COLOR_HSV2BGR)[0, 0]
    target = ColorTarget(hue, tol, s_min, v_min, (int(bgr[2]), int(bgr[1]), int(bgr[0])))

    coverage = cv2.countNonZero(target.mask(hsv)) / (PROC_W * PROC_H)
    msg = "Locked on."
    if coverage > 0.35:
        msg = "Locked on, but a lot of the picture is this color, so it may get confused."
    log.info("New target: %s (%.0f%% of frame matches)", target.describe(), coverage * 100)
    return target, msg


class Tracker:
    def __init__(self, camera):
        self.camera = camera
        self.target = None
        self._lock = threading.Lock()
        self._running = False
        self._thread = None
        self._last_pos = None      # (x, y) normalised 0..1, for blob choice
        self._last_seen = 0.0
        self._mask_jpeg = None
        self.fps = 0.0
        self.result = self._empty()

    # -- control ---------------------------------------------------------
    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="tracker", daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)

    def select(self, x, y):
        frame = self.camera.latest_frame()
        if frame is None or not self.camera.online:
            return False, "No camera image yet."
        target, msg = learn_target(frame, x, y)
        if target is None:
            return False, msg
        with self._lock:
            self.target = target
            self._last_pos = (x, y)
            self._last_seen = time.monotonic()
        return True, msg

    def clear(self):
        with self._lock:
            self.target = None
            self._last_pos = None
            self.result = self._empty()
            self._mask_jpeg = None

    def latest_mask_jpeg(self):
        return self._mask_jpeg

    def snapshot(self):
        r = dict(self.result)
        r["fps"] = round(self.fps, 1)
        r["lost_for"] = round(time.monotonic() - self._last_seen, 1) if r["active"] else None
        return r

    # -- processing ------------------------------------------------------
    @staticmethod
    def _empty():
        return {"active": False, "found": False, "cx": 0.0, "cy": 0.0, "area": 0.0,
                "box": None, "color": None, "updated": 0.0}

    def process(self, frame, target):
        hsv = _prepare(frame)
        mask = target.mask(hsv)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, _OPEN)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, _CLOSE)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        min_area = config.TRACK_MIN_AREA * PROC_W * PROC_H
        recent = self._last_pos is not None and time.monotonic() - self._last_seen < 1.0
        best, best_score = None, 0.0
        for c in contours:
            area = cv2.contourArea(c)
            if area < min_area:
                continue
            x, y, w, h = cv2.boundingRect(c)
            score = area
            if recent:  # prefer blobs near the last known position
                bx, by = (x + w / 2) / PROC_W, (y + h / 2) / PROC_H
                score = area / (1 + 4 * math.hypot(bx - self._last_pos[0], by - self._last_pos[1]))
            if score > best_score:
                best, best_score = (c, area, x, y, w, h), score

        result = self._empty()
        result.update(active=True, color=target.hex(), updated=time.monotonic())
        if best is not None:
            c, area, x, y, w, h = best
            m = cv2.moments(c)
            mx, my = m["m10"] / m["m00"], m["m01"] / m["m00"]
            prev = self.result if self.result["found"] else None
            cx, ar = mx / PROC_W * 2 - 1, area / (PROC_W * PROC_H)
            if prev:  # light smoothing so steering isn't twitchy
                cx = 0.6 * cx + 0.4 * prev["cx"]
                ar = 0.6 * ar + 0.4 * prev["area"]
            result.update(found=True, cx=round(cx, 3), cy=round(my / PROC_H * 2 - 1, 3),
                          area=round(ar, 4),
                          box=[round(x / PROC_W, 3), round(y / PROC_H, 3),
                               round(w / PROC_W, 3), round(h / PROC_H, 3)])
            self._last_pos = ((x + w / 2) / PROC_W, (y + h / 2) / PROC_H)
            self._last_seen = time.monotonic()
        return result, mask

    def _loop(self):
        last_id, frames, t0 = -1, 0, time.monotonic()
        while self._running:
            target = self.target
            if target is None or self.camera.frame_id == last_id:
                time.sleep(0.01 if target else 0.1)
                continue
            last_id = self.camera.frame_id
            frame = self.camera.latest_frame()
            if frame is None:
                continue
            try:
                result, mask = self.process(frame, target)
            except Exception:
                log.exception("Tracker error")
                time.sleep(0.2)
                continue
            with self._lock:
                if self.target is target:  # not cleared/replaced meanwhile
                    self.result = result
                    ok, buf = cv2.imencode(".jpg", mask, [cv2.IMWRITE_JPEG_QUALITY, 60])
                    if ok:
                        self._mask_jpeg = buf.tobytes()
            frames += 1
            if time.monotonic() - t0 >= 1.0:
                self.fps = frames / (time.monotonic() - t0)
                frames, t0 = 0, time.monotonic()
