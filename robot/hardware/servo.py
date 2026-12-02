"""Hobby servo (SG90/MG90S) that points the ultrasonic sensor.

Pulses are switched off once the servo has reached its angle. That stops the
jitter/buzzing cheap servos make under software-timed PWM; an unloaded servo
holds its position fine without them.
"""

import time

from robot import config
from robot.hardware import gpio

SECONDS_PER_DEGREE = 0.003  # SG90 is ~0.0017 s/deg at 5V; leave margin
MIN_SETTLE = 0.06


class SensorServo:
    def __init__(self):
        self._h = gpio.chip()
        self.simulated = self._h is None
        self.angle = None
        if not self.simulated:
            gpio.lgpio.gpio_claim_output(self._h, config.SERVO_PIN, 0)

    def _pulse_us(self, angle):
        a = angle + config.SERVO_TRIM_DEG
        if config.SERVO_INVERT:
            a = 180 - a
        a = max(0.0, min(180.0, a))
        return int(config.SERVO_MIN_US + (config.SERVO_MAX_US - config.SERVO_MIN_US) * a / 180)

    def move(self, angle, refresh=False):
        """Point at `angle` (0 = right, 90 = ahead, 180 = left) and wait for it.

        refresh=True re-sends the current angle briefly, in case vibration
        from driving has nudged the unpowered servo.
        """
        angle = max(0.0, min(180.0, float(angle)))
        delta = 180 if self.angle is None else abs(angle - self.angle)
        if self.angle is not None and delta < 0.5 and not refresh:
            return
        settle = MIN_SETTLE + delta * SECONDS_PER_DEGREE
        if not self.simulated:
            gpio.lgpio.tx_servo(self._h, config.SERVO_PIN, self._pulse_us(angle), 50)
        time.sleep(settle)
        if not self.simulated:
            gpio.lgpio.tx_servo(self._h, config.SERVO_PIN, 0)  # stop pulses
        self.angle = angle

    def close(self):
        if not self.simulated:
            try:
                gpio.lgpio.tx_servo(self._h, config.SERVO_PIN, 0)
            except Exception:
                pass


if __name__ == "__main__":
    # Quick check: python3 -m robot.hardware.servo
    servo = SensorServo()
    for a in (90, 0, 180, 90):
        print("angle", a, "(0 = right, 90 = ahead, 180 = left)")
        servo.move(a)
        time.sleep(1)
    servo.close()
