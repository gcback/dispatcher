from __future__ import annotations

from typing import Protocol

from command_types import FingerName
from message import (
    DeviceStateResult,
    MoveFingersHomeResult,
    SetFingerCurrentResult,
    SetFingerPositionResult,
    SetFingerSpeedResult,
)


class RobotHandCommands(Protocol):
    async def get_device_state(self) -> DeviceStateResult:
        ...

    async def set_finger_position(self, finger: FingerName, value: int) -> SetFingerPositionResult:
        ...

    async def set_finger_speed(self, finger: FingerName, value: int) -> SetFingerSpeedResult:
        ...

    async def set_finger_current(self, finger: FingerName, value: int) -> SetFingerCurrentResult:
        ...

    async def move_fingers_home(self) -> MoveFingersHomeResult:
        ...
