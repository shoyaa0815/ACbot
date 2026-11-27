import asyncio
import os

import httpx

COMMANDS = {"forward", "backward", "left", "right", "stop"}


class RobotControl:
    def __init__(self):
        self.url = os.getenv("ROBOT_URL", "").rstrip("/")
        self.online = False
        self.command = "stop"

    async def send(self, client: httpx.AsyncClient, command: str, *, duration_ms=None, turn_pwm=None) -> bool:
        if command not in COMMANDS | {'grab'}:
            command = "stop"
        self.online = False
        payload = {'command': command}
        if turn_pwm is not None:
            if command not in ('left', 'right') or type(turn_pwm) is not int or not 1 <= turn_pwm <= 255:
                return False
            payload['turn_pwm'] = turn_pwm
        if duration_ms is not None:
            if command not in ('left', 'right') or type(duration_ms) is not int or not 1 <= duration_ms <= 450:
                return False
            payload['duration_ms'] = duration_ms
        if self.url:
            try:
                response = await asyncio.wait_for(client.post(
                    f"{self.url}/command", json=payload,
                ), timeout=0.4)
                response.raise_for_status()
                self.online = response.text == command
            except (httpx.HTTPError, httpx.InvalidURL, ValueError, AttributeError, TimeoutError):
                pass
        self.command = command if self.online else "stop"
        return self.online

    def status(self, release_required: bool) -> dict:
        return {
            "configured": bool(self.url),
            "robot_online": self.online,
            "command": self.command,
            "release_required": release_required,
        }


class RobotCoordinator:

    def __init__(self):
        self.owner = None
        self.robot = RobotControl()
        self.lock = asyncio.Lock()

    def claim(self, owner):
        if self.owner is not None or self.lock.locked():
            return False
        self.owner = owner
        self.robot = RobotControl()
        return True

    async def send(self, owner, client, command, *, duration_ms=None, turn_pwm=None):
        async with self.lock:
            if self.owner is not owner:
                return False
            options = {}
            if duration_ms is not None:
                options['duration_ms'] = duration_ms
            if turn_pwm is not None:
                options['turn_pwm'] = turn_pwm
            return await self.robot.send(client, command, **options)

    async def release(self, owner, client, *, send_stop=True):
        async with self.lock:
            if self.owner is owner:
                try:
                    return await self.robot.send(client, 'stop') if send_stop else True
                finally:
                    self.owner = None

    async def emergency_stop(self, client):
        async with self.lock:
            self.owner = None
            return await self.robot.send(client, 'stop')
