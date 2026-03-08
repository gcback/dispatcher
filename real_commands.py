from __future__ import annotations

from typing import Protocol

from command_types import FingerName
from message import (
    DeviceStateResult,
    FingerState,
    MoveFingersHomeResult,
    SetFingerCurrentResult,
    SetFingerPositionResult,
    SetFingerSpeedResult,
)


class RealDeviceApi(Protocol):
    async def open_device(self) -> bool:
        ...

    async def close_device(self) -> bool:
        ...

    async def get_state(self) -> dict[FingerName, dict[str, int]]:
        ...

    async def set_position(self, finger: FingerName, value: int) -> bool:
        ...

    async def set_speed(self, finger: FingerName, value: int) -> bool:
        ...

    async def set_current(self, finger: FingerName, value: int) -> bool:
        ...

    async def move_home(self) -> bool:
        ...


class RealCommands:
    def __init__(self, api: RealDeviceApi) -> None:
        self._api = api
        self._opened = False

    async def open_device(self) -> bool:
        opened = await self._api.open_device()
        self._opened = opened
        return opened

    async def close_device(self) -> bool:
        closed = await self._api.close_device()
        self._opened = not closed
        return closed

    async def get_device_state(self) -> DeviceStateResult:
        self._ensure_opened()
        raw = await self._api.get_state()
        fingers = [
            FingerState(
                finger=finger,
                position=values["position"],
                speed=values["speed"],
                current=values["current"],
            )
            for finger, values in raw.items()
        ]
        return DeviceStateResult(fingers=fingers)

    async def set_finger_position(self, finger: FingerName, value: int) -> SetFingerPositionResult:
        self._ensure_opened()
        applied = await self._api.set_position(finger=finger, value=value)
        return SetFingerPositionResult(applied=applied, finger=finger, value=value)

    async def set_finger_speed(self, finger: FingerName, value: int) -> SetFingerSpeedResult:
        self._ensure_opened()
        applied = await self._api.set_speed(finger=finger, value=value)
        return SetFingerSpeedResult(applied=applied, finger=finger, value=value)

    async def set_finger_current(self, finger: FingerName, value: int) -> SetFingerCurrentResult:
        self._ensure_opened()
        applied = await self._api.set_current(finger=finger, value=value)
        return SetFingerCurrentResult(applied=applied, finger=finger, value=value)

    async def move_fingers_home(self) -> MoveFingersHomeResult:
        self._ensure_opened()
        homed = await self._api.move_home()
        return MoveFingersHomeResult(homed=homed)

    def _ensure_opened(self) -> None:
        if not self._opened:
            raise RuntimeError("device is not open")
