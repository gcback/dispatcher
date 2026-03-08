from __future__ import annotations

import asyncio

from command_types import FingerName
from message import (
    DeviceStateResult,
    FingerState,
    MoveFingersHomeResult,
    SetFingerCurrentResult,
    SetFingerPositionResult,
    SetFingerSpeedResult,
)


def _default_finger_state() -> dict[FingerName, dict[str, int]]:
    return {finger: {"position": 0, "speed": 0, "current": 0} for finger in FingerName}


class MockCommands:
    def __init__(self, latency_ms: int = 0) -> None:
        self._opened = False
        self._latency_s = max(latency_ms, 0) / 1000
        self._state = _default_finger_state()
        self._lock = asyncio.Lock()

    async def open_device(self) -> bool:
        async with self._lock:
            await self._latency()
            self._opened = True
            return True

    async def close_device(self) -> bool:
        async with self._lock:
            await self._latency()
            self._opened = False
            return True

    async def _latency(self) -> None:
        if self._latency_s > 0:
            await asyncio.sleep(self._latency_s)

    async def get_device_state(self) -> DeviceStateResult:
        async with self._lock:
            self._ensure_opened()
            await self._latency()
            fingers = [
                FingerState(
                    finger=finger,
                    position=self._state[finger]["position"],
                    speed=self._state[finger]["speed"],
                    current=self._state[finger]["current"],
                )
                for finger in FingerName
            ]
            return DeviceStateResult(fingers=fingers)

    async def set_finger_position(self, finger: FingerName, value: int) -> SetFingerPositionResult:
        async with self._lock:
            self._ensure_opened()
            await self._latency()
            self._state[finger]["position"] = value
            return SetFingerPositionResult(applied=True, finger=finger, value=value)

    async def set_finger_speed(self, finger: FingerName, value: int) -> SetFingerSpeedResult:
        async with self._lock:
            self._ensure_opened()
            await self._latency()
            self._state[finger]["speed"] = value
            return SetFingerSpeedResult(applied=True, finger=finger, value=value)

    async def set_finger_current(self, finger: FingerName, value: int) -> SetFingerCurrentResult:
        async with self._lock:
            self._ensure_opened()
            await self._latency()
            self._state[finger]["current"] = value
            return SetFingerCurrentResult(applied=True, finger=finger, value=value)

    async def move_fingers_home(self) -> MoveFingersHomeResult:
        async with self._lock:
            self._ensure_opened()
            await self._latency()
            for finger in FingerName:
                self._state[finger]["position"] = 0
            return MoveFingersHomeResult(homed=True)

    def _ensure_opened(self) -> None:
        if not self._opened:
            raise RuntimeError("device is not open")
