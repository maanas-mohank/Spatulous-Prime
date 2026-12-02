"""Background USB camera capture.

A thread keeps only the newest frame, so the stream (and, later, the object
tracker) never works on stale, buffered images. If the camera is missing, a
placeholder image is produced instead so the website still works.
"""

import logging
import math
import platform
import threading
import time

import cv2
import numpy as np

from robot import config

log = logging.getLogger(__name__)


class Camera:
    def __init__(self):
        self._lock = threading.Lock()
        self._frame = None
        self._jpeg = None
        self._running = False
        self._thread = None
        self._cap = None
        self.online = False
        self.fps = 0.0
        self.frame_id = 0  # increments with every new frame

    # -- lifecycle -------------------------------------------------------
    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="camera", daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
        if self._cap is not None:
            self._cap.release()

    # -- public ----------------------------------------------------------
    def latest_frame(self):
        """Newest BGR frame (numpy array) or None. Used by vision later."""
        with self._lock:
            return None if self._frame is None else self._frame.copy()

    def latest_jpeg(self):
        with self._lock:
            return self._jpeg

    # -- internals -------------------------------------------------------
    def _open(self):
        backend = cv2.CAP_V4L2 if platform.system() == "Linux" else cv2.CAP_ANY
        cap = cv2.VideoCapture(config.CAMERA_INDEX, backend)
        if not cap.isOpened():
            cap.release()
            return None
        # MJPG lets the camera send 640x480@30 over USB without choking.
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.CAMERA_WIDTH)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.CAMERA_HEIGHT)
        cap.set(cv2.CAP_PROP_FPS, config.CAMERA_FPS)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        log.info("Camera %d opened at %dx%d", config.CAMERA_INDEX,
                 int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                 int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        return cap

    def _placeholder(self):
        img = np.zeros((config.CAMERA_HEIGHT, config.CAMERA_WIDTH, 3), np.uint8)
        img[:] = (40, 30, 30)
        cv2.putText(img, "NO CAMERA", (config.CAMERA_WIDTH // 2 - 120, config.CAMERA_HEIGHT // 2),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.2, (80, 80, 255), 3)
        cv2.putText(img, time.strftime("%H:%M:%S"), (20, config.CAMERA_HEIGHT - 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (200, 200, 200), 2)
        return img

    def _publish(self, frame):
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, config.JPEG_QUALITY])
        if ok:
            with self._lock:
                self._frame = frame
                self._jpeg = buf.tobytes()
                self.frame_id += 1

    def _fake_scene(self):
        """Grey floor with colored blocks; the red one wanders and grows/shrinks."""
        w, h = config.CAMERA_WIDTH, config.CAMERA_HEIGHT
        t = time.monotonic()
        img = np.full((h, w, 3), 128, np.uint8)
        noise = np.random.randint(-12, 13, (h // 8, w // 8, 1), dtype=np.int16)
        img = np.clip(img + cv2.resize(noise, (w, h))[..., None], 0, 255).astype(np.uint8)
        size = int(50 + 30 * math.sin(t / 3))
        cx = int(w / 2 + w * 0.3 * math.sin(t / 2))
        cy = int(h * 0.6 + h * 0.1 * math.sin(t / 1.3))
        blocks = [
            ((cx, cy), size, (40, 40, 220)),           # red, moving
            ((110, 120), 40, (220, 90, 30)),           # blue
            ((520, 380), 45, (30, 210, 230)),          # yellow
            ((560, 110), 35, (40, 140, 245)),          # orange
        ]
        for (x, y), s, color in blocks:
            cv2.rectangle(img, (x - s // 2, y - s // 2), (x + s // 2, y + s // 2), color, -1)
        return img

    def _loop(self):
        next_retry = 0.0
        frames, t0 = 0, time.monotonic()
        if config.FAKE_CAMERA:
            log.info("Using a fake camera scene")
            while self._running:
                self.online = True
                self._publish(self._fake_scene())
                frames += 1
                if time.monotonic() - t0 >= 1.0:
                    self.fps = frames / (time.monotonic() - t0)
                    frames, t0 = 0, time.monotonic()
                time.sleep(1 / config.CAMERA_FPS)
            return
        while self._running:
            if self._cap is None and time.monotonic() >= next_retry:
                self._cap = self._open()
                if self._cap is None:
                    log.warning("Camera %d not found, retrying in 3 s", config.CAMERA_INDEX)
                    next_retry = time.monotonic() + 3

            if self._cap is None:
                self.online = False
                self._publish(self._placeholder())
                time.sleep(0.5)
                continue

            ok, frame = self._cap.read()
            if not ok:
                log.warning("Camera read failed; reopening")
                self._cap.release()
                self._cap = None
                continue

            self.online = True
            self._publish(frame)
            frames += 1
            elapsed = time.monotonic() - t0
            if elapsed >= 1.0:
                self.fps = frames / elapsed
                frames, t0 = 0, time.monotonic()
