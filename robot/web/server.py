"""Web server: control page, MJPEG video stream and a WebSocket for driving.

WebSocket messages from the browser (JSON):
    {"type": "drive", "throttle": -1..1, "turn": -1..1, "speed": 0..1}
    {"type": "stop"}
    {"type": "estop", "on": true|false}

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
from robot.hardware.motors import DriveTrain
from robot.vision.camera import Camera

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"


class RobotState:
    def __init__(self):
        self.drive = DriveTrain()
        self.camera = Camera()
        self.estop = False
        self.last_command = 0.0
        self.moving = False
        self.clients = set()

    def command_drive(self, throttle, turn, speed):
        if self.estop:
            self.drive.stop()
            return
        self.drive.arcade(throttle, turn, speed)
        self.last_command = time.monotonic()
        self.moving = self.drive.left_value != 0 or self.drive.right_value != 0

    def halt(self):
        self.drive.stop()
        self.moving = False

    def status(self):
        return {
            "type": "status",
            "left": round(self.drive.left_value, 2),
            "right": round(self.drive.right_value, 2),
            "estop": self.estop,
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
        if robot.moving and time.monotonic() - robot.last_command > config.COMMAND_TIMEOUT:
            log.info("Command timeout -> stopping motors")
            robot.halt()


async def _broadcast_status():
    while True:
        await asyncio.sleep(0.25)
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
    tasks = [asyncio.create_task(_watchdog()), asyncio.create_task(_broadcast_status())]
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()
        robot.drive.close()
        robot.camera.stop()


app = FastAPI(title="Spatulous-Prime", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


@app.get("/video")
async def video():
    async def frames():
        delay = 1.0 / config.STREAM_FPS
        last = None
        while True:
            jpeg = robot.camera.latest_jpeg()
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
            if kind == "drive":
                robot.command_drive(_num(msg.get("throttle")), _num(msg.get("turn")),
                                    _num(msg.get("speed"), 1.0))
            elif kind == "stop":
                robot.halt()
            elif kind == "estop":
                robot.estop = bool(msg.get("on"))
                robot.halt()
                log.warning("E-STOP %s", "ENGAGED" if robot.estop else "released")
    except WebSocketDisconnect:
        pass
    finally:
        robot.clients.discard(ws)
        robot.halt()  # never keep driving after the controller goes away
        log.info("Controller disconnected (%d left)", len(robot.clients))


def _num(value, default=0.0):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if v != v:  # NaN
        return default
    return max(-1.0, min(1.0, v))
