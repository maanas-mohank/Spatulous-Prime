"""Follow mode: drive to the object the color tracker has locked on to.

States
------
    approach  target in view: steer to centre it, drive toward it, slow down
              as it gets bigger in the picture
    arrived   target fills FOLLOW_ARRIVE_AREA of the frame: stop
    lost      target just disappeared: turn toward where it was last seen
    search    still not found: turn in short steps, pausing to look
    off       not following (the reason says why it stopped)

The robot never drives on stale information: if the camera stops delivering
frames, follow mode switches off.
"""

import logging
import time

from robot import config

log = logging.getLogger(__name__)

LABELS = {
    "off": "Off",
    "approach": "Driving to target",
    "arrived": "Arrived",
    "lost": "Lost it, turning back",
    "search": "Searching",
}


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


class Follower:
    def __init__(self, tracker, camera, drive, guard=None):
        """`guard(throttle) -> throttle` optionally limits forward speed (obstacles)."""
        self.tracker = tracker
        self.camera = camera
        self.drive = drive
        self.guard = guard
        self.on = False
        self.state = "off"
        self.reason = ""
        self.speed = 0.5
        self.arrive = config.FOLLOW_ARRIVE_AREA
        self._last_seen = 0.0
        self._last_cx = 0.0
        self._started = 0.0

    # -- control ---------------------------------------------------------
    def configure(self, speed=None, arrive=None):
        if speed is not None:
            self.speed = _clamp(float(speed), 0.2, 1.0)
        if arrive is not None:
            self.arrive = _clamp(float(arrive), 0.005, 0.5)

    def start(self, speed=None, arrive=None):
        self.configure(speed, arrive)
        if not self.tracker.snapshot()["active"]:
            return False, "Tap a target on the video first."
        if not self.camera.online:
            return False, "No camera."
        self.on = True
        self.state = "search"
        self.reason = ""
        now = time.monotonic()
        self._started = now
        self._last_seen = now - config.FOLLOW_LOST_HOLD - config.FOLLOW_LOST_TURN  # search at once
        self._last_cx = 0.0
        log.info("Follow mode ON (speed %.2f, arrive at %.1f%%)", self.speed, self.arrive * 100)
        return True, "Following."

    def stop(self, reason="Stopped"):
        if self.on:
            log.info("Follow mode OFF: %s", reason)
        self.on = False
        self.state = "off"
        self.reason = reason
        self.drive.stop()

    def snapshot(self):
        return {
            "on": self.on,
            "state": self.state,
            "label": LABELS[self.state],
            "reason": self.reason,
            "speed": round(self.speed, 2),
            "arrive": round(self.arrive, 4),
        }

    # -- one control step (called ~15x per second) ------------------------
    def step(self):
        if not self.on:
            return
        now = time.monotonic()
        t = self.tracker.snapshot()
        if not t["active"]:
            return self.stop("Target cleared")
        if not self.camera.online or now - t.get("updated", 0.0) > 0.7:
            return self.stop("Camera stopped sending pictures")

        if t["found"]:
            self._last_seen = now
            self._last_cx = t["cx"]
            self._track(t["cx"], t["area"])
            return

        lost_for = now - self._last_seen
        if self.state == "arrived":
            # Very close objects can drop out of the bottom of the picture: stay put.
            self.drive.stop()
        elif lost_for < config.FOLLOW_LOST_HOLD:
            self.drive.stop()  # probably motion blur: wait a moment
        elif lost_for < config.FOLLOW_LOST_HOLD + config.FOLLOW_LOST_TURN:
            self.state = "lost"
            self._pivot(config.FOLLOW_SEARCH_TURN * (1 if self._last_cx >= 0 else -1))
        elif lost_for < config.FOLLOW_SEARCH_TIMEOUT:
            self.state = "search"
            period = config.FOLLOW_SEARCH_STEP + config.FOLLOW_SEARCH_PAUSE
            if (now - self._started) % period < config.FOLLOW_SEARCH_STEP:
                self._pivot(config.FOLLOW_SEARCH_TURN * (1 if self._last_cx >= 0 else -1),
                            pulsed=False)  # search has its own turn/pause rhythm
            else:
                self.drive.stop()
        else:
            self.stop("Couldn't find the target")

    def _track(self, cx, area):
        # Arrived, with hysteresis so it doesn't creep back and forth at the line.
        if area >= self.arrive or (self.state == "arrived" and area >= self.arrive * 0.75):
            self.state = "arrived"
            # Keep facing it if it slides sideways -- only when the robot can
            # turn on the spot (an arc turn would drive into the target).
            if config.TURN_STYLE == "pivot" and abs(cx) > 0.35:
                self._pivot(config.FOLLOW_MIN_PIVOT * (1 if cx > 0 else -1))
            else:
                self.drive.stop()
            return

        self.state = "approach"
        if abs(cx) > config.FOLLOW_PIVOT_CX:  # far off to the side: turn in place first
            self._pivot(_clamp(config.FOLLOW_TURN_GAIN * cx, -0.7, 0.7))
            return

        progress = area / self.arrive                 # 0 far away .. 1 arrived
        throttle = _clamp((1 - progress) * 2, 0.35, 1.0) * self.speed
        throttle *= 1 - 0.6 * abs(cx) / config.FOLLOW_PIVOT_CX  # slower while correcting
        if self.guard:
            throttle = self.guard(throttle)
        turn = _clamp(config.FOLLOW_TURN_GAIN * cx, -config.FOLLOW_MAX_TURN, config.FOLLOW_MAX_TURN)
        self.drive.arcade(throttle, turn, 1.0)

    def _pivot(self, turn, pulsed=True):
        """Sharp turn: a spin in place (TURN_STYLE "pivot") or a tight forward
        arc (TURN_STYLE "arc" -- the drive train converts it). Turns get lots of
        power, so by default they're done in short pulses with pauses, so the
        robot doesn't swing past the target before the camera catches up."""
        if pulsed:
            period = config.FOLLOW_PIVOT_ON + config.FOLLOW_PIVOT_OFF
            if time.monotonic() % period >= config.FOLLOW_PIVOT_ON:
                self.drive.stop()
                return
        if abs(turn) < config.FOLLOW_MIN_PIVOT:
            turn = config.FOLLOW_MIN_PIVOT * (1 if turn >= 0 else -1)
        self.drive.arcade(0.0, turn, 1.0)
