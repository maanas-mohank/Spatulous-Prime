"""L298N drive control for a 4WD skid-steer chassis.

Each side's two motors are wired in parallel to one L298N channel, so the
robot is driven like a tank: a left speed and a right speed, each -1..1.
"""

import logging
import threading

from robot import config

log = logging.getLogger(__name__)


class _MockMotor:
    """Stands in for gpiozero.Motor when there is no GPIO (laptop testing)."""

    def __init__(self, name):
        self.name = name
        self.value = 0.0

    def forward(self, speed=1.0):
        self.value = speed

    def backward(self, speed=1.0):
        self.value = -speed

    def stop(self):
        self.value = 0.0

    def close(self):
        pass


def _make_motor(name, forward_pin, backward_pin, enable_pin):
    if config.MOCK:
        return _MockMotor(name)
    try:
        from gpiozero import Motor
    except Exception as exc:  # gpiozero/lgpio missing -> not on a Pi
        log.warning("gpiozero unavailable (%s); using mock motors", exc)
        config.MOCK = True
        return _MockMotor(name)

    motor = Motor(forward=forward_pin, backward=backward_pin,
                  enable=enable_pin, pwm=True)
    # With an enable pin, gpiozero PWMs the enable pin; otherwise the IN pins.
    for dev in (motor.enable_device, motor.forward_device, motor.backward_device):
        if dev is not None and hasattr(dev, "frequency"):
            try:
                dev.frequency = config.PWM_FREQUENCY
            except Exception:
                pass  # some pin factories don't allow changing it
    return motor


def _shape(value):
    """Clamp to -1..1, then map non-zero values into [MIN_DUTY, MAX_DUTY]."""
    value = max(-1.0, min(1.0, value))
    if abs(value) < 0.02:
        return 0.0
    duty = config.MIN_DUTY + (config.MAX_DUTY - config.MIN_DUTY) * abs(value)
    return duty if value > 0 else -duty


class DriveTrain:
    def __init__(self):
        self._lock = threading.Lock()
        channel_a = _make_motor("A", config.LEFT_IN1, config.LEFT_IN2, config.LEFT_ENA)
        channel_b = _make_motor("B", config.RIGHT_IN3, config.RIGHT_IN4, config.RIGHT_ENB)
        # SWAP_SIDES: the L298N's channel A drives the RIGHT wheels and B the LEFT.
        if config.SWAP_SIDES:
            self.left, self.right = channel_b, channel_a
        else:
            self.left, self.right = channel_a, channel_b
        self.left_value = 0.0
        self.right_value = 0.0
        self.stop()
        log.info("Drive train ready (%s)", "MOCK" if config.MOCK else "GPIO")

    @staticmethod
    def _apply(motor, value):
        if value > 0:
            motor.forward(value)
        elif value < 0:
            motor.backward(-value)
        else:
            motor.stop()

    def tank(self, left, right):
        """Set each side's speed, -1 (full reverse) .. 1 (full forward)."""
        self._set_duty(_shape(left), _shape(right))

    def _set_duty(self, left, right):
        """Apply final duty cycles (-1..1) to each side, after MIN_DUTY shaping."""
        # Turning in place (sides in opposite directions) drags a 4WD chassis
        # sideways and needs far more power than driving straight: boost it.
        if left * right < 0:
            biggest = max(abs(left), abs(right))
            if biggest < config.PIVOT_MIN_DUTY:
                boost = config.PIVOT_MIN_DUTY / biggest
                left, right = left * boost, right * boost
        left *= max(0.0, min(1.0, config.LEFT_TRIM))
        right *= max(0.0, min(1.0, config.RIGHT_TRIM))
        with self._lock:
            self._apply(self.left, -left if config.INVERT_LEFT else left)
            self._apply(self.right, -right if config.INVERT_RIGHT else right)
            self.left_value, self.right_value = left, right

    def arcade(self, throttle, turn, max_speed=1.0):
        """Joystick-style drive: throttle forward/back, turn right(+)/left(-)."""
        left = throttle + turn
        right = throttle - turn
        biggest = max(1.0, abs(left), abs(right))  # keep the ratio, don't clip
        max_speed = max(0.0, min(1.0, max_speed))
        left, right = left / biggest * max_speed, right / biggest * max_speed
        if config.TURN_STYLE == "arc" and turn and left * right <= 0:
            self._set_duty(*self._arc(throttle, turn, max(abs(left), abs(right))))
            return
        self.tank(left, right)

    @staticmethod
    def _arc(throttle, turn, magnitude):
        """Turn a spin (sides in opposite directions) into an arc: the outer
        side drives, the inner side follows slowly in the same direction.
        Returns final duties: the inner side deliberately skips MIN_DUTY, so
        ARC_INNER = 0.15 really means ~15% (a tight turn)."""
        direction = -1.0 if throttle < 0 else 1.0
        outer = direction * max(_shape(magnitude), config.ARC_OUTER_MIN)
        inner = outer * config.ARC_INNER
        # Turning right going forward: the left side is the outer side.
        return (outer, inner) if turn > 0 else (inner, outer)

    def stop(self):
        with self._lock:
            self.left.stop()
            self.right.stop()
            self.left_value = self.right_value = 0.0

    def close(self):
        self.stop()
        self.left.close()
        self.right.close()
