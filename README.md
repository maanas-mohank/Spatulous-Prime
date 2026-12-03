# Spatulous-Prime

A 4WD Raspberry Pi 4B robot driven from a web page, with autonomous
"go to this object" mode planned next.

`Spatulous-Prime.ino` is the earlier ESP32 + Bluetooth version. The Pi version lives in `robot/`.

**Status:**
- Step 1, manual driving with live video: done.
- Step 2, ultrasonic sensor on a servo with a collision guard: written, but **switched off** until
  the sensor is wired (`SENSOR_ENABLED` in `robot/config.py`).
- Step 3, color tracking (tap an object on the video): done.
- Step 4, follow mode (the robot drives to the tracked object by itself): done.

## Hardware

| Part | Notes |
|---|---|
| Raspberry Pi 4B | Raspberry Pi OS Bookworm |
| 12V Li-ion pack (with BMS) | Powers the motors directly and the Pi through a buck converter |
| 5V buck converter, **3A or more** | Powers the Pi and, later, the servo |
| L298N | Drives 4 × 12V motors as 2 channels (left pair, right pair) |
| Lenovo 300 FHD | USB camera, run at 640×480 MJPG |
| HC-SR04 on a 180° servo (SG90/MG90S) | Looks ahead while driving; can sweep 180° |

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
### Ultrasonic sensor and servo

| Wire | Goes to |
|---|---|
| HC-SR04 VCC | 5V (buck converter output) |
| HC-SR04 GND | GND |
| HC-SR04 TRIG | GPIO24 (physical pin 18) |
| HC-SR04 ECHO | **through the voltage divider** to GPIO25 (physical pin 22) |
| Servo red (+) | 5V **straight from the buck converter**, not the Pi's 5V pin |
| Servo brown/black (−) | GND |
| Servo orange/yellow (signal) | GPIO18 (physical pin 12) |

**⚠️ The ECHO pin outputs 5V and the Pi's pins only take 3.3V.** Build this divider or you can damage the Pi:

```
HC-SR04 ECHO ──[ 1kΩ ]──┬── GPIO25 (pin 22)
                        │
                     [ 2kΩ ]      (two 1kΩ in series also works)
                        │
                       GND
```

**Mounting:** the servo's 90° position should point the sensor straight ahead, with 0° to the
robot's right and 180° to its left. To set this up: put the page in **Aim** mode and set the angle
to 90, then push the servo horn on so the sensor faces forward. If 0° points left, set
`SERVO_INVERT = True` in `robot/config.py`. If 90° is slightly off, use `SERVO_TRIM_DEG`.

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

**From a Windows laptop (easiest):** double-click [laptop/start-robot.cmd](laptop/start-robot.cmd),
or run it from a terminal. It works on any Wi-Fi or hotspot, as long as the laptop and the Pi are
on the same one:

1. It finds the Pi's IP address. It tries the name `RPi.local` first, then the address that worked
   last time, then scans the network for a Raspberry Pi.
2. It connects over SSH and starts the robot.
3. It opens `http://<Pi's IP>:8000` in your browser once the robot is ready. The address is also
   copied to the clipboard, so you can paste it on your phone.

To stop the robot, press Ctrl+C in that window or close it. Options:
`start-robot.cmd -PiHost 192.168.1.50` uses a fixed address, `-PiUser` sets a different username,
and `-FindOnly` just prints the Pi's address.

If it can't find the Pi, first check that both are on the same network. Some school, office and
public Wi-Fi networks block devices from talking to each other ("client isolation"). Use a phone
hotspot there instead.

**On the Pi (over SSH):**

```bash
~/Spatulous-Prime/start.sh
```

It stops any old copy first, then prints the website address, e.g. `http://RPi.local:8000`.
Open that address on your phone or laptop. Stopping the old copy matters: a copy paused with
Ctrl+**Z** keeps holding the motor pins, and a new copy then fails with "GPIO busy". Always stop the
robot with Ctrl+**C**.

