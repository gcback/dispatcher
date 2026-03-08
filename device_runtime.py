from __future__ import annotations

import asyncio
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

from command_types import Command
from commands_if import RobotHandCommands
from message import (
    SetFingerCurrentParams,
    SetFingerPositionParams,
    SetFingerSpeedParams,
    parse_parameters,
)


class RuntimeState(StrEnum):
    INIT = "INIT"
    STARTING = "STARTING"
    READY = "READY"
    UNAVAILABLE = "UNAVAILABLE"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"


class DeviceUnavailableError(RuntimeError):
    pass


@runtime_checkable
class DeviceLifecycle(Protocol):
    async def open_device(self) -> bool:
        ...

    async def close_device(self) -> bool:
        ...


class DeviceRuntime:
    def __init__(
        self,
        commands: RobotHandCommands,
        monitor_interval_ms: int = 1000,
    ) -> None:
        self._commands = commands
        self._monitor_interval_s = max(monitor_interval_ms, 0) / 1000
        self._state = RuntimeState.INIT
        self._monitor_task: asyncio.Task[None] | None = None
        self._exec_lock = asyncio.Lock()

    @property
    def state(self) -> RuntimeState:
        return self._state

    async def start(self) -> None:
        if self._state not in {RuntimeState.INIT, RuntimeState.STOPPED}:
            raise RuntimeError(f"runtime start is invalid at state={self._state}")

        self._state = RuntimeState.STARTING
        await self._open_device_once()
        self._state = RuntimeState.READY

        if self._monitor_interval_s > 0:
            self._monitor_task = asyncio.create_task(self._monitor_loop(), name="device-runtime-monitor")

    async def stop(self) -> None:
        if self._state in {RuntimeState.STOPPED, RuntimeState.INIT}:
            self._state = RuntimeState.STOPPED
            return

        self._state = RuntimeState.STOPPING

        if self._monitor_task is not None:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass
            self._monitor_task = None

        await self._close_device_once()
        self._state = RuntimeState.STOPPED

    async def execute(self, command: Command, parameters: dict[str, Any] | None) -> Any:
        if self._state != RuntimeState.READY:
            raise DeviceUnavailableError(f"device runtime is not ready: state={self._state}")

        async with self._exec_lock:
            return await self._dispatch_command(command, parameters or {})

    async def _dispatch_command(self, command: Command, raw_parameters: dict[str, Any]) -> Any:
        if command == Command.GET_DEVICE_STATE:
            parse_parameters(command, raw_parameters)
            return await self._commands.get_device_state()

        if command == Command.SET_FINGER_POSITION:
            params = parse_parameters(command, raw_parameters)
            if not isinstance(params, SetFingerPositionParams):
                raise TypeError("invalid parameters for set_finger_position")
            return await self._commands.set_finger_position(finger=params.finger, value=params.value)

        if command == Command.SET_FINGER_SPEED:
            params = parse_parameters(command, raw_parameters)
            if not isinstance(params, SetFingerSpeedParams):
                raise TypeError("invalid parameters for set_finger_speed")
            return await self._commands.set_finger_speed(finger=params.finger, value=params.value)

        if command == Command.SET_FINGER_CURRENT:
            params = parse_parameters(command, raw_parameters)
            if not isinstance(params, SetFingerCurrentParams):
                raise TypeError("invalid parameters for set_finger_current")
            return await self._commands.set_finger_current(finger=params.finger, value=params.value)

        if command == Command.MOVE_FINGERS_HOME:
            parse_parameters(command, raw_parameters)
            return await self._commands.move_fingers_home()

        raise ValueError(f"unsupported command: {command}")

    async def _monitor_loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(self._monitor_interval_s)
                if self._state != RuntimeState.READY:
                    continue

                await self.execute(Command.GET_DEVICE_STATE, {})
            except asyncio.CancelledError:
                raise
            except Exception:
                self._state = RuntimeState.UNAVAILABLE
                return

    async def _open_device_once(self) -> None:
        if not isinstance(self._commands, DeviceLifecycle):
            return

        opened = await self._commands.open_device()
        if not opened:
            raise RuntimeError("device open failed")

    async def _close_device_once(self) -> None:
        if not isinstance(self._commands, DeviceLifecycle):
            return

        await self._commands.close_device()
