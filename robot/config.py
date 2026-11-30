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

# --- Camera (Lenovo 300 FHD, USB/UVC)
CAMERA_INDEX = int(os.environ.get("ROBOT_CAMERA", "0"))
CAMERA_WIDTH = 640
CAMERA_HEIGHT = 480
CAMERA_FPS = 30
STREAM_FPS = 15
JPEG_QUALITY = 70

# --- Web server
HOST = "0.0.0.0"
PORT = int(os.environ.get("ROBOT_PORT", "8000"))