(`start.sh` just runs `.venv/bin/python -m robot.main` from the project folder.)

**Finding the Pi on a phone hotspot:** the hotspot's settings list connected devices and their IPs.
On the Pi, `hostname -I` prints its IP. `http://RPi.local:8000` works from most laptops but
often not from Android phones, so use the IP there.

To start it on boot, see [deploy/spatulous.service](deploy/spatulous.service).

## Controls

- **Joystick:** drag the stick with a finger or the mouse. **Keyboard:** W A S D or the arrow keys, Space to stop.
- **Max speed / turn sensitivity** sliders.
- **E-STOP** locks the motors until you tap it again.
- **Safety:** the motors stop if no command arrives for 0.3 s (Wi-Fi drop, tab closed or
  switched away) or when the page disconnects.
- **Color tracking:** tap a colored object on the video. The robot learns its color and draws
  a box around it as it moves. The dashed line marks the center of the picture, and the colored
  line shows how far off-center the object is, which is what steering will use. The panel shows:
  - **Offset:** how far left or right of center the object is.
  - **Size:** how much of the picture the object fills. Bigger means closer.
  - **Tracker:** how many frames per second the tracker is processing.

  **Show mask** swaps the video for what the tracker actually sees: white is "matches the
  target color". Use it to check why something isn't being tracked. **Clear target** stops tracking.
  - Works best with vibrant colors (red, blue, green, yellow, orange) on a grey or neutral floor.
    Grey, white and black can't be tracked, because they have no color to lock on to.
  - Similar colors (red vs orange) are told apart, but blocks of *exactly* the same color are
    not. The tracker sticks with whichever block it was already following.
  - If it misses parts of the object, or picks up too much of the room, tune `TRACK_MIN_SAT` and
    `TRACK_HUE_MARGIN` in `robot/config.py`.
- **Follow mode:** with a target locked, press **Start follow** and the robot drives to it.
  "FOLLOW" shows on the video, along with what it's doing:

  | State | What the robot does |
  |---|---|
  | Driving to target | Steers to keep the target centered and drives toward it, slowing as it gets bigger. If the target is far to one side, it makes a sharp turn first (an arc, or a spin with `TURN_STYLE = "pivot"`). |
  | Arrived | Stops once the target fills the "Stop when target fills" size (default 4%). |
  | Lost it, turning back | Briefly turns toward the side where the target was last seen. |
  | Searching | Turns in short steps, pausing to look. With arc turns this means driving in a slow circle. Gives up after 40 s. |

  - **Stopping distance:** hold a block where you want the robot to stop and read **Size** in
    the panel, then set the slider to that. The "Size now vs. stop size" bar fills up as the robot
    gets closer. The default can be changed with `FOLLOW_ARRIVE_AREA` in `robot/config.py`.
  - **Speed** comes from the Max speed slider, and you can change it while following.
  - **Follow mode stops** if you touch the joystick or keys, press Space, Stop follow or
    E-STOP, clear the target, leave or hide the page, or if the phone's connection drops (the
    page pings the robot 3 times a second). It also stops if the camera stops sending pictures.
  - **There's no obstacle avoidance without the ultrasonic sensor.** Test in an open space.
    With `SENSOR_ENABLED = True`, the collision guard also limits follow mode.
  - **Tuning** (in `robot/config.py`):
    - If it overshoots or wobbles side to side, lower `FOLLOW_TURN_GAIN`.
    - If searching turns too far between looks, shorten `FOLLOW_SEARCH_STEP`.
    - If it searches in circles that are too wide, see `ARC_INNER` in the checklist below.
- **Distance sensor** (only when `SENSOR_ENABLED = True`): the page shows the distance ahead (also on the video) and a radar view.
  - **Front:** the sensor looks straight ahead. This is the default.
  - **Sweep:** the servo scans 0–180° and draws a map of what's around. It takes about 2 s per pass.
  - **Aim:** point the sensor with a slider.
  - Whenever you drive forward, the sensor turns to look ahead, whatever the mode.
