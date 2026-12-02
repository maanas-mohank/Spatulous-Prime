"""All tunable settings in one place. Pin numbers are BCM GPIO numbers."""

import os

# Set ROBOT_MOCK=1 to run without GPIO (e.g. on a laptop). Mock mode is also
# chosen automatically when gpiozero / lgpio cannot be loaded.
MOCK = os.environ.get("ROBOT_MOCK", "0") == "1"

# --- L298N motor driver (4WD: both left motors on OUT1/OUT2, both right on OUT3/OUT4)
LEFT_IN1 = 17   # L298N IN1
LEFT_IN2 = 27   # L298N IN2
RIGHT_IN3 = 22  # L298N IN3
RIGHT_IN4 = 23  # L298N IN4

# Enable pins for speed control. If you keep the ENA/ENB jumpers ON, set these
# to None: speed control still works because the IN pins are PWM'd instead.
LEFT_ENA = 12   # L298N ENA (remove the ENA jumper)
RIGHT_ENB = 13  # L298N ENB (remove the ENB jumper)

# Flip these if a side drives backwards when you push "forward".
INVERT_LEFT = False
INVERT_RIGHT = False

# Motors usually don't turn below some duty cycle. Any non-zero command is
# mapped into [MIN_DUTY, MAX_DUTY]. 4WD skid-steer needs more to turn in place.
MIN_DUTY = 0.35
MAX_DUTY = 1.0

# Speed trim: if one side is faster, scale it down so the robot drives straight.
# 1.0 = no change. Example: left faster than right -> LEFT_TRIM = 0.9.
LEFT_TRIM = 1.0
RIGHT_TRIM = 1.0
PWM_FREQUENCY = 1000  # Hz

# --- Safety
# Motors stop if no drive command arrives for this long (seconds).
COMMAND_TIMEOUT = 0.3

# --- Ultrasonic sensor (HC-SR04) on a 180-degree servo
# Off until the sensor is wired (with its voltage divider) and tested.
# Turn on here, or start with ROBOT_SENSOR=1.
SENSOR_ENABLED = os.environ.get("ROBOT_SENSOR", "0") == "1"
GPIO_CHIP = 0       # /dev/gpiochip0 on a Pi 4
TRIG_PIN = 24        # HC-SR04 TRIG (physical pin 18)
ECHO_PIN = 25        # HC-SR04 ECHO (physical pin 22) -- THROUGH A 1k/2k DIVIDER
RANGE_MAX_CM = 300   # readings beyond this (or no echo) count as "clear"

SERVO_PIN = 18       # servo signal (physical pin 12)
SERVO_MIN_US = 500   # pulse width at 0 degrees   (SG90: ~500)
SERVO_MAX_US = 2400  # pulse width at 180 degrees (SG90: ~2400)
SERVO_INVERT = False # set True if 0 degrees points LEFT instead of RIGHT
SERVO_TRIM_DEG = 0   # nudge if "straight ahead" (90) isn't quite straight

SWEEP_MIN_DEG = 0
SWEEP_MAX_DEG = 180
SWEEP_STEP_DEG = 15

# Collision guard (manual mode): forward speed is reduced below SLOW and
# forward motion is blocked below STOP. Turning and reversing always work.
GUARD_STOP_CM = 25
GUARD_SLOW_CM = 60

# --- Camera (Lenovo 300 FHD, USB/UVC)
CAMERA_INDEX = int(os.environ.get("ROBOT_CAMERA", "0"))
CAMERA_WIDTH = 640
CAMERA_HEIGHT = 480
CAMERA_FPS = 30
STREAM_FPS = 15
JPEG_QUALITY = 70
# ROBOT_FAKE_CAMERA=1 draws moving colored blocks instead of using a camera
# (for testing the tracker on a laptop).
FAKE_CAMERA = os.environ.get("ROBOT_FAKE_CAMERA", "0") == "1"

# --- Color tracking (tap an object on the video)
TRACK_PATCH_RADIUS = 5   # pixels (at 320x240) sampled around the tap
TRACK_MIN_SAT = 80       # 0..255; grey floor is ~0-40, vibrant blocks 120+
TRACK_MIN_VAL = 60       # 0..255; ignore very dark pixels
TRACK_HUE_MARGIN = 6     # extra hue tolerance on top of what the tap patch shows
TRACK_MIN_AREA = 0.0015  # smallest blob, as a fraction of the frame (~115 px)

# --- Web server
HOST = "0.0.0.0"
PORT = int(os.environ.get("ROBOT_PORT", "8000"))
