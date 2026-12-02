"""Web server: control page, MJPEG video stream and a WebSocket for driving.

WebSocket messages from the browser (JSON):
    {"type": "drive", "throttle": -1..1, "turn": -1..1, "speed": 0..1}
    {"type": "stop"}
    {"type": "estop", "on": true|false}
    {"type": "guard", "on": true|false}          collision guard
    {"type": "ranger", "mode": "front"|"sweep"|"aim", "angle": 0..180}
    {"type": "target", "x": 0..1, "y": 0..1}     tap on the video: track that color
    {"type": "target_clear"}
    {"type": "follow", "on": true|false, "speed": 0..1, "arrive": 0..1}
    {"type": "follow_cfg", "speed": 0..1, "arrive": 0..1}   change while following

Any manual drive input, "stop", E-STOP, clearing the target or a disconnect
switches follow mode off.

The browser repeats "drive" ~20x per second while the stick is held. If no
command arrives for config.COMMAND_TIMEOUT seconds, the motors stop (this
covers a dropped hotspot connection or a closed tab).
"""

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from robot import config
from robot.brain.follow import Follower
from robot.hardware import gpio
from robot.hardware.motors import DriveTrain
from robot.hardware.ranger import Ranger
from robot.vision.camera import Camera
from robot.vision.tracker import Tracker

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"


class RobotState:
    def __init__(self):
        self.drive = DriveTrain()
        self.camera = Camera()
        self.tracker = Tracker(self.camera)
        self.ranger = Ranger() if config.SENSOR_ENABLED else None
        self.follower = Follower(self.tracker, self.camera, self.drive, self._guard_throttle)
        self.estop = False
        self.guard = True
        self.blocked = False
        self.last_command = 0.0
        self.last_heard = 0.0  # any message from a controller (the page pings ~3x/s)
        self.moving = False
        self.clients = set()

    def _guard_throttle(self, throttle):
        """Slow or block forward motion near obstacles. Turning/reversing pass."""
        self.blocked = False
        if throttle <= 0 or self.ranger is None:
            return throttle
        self.ranger.notify_forward()  # make the sensor look ahead
        if not self.guard:
            return throttle
        d = self.ranger.front_cm
        if d is None:  # sensor still turning to face ahead: creep
            return min(throttle, 0.3)
        if d <= config.GUARD_STOP_CM:
            self.blocked = True
            return 0.0
        if d < config.GUARD_SLOW_CM:
            factor = (d - config.GUARD_STOP_CM) / (config.GUARD_SLOW_CM - config.GUARD_STOP_CM)
            return throttle * max(0.3, factor)
        return throttle

    def command_drive(self, throttle, turn, speed):
        if self.estop:
            self.drive.stop()
            return
        throttle = self._guard_throttle(throttle)
        self.drive.arcade(throttle, turn, speed)
        self.last_command = time.monotonic()
        self.moving = self.drive.left_value != 0 or self.drive.right_value != 0

    def halt(self, reason="Stopped"):
        if self.follower.on:
            self.follower.stop(reason)
        self.drive.stop()
        self.moving = False
        self.blocked = False

    def status(self):
        return {
            "type": "status",
            "left": round(self.drive.left_value, 2),
            "right": round(self.drive.right_value, 2),
            "estop": self.estop,
            "guard": self.guard,
            "guard_stop": config.GUARD_STOP_CM,
            "guard_slow": config.GUARD_SLOW_CM,
            "blocked": self.blocked,
            "ranger": self.ranger.snapshot() if self.ranger else None,
            "track": self.tracker.snapshot(),
            "follow": self.follower.snapshot(),
            "camera": self.camera.online,
            "fps": round(self.camera.fps, 1),
            "mock": config.MOCK,
            "clients": len(self.clients),
        }


robot: RobotState | None = None


async def _watchdog():
    """Stop the motors if commands stop arriving."""
    while True:
        await asyncio.sleep(0.05)
        if robot.follower.on:
            robot.moving = False  # follow mode drives itself; manual timeout doesn't apply
            continue
        if robot.moving and time.monotonic() - robot.last_command > config.COMMAND_TIMEOUT:
            log.info("Command timeout -> stopping motors")
            robot.halt()


async def _follow_loop():
    """Run follow mode's control step ~15 times per second."""
    while True:
        await asyncio.sleep(1 / 15)
        if robot.follower.on:
            if time.monotonic() - robot.last_heard > config.FOLLOW_HEARTBEAT_TIMEOUT:
                robot.halt("Lost connection to the controller")
                continue
            try:
                robot.follower.step()
            except Exception:
                log.exception("Follow mode error")
                robot.halt("Error, see the log")