- **Collision guard** (on by default): forward speed drops below 60 cm, and forward driving is
  blocked below 25 cm ("BLOCKED" shows on the video). Turning and reversing always work, so you
  can steer away. Untick it to push things on purpose. Distances are set by `GUARD_STOP_CM` and
  `GUARD_SLOW_CM`.
- **Sensor limits:** ultrasonic sensors can miss thin things (chair legs), soft things (fabric,
  curtains) and walls hit at a shallow angle. **A disconnected ECHO wire reads as "clear"**, so
  test it with your hand before trusting it.

## First-drive checklist

1. **Lift the robot so the wheels are off the ground.**
2. Push forward. If one side spins backwards, set `INVERT_LEFT` or `INVERT_RIGHT` in `robot/config.py`.
   If left and right are swapped, swap the IN1/IN2 wires with IN3/IN4.
3. **Steer right with the joystick.** If the robot turns left, flip `SWAP_SIDES` in `robot/config.py`
   (it's `True` for this robot). This setting swaps which L298N channel counts as the left side.
4. **Turning:** spinning in place drags a 4WD chassis sideways, and on this robot's floor it can't
   manage that even at full power. So `TURN_STYLE = "arc"` (the default) never spins on the spot.
   A sharp turn becomes a forward arc: the outer side runs at 90–100% (`ARC_OUTER_MIN`), and the
   inner side runs at `ARC_INNER` of that, in the same direction. For example, pressing A at full
   speed gives left 15, right 100. Pressing only left or right therefore moves the robot forward in
   a curve, and reverse + left/right curves backwards.
   - `ARC_INNER` (0.15 by default) is applied exactly, without being raised to `MIN_DUTY`. Lower it
     for tighter turns (0 stops the inner wheels completely), or raise it (e.g. 0.3) if the robot
     struggles to turn that tightly.
   - On a surface where it *can* spin, use `TURN_STYLE = "pivot"`. Spins then run at `PIVOT_MIN_DUTY` (full power).
   - Hardware that limits turning: battery voltage, the L298N's current limit (about 2A per channel,
     shared by 2 motors), and grippy tires.
5. **Drive straight:** if one side is faster, put the robot on the floor, drive straight forward,
   and lower the faster side's trim (`LEFT_TRIM` / `RIGHT_TRIM`, e.g. 0.9) until it holds a line.
   Adjust in small steps (0.03–0.05).

## Testing on a laptop (no Pi)

```bash
pip install -r requirements-dev.txt
ROBOT_MOCK=1 python -m robot.main        # PowerShell: $env:ROBOT_MOCK=1; python -m robot.main
```

The motors are simulated. The page shows "mock motors", and the left/right bars show what the motors would do.

Add `ROBOT_FAKE_CAMERA=1` to replace the camera with a moving scene of colored blocks on a grey
floor, so you can try color tracking without the robot.

## Layout

```
start.sh                start the robot on the Pi (stops old copies first)
laptop/start-robot.cmd  Windows: find the Pi, start the robot over SSH, open the website
laptop/start-robot.ps1  (the script start-robot.cmd runs)
robot/
├── config.py           pins, speeds, timeouts
├── main.py             entry point
├── hardware/
│   ├── motors.py       L298N tank drive (with mock mode)
│   ├── ultrasonic.py   HC-SR04 readings (kernel-timestamped echo)
│   ├── servo.py        sensor servo
│   └── ranger.py       sensor thread: front / sweep / aim modes
├── brain/follow.py     follow mode: search / approach / arrived / lost
├── vision/
│   ├── camera.py       USB camera capture thread (or a fake scene for testing)
│   └── tracker.py      color tracking: learn a color from a tap, find it every frame
└── web/
    ├── server.py       FastAPI: page, /video MJPEG, /ws controls, watchdog
    └── static/index.html
```
