# Spatulous-Prime

A 4WD Raspberry Pi 4B robot driven from a web page, with autonomous
"go to this object" mode planned next.

`Spatulous-Prime.ino` is the earlier ESP32 + Bluetooth version. The Pi version lives in `robot/`.

**Status:** Step 1, manual driving with live video, is done. Next come the ultrasonic sensor and servo, then color tracking, then autonomy.

## Hardware

| Part | Notes |
|---|---|
| Raspberry Pi 4B | Raspberry Pi OS Bookworm |
| 12V Li-ion pack (with BMS) | Powers the motors directly and the Pi through a buck converter |
| 5V buck converter, **3A or more** | Powers the Pi and, later, the servo |
| L298N | Drives 4 × 12V motors as 2 channels (left pair, right pair) |
| Lenovo 300 FHD | USB camera, run at 640×480 MJPG |
| HC-SR04 on a 180° servo | *Next step* |

## Wiring

```
12V battery + ──┬── L298N 12V
                └── Buck converter IN+ ── 5V OUT ── Pi 5V (pin 2 or 4)
12V battery − ──┬── L298N GND
                ├── Buck converter IN−
                └── Pi GND (pin 6)              ← all grounds must be connected

L298N OUT1/OUT2 ── both LEFT motors, wired in parallel
L298N OUT3/OUT4 ── both RIGHT motors, wired in parallel
```

| L298N pin | Pi GPIO (BCM) | Physical pin |
|---|---|---|
| IN1 | GPIO17 | 11 |
| IN2 | GPIO27 | 13 |
| IN3 | GPIO22 | 15 |
| IN4 | GPIO23 | 16 |
| ENA (remove the jumper) | GPIO12 | 32 |
| ENB (remove the jumper) | GPIO13 | 33 |

- **Don't** power the Pi from the L298N's 5V output. It's too weak for a Pi 4.
- If you'd rather keep the ENA/ENB jumpers on, set `LEFT_ENA` and `RIGHT_ENB` to `None` in
  `robot/config.py`. Speed control still works because the code PWMs the IN pins instead.
- The L298N drops about 2V, so the 12V motors get about 10V. That's normal.
- Pins are kept free for the next step: servo on GPIO18, HC-SR04 TRIG on GPIO24, and
  ECHO on GPIO25 **through a 1kΩ/2kΩ voltage divider** (ECHO outputs 5V, and Pi pins are 3.3V only).

## Install on the Pi

```bash
sudo apt update
sudo apt install -y python3-opencv python3-numpy python3-gpiozero python3-lgpio git
git clone <your repo url> ~/Spatulous-Prime
cd ~/Spatulous-Prime
python3 -m venv --system-site-packages .venv   # lets the venv use the apt packages
.venv/bin/pip install -r requirements.txt
```

Check that the camera is detected: `v4l2-ctl --list-devices` (install with `sudo apt install v4l-utils`).

## Run

```bash
cd ~/Spatulous-Prime
.venv/bin/python -m robot.main
```

Then open `http://<pi-ip>:8000` on your phone or laptop.

**Finding the Pi on a phone hotspot:** the hotspot's settings list connected devices and their IPs.
On the Pi, `hostname -I` prints its IP. `http://raspberrypi.local:8000` works from most laptops but
often not from Android phones.

To start it on boot, see [deploy/spatulous.service](deploy/spatulous.service).

## Controls

- **Joystick:** drag the stick with a finger or the mouse. **Keyboard:** W A S D or the arrow keys, Space to stop.
- **Max speed / turn sensitivity** sliders.
- **E-STOP** locks the motors until you tap it again.
- **Safety:** the motors stop if no command arrives for 0.3 s (Wi-Fi drop, tab closed or
  switched away) or when the page disconnects.

## First-drive checklist

1. **Lift the robot so the wheels are off the ground.**
2. Push forward. If one side spins backwards, set `INVERT_LEFT` or `INVERT_RIGHT` in `robot/config.py`.
   If left and right are swapped, swap the IN1/IN2 wires with IN3/IN4.
3. If the robot struggles to turn in place (skid-steer 4WD needs a lot of torque), raise `MIN_DUTY` or the turn slider.
4. **Drive straight:** if one side is faster, put the robot on the floor, drive straight forward,
   and lower the faster side's trim (`LEFT_TRIM` / `RIGHT_TRIM`, e.g. 0.9) until it holds a line.
   Adjust in small steps (0.03–0.05).

## Testing on a laptop (no Pi)

```bash
pip install -r requirements-dev.txt
ROBOT_MOCK=1 python -m robot.main        # PowerShell: $env:ROBOT_MOCK=1; python -m robot.main
```

The motors are simulated. The page shows "mock motors", and the left/right bars show what the motors would do.

## Layout

```
robot/
├── config.py           pins, speeds, timeouts
├── main.py             entry point
├── hardware/motors.py  L298N tank drive (with mock mode)
├── vision/camera.py    USB camera capture thread
└── web/
    ├── server.py       FastAPI: page, /video MJPEG, /ws controls, watchdog
    └── static/index.html
```
