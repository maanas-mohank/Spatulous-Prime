"""Ultrasonic sensor + servo, run in a background thread.

Modes:
    front  - sensor looks straight ahead (~15 readings/s). Best while driving.
    sweep  - servo sweeps back and forth, building a 180-degree distance map.
    aim    - sensor points where you tell it (for checking a direction).

Safety rule: whenever the robot is driving forward, the sensor looks ahead,
whatever the mode, so the collision guard always has fresh readings.
"""

import logging
import statistics
import threading
import time
from collections import deque

from robot import config
from robot.hardware.servo import SensorServo
from robot.hardware.ultrasonic import Ultrasonic

log = logging.getLogger(__name__)

FRONT_CONE_DEG = 20      # readings within +-20 deg of ahead count as "front"
FRONT_MAX_AGE = 0.6      # seconds; older front readings are ignored
SCAN_MAX_AGE = 10.0      # seconds; older sweep points are dropped
SERVO_REFRESH = 3.0      # re-assert the "ahead" position this often


class Ranger:
    MODES = ("front", "sweep", "aim")

    def __init__(self):
        self.sensor = Ultrasonic()
        self.servo = SensorServo()
        self.simulated = self.sensor.simulated
        self.mode = "front"
        self.aim_angle = 90.0
        self._lock = threading.Lock()
        self._front = deque(maxlen=3)   # (time, cm)
        self._scan = {}                 # angle -> (cm, time)
        self._forward_until = 0.0
        self._running = False
        self._thread = None

    # -- control ---------------------------------------------------------
    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="ranger", daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
        self.servo.close()
        self.sensor.close()

    def set_mode(self, mode, angle=None):
        if mode in self.MODES:
            self.mode = mode
        if angle is not None:
            self.aim_angle = max(0.0, min(180.0, float(angle)))

    def notify_forward(self):
        """Called on every forward drive command: keep the sensor looking ahead."""
        self._forward_until = time.monotonic() + 0.5

    # -- readings --------------------------------------------------------
    @property
    def front_cm(self):
        """Median of recent straight-ahead readings, or None if none are fresh."""
        now = time.monotonic()
        with self._lock:
            fresh = [cm for t, cm in self._front if now - t <= FRONT_MAX_AGE]
        return statistics.median(fresh) if fresh else None

    def snapshot(self):
        now = time.monotonic()
        with self._lock:
            scan = [[a, round(cm, 1)] for a, (cm, t) in sorted(self._scan.items())
                    if now - t <= SCAN_MAX_AGE]
        front = self.front_cm
        return {
            "mode": self.mode,
            "angle": self.servo.angle,
            "aim": self.aim_angle,
            "front_cm": None if front is None else round(front, 1),
            "scan": scan,
            "simulated": self.simulated,
        }

    # -- loop ------------------------------------------------------------
    def _sweep_angles(self):
        step = max(1, int(config.SWEEP_STEP_DEG))
        return list(range(int(config.SWEEP_MIN_DEG), int(config.SWEEP_MAX_DEG) + 1, step))

    def _loop(self):
        angles = self._sweep_angles()
        idx, direction = 0, 1
        last_refresh = 0.0
        while self._running:
            try:
                forward = time.monotonic() < self._forward_until
                if self.mode == "front" or forward:
                    target = 90.0
                elif self.mode == "aim":
                    target = self.aim_angle
                else:  # sweep: bounce between the ends
                    target = float(angles[idx])
                    if not 0 <= idx + direction < len(angles):
                        direction = -direction
                    idx += direction

                refresh = target == 90.0 and time.monotonic() - last_refresh > SERVO_REFRESH
                self.servo.move(target, refresh=refresh)
                if refresh:
                    last_refresh = time.monotonic()

                cm = self.sensor.measure(target)
                now = time.monotonic()
                with self._lock:
                    self._scan[int(round(target))] = (cm, now)
                    if abs(target - 90) <= FRONT_CONE_DEG:
                        self._front.append((now, cm))
            except Exception:
                log.exception("Ranger loop error")
                time.sleep(0.5)
