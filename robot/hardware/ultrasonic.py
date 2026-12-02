"""HC-SR04 ultrasonic distance sensor.

Echo timing uses lgpio edge alerts, which are timestamped by the kernel, so
readings stay accurate even when Python is busy.

WIRING: ECHO outputs 5V. Connect it through a voltage divider
(ECHO -> 1k -> GPIO25, GPIO25 -> 2k -> GND) or you can damage the Pi.
"""

import math
import threading
import time

from robot import config
from robot.hardware import gpio

SPEED_OF_SOUND_CM_PER_S = 34300


class Ultrasonic:
    def __init__(self):
        self._h = gpio.chip()
        self.simulated = self._h is None
        self._rise = None
        self._fall = None
        self._done = threading.Event()
        self._cb = None
        self._last_ping = 0.0
        if not self.simulated:
            lg = gpio.lgpio
            lg.gpio_claim_output(self._h, config.TRIG_PIN, 0)
            lg.gpio_claim_alert(self._h, config.ECHO_PIN, lg.BOTH_EDGES)
            self._cb = lg.callback(self._h, config.ECHO_PIN, lg.BOTH_EDGES, self._edge)

    def _edge(self, chip, pin, level, tick_ns):
        if level == 1:
            self._rise = tick_ns
        elif level == 0 and self._rise is not None:
            self._fall = tick_ns
            self._done.set()

    def measure(self, angle=90):
        """One reading in cm. Returns RANGE_MAX_CM when nothing is in range.

        `angle` is only used by the simulator to fake a room.
        """
        # HC-SR04 needs ~60 ms between pings or old echoes confuse it.
        wait = 0.06 - (time.monotonic() - self._last_ping)
        if wait > 0:
            time.sleep(wait)
        self._last_ping = time.monotonic()

        if self.simulated:
            return _fake_room(angle)

        self._rise = self._fall = None
        self._done.clear()
        gpio.lgpio.gpio_trigger(self._h, config.TRIG_PIN, 10, 1)  # 10 us pulse
        if not self._done.wait(0.04):  # 40 ms ~ 6.8 m round trip: no echo
            return float(config.RANGE_MAX_CM)
        seconds = (self._fall - self._rise) / 1e9
        cm = seconds * SPEED_OF_SOUND_CM_PER_S / 2
        if cm < 2:  # below the sensor's minimum: treat as touching
            cm = 2.0
        return min(cm, float(config.RANGE_MAX_CM))

    def close(self):
        if self._cb is not None:
            self._cb.cancel()
            self._cb = None


def _fake_room(angle):
    """Simulated readings: a wall that slowly moves closer and away."""
    t = time.monotonic()
    base = 110 + 90 * math.sin(t / 4)          # front distance 20..200 cm
    side = abs(angle - 90) / 90                 # 0 ahead, 1 at the sides
    return round(base + side * 80 + 10 * math.sin(angle / 20 + t), 1)


if __name__ == "__main__":
    # Quick check: python3 -m robot.hardware.ultrasonic  (Ctrl+C to stop)
    sensor = Ultrasonic()
    print("simulated" if sensor.simulated else "reading HC-SR04", "- move your hand in front of it")
    try:
        while True:
            print(f"{sensor.measure():6.1f} cm")
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        sensor.close()