async def _broadcast_status():
    while True:
        await asyncio.sleep(0.1)  # 10/s, so the tracking box follows smoothly
        msg = json.dumps(robot.status())
        for ws in list(robot.clients):
            try:
                await ws.send_text(msg)
            except Exception:
                robot.clients.discard(ws)


@asynccontextmanager
async def lifespan(app):
    global robot
    robot = RobotState()
    robot.camera.start()
    robot.tracker.start()
    if robot.ranger:
        robot.ranger.start()
    tasks = [asyncio.create_task(_watchdog()), asyncio.create_task(_broadcast_status()),
             asyncio.create_task(_follow_loop())]
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()
        robot.drive.close()
        if robot.ranger:
            robot.ranger.stop()
        robot.tracker.stop()
        robot.camera.stop()
        gpio.close()


app = FastAPI(title="Spatulous-Prime", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


@app.get("/video")
async def video():
    return _mjpeg(robot.camera.latest_jpeg)


@app.get("/mask")
async def mask():
    """What the tracker sees: white = pixels matching the target color."""
    return _mjpeg(robot.tracker.latest_mask_jpeg)


def _mjpeg(get_jpeg):
    async def frames():
        delay = 1.0 / config.STREAM_FPS
        last = None
        while True:
            jpeg = get_jpeg()
            if jpeg is not None and jpeg is not last:
                last = jpeg
                yield (b"--frame\r\nContent-Type: image/jpeg\r\n"
                       b"Content-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n"
                       + jpeg + b"\r\n")
            await asyncio.sleep(delay)

    return StreamingResponse(frames(), media_type="multipart/x-mixed-replace; boundary=frame",
                             headers={"Cache-Control": "no-store"})


@app.websocket("/ws")
async def control(ws: WebSocket):
    await ws.accept()
    robot.clients.add(ws)
    log.info("Controller connected (%d total)", len(robot.clients))
    try:
        await ws.send_text(json.dumps(robot.status()))
        while True:
            try:
                msg = json.loads(await ws.receive_text())
            except (ValueError, TypeError):
                continue
            kind = msg.get("type")
            robot.last_heard = time.monotonic()
            if kind == "drive":
                if robot.follower.on:
                    if not (_num(msg.get("throttle")) or _num(msg.get("turn"))):
                        continue
                    robot.follower.stop("You took manual control")
                robot.command_drive(_num(msg.get("throttle")), _num(msg.get("turn")),
                                    _num(msg.get("speed"), 1.0))
            elif kind == "stop":
                robot.halt("Stop pressed, or the page was hidden")
            elif kind == "estop":
                robot.estop = bool(msg.get("on"))
                robot.halt("E-STOP")
                log.warning("E-STOP %s", "ENGAGED" if robot.estop else "released")
            elif kind == "guard":
                robot.guard = bool(msg.get("on"))
                log.warning("Collision guard %s", "ON" if robot.guard else "OFF")
            elif kind == "ranger" and robot.ranger:
                robot.ranger.set_mode(msg.get("mode"), _angle(msg.get("angle")))
            elif kind == "target":
                x, y = _unit(msg.get("x")), _unit(msg.get("y"))
                if x is None or y is None:
                    continue
                ok, text = await asyncio.to_thread(robot.tracker.select, x, y)
                await ws.send_text(json.dumps({"type": "target_result", "ok": ok, "message": text}))
            elif kind == "target_clear":
                robot.halt("Target cleared")
                robot.tracker.clear()
            elif kind == "follow":
                if msg.get("on"):
                    if robot.estop:
                        ok, text = False, "Release the E-STOP first."
                    else:
                        ok, text = robot.follower.start(_unit(msg.get("speed")), _unit(msg.get("arrive")))
                    await ws.send_text(json.dumps({"type": "follow_result", "ok": ok, "message": text}))
                else:
                    robot.halt("You pressed Stop follow")
            elif kind == "follow_cfg":
                robot.follower.configure(_unit(msg.get("speed")), _unit(msg.get("arrive")))
    except WebSocketDisconnect:
        pass
    finally:
        robot.clients.discard(ws)
        robot.halt("Controller disconnected")  # never keep driving unattended
        log.info("Controller disconnected (%d left)", len(robot.clients))


def _unit(value):
    """A 0..1 coordinate from the browser, or None if missing/invalid."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return None if v != v else max(0.0, min(1.0, v))


def _angle(value):
    """Servo angle 0..180 from the browser, or None if missing/invalid."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return None if v != v else max(0.0, min(180.0, v))


def _num(value, default=0.0):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if v != v:  # NaN
        return default
    return max(-1.0, min(1.0, v))
