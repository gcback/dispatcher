from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import logging
import os
from typing import Any

from dotenv import load_dotenv
from pydantic import ValidationError
import websockets
from websockets.exceptions import ConnectionClosed

from command_types import Command
from device_runtime import DeviceRuntime, DeviceUnavailableError
from message import (
    RequestMessage,
    ResponseMessage,
    decode_request_json,
    encode_response_json,
    fail_response,
    ok_response,
    parse_result,
    result_to_dict,
)
from mock_commands import MockCommands
from real_commands import RealCommands

LOGGER = logging.getLogger("dispatcher.server")


class ServerApp:
    def __init__(self, runtime: DeviceRuntime, log_json_verbose: bool = False) -> None:
        self._runtime = runtime
        self._log_json_verbose = log_json_verbose
        self._active_client = None
        self._client_lock = asyncio.Lock()

    async def handle_connection(self, websocket) -> None:
        if not await self._register_client(websocket):
            await websocket.close(code=1013, reason="single-client-only")
            return

        client_ip = self._extract_client_ip(websocket)
        LOGGER.info("client connected(ip=%s)", client_ip)

        try:
            async for raw_message in websocket:
                request_id = "unknown"
                try:
                    request = decode_request_json(raw_message)
                    request_id = request.request_id
                    self._log_request(request)
                    response = await self._process_request(request)
                except ValidationError as exc:
                    response = fail_response(
                        request_id=request_id,
                        code="INVALID_REQUEST",
                        message=str(exc),
                    )
                except DeviceUnavailableError as exc:
                    response = fail_response(
                        request_id=request_id,
                        code="DEVICE_UNAVAILABLE",
                        message=str(exc),
                    )
                except Exception as exc:  # noqa: BLE001
                    response = fail_response(
                        request_id=request_id,
                        code="UNEXPECTED_SERVER_ERROR",
                        message=str(exc),
                    )

                self._log_response(response)
                await self._safe_send(websocket, response)
        except ConnectionClosed:
            pass
        finally:
            LOGGER.info("client disconnected(ip=%s)", client_ip)
            await self._unregister_client(websocket)

    @staticmethod
    def _extract_client_ip(websocket) -> str:
        remote = getattr(websocket, "remote_address", None)
        if isinstance(remote, tuple) and remote:
            return str(remote[0])
        return "unknown"

    async def _register_client(self, websocket) -> bool:
        async with self._client_lock:
            if self._active_client is not None:
                return False
            self._active_client = websocket
            return True

    async def _unregister_client(self, websocket) -> None:
        async with self._client_lock:
            if self._active_client is websocket:
                self._active_client = None

    async def _safe_send(self, websocket, response: ResponseMessage) -> None:
        try:
            await websocket.send(encode_response_json(response))
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("Failed to send response to client: %s", exc)
            raise

    async def _process_request(self, request: RequestMessage) -> ResponseMessage:
        result = await self._runtime.execute(command=request.command, parameters=request.parameters)
        result_payload = result_to_dict(result)
        if result_payload is None:
            raise TypeError("result payload must not be null for status=ok")

        validated_result = parse_result(request.command, result_payload)
        return ok_response(request_id=request.request_id, result=validated_result)

    def _log_request(self, request: RequestMessage) -> None:
        if self._log_json_verbose:
            payload = request.model_dump(mode="json")
            pretty = json.dumps(payload, ensure_ascii=False, indent=2)
            LOGGER.info("request_json_verbose=%s", pretty)
            return

        LOGGER.info("Dispatching request_id=%s command=%s", request.request_id, request.command.value)

    def _log_response(self, response: ResponseMessage) -> None:
        if self._log_json_verbose:
            payload = response.model_dump(mode="json")
            pretty = json.dumps(payload, ensure_ascii=False, indent=2)
            LOGGER.info("response_json_verbose=%s", pretty)
            return

        LOGGER.info("Responding request_id=%s status=%s", response.request_id, response.status)


def _load_real_api(factory_path: str) -> Any:
    module_name, separator, factory_name = factory_path.partition(":")
    if not separator:
        raise ValueError("REAL_DEVICE_API_FACTORY must be in '<module>:<factory>' format")

    module = importlib.import_module(module_name)
    factory = getattr(module, factory_name)
    return factory()


def _build_runtime_from_env() -> DeviceRuntime:
    commands_impl = os.getenv("COMMANDS_IMPL", "mock").strip().lower()
    monitor_interval_ms = int(os.getenv("DEVICE_MONITOR_INTERVAL_MS", "1000"))

    if commands_impl == "mock":
        latency_ms = int(os.getenv("MOCK_LATENCY_MS", "0"))
        commands = MockCommands(latency_ms=latency_ms)
        return DeviceRuntime(commands=commands, monitor_interval_ms=monitor_interval_ms)

    if commands_impl == "real":
        factory_path = os.getenv("REAL_DEVICE_API_FACTORY", "").strip()
        if not factory_path:
            raise RuntimeError("REAL_DEVICE_API_FACTORY is required when COMMANDS_IMPL=real")
        api = _load_real_api(factory_path)
        commands = RealCommands(api=api)
        return DeviceRuntime(commands=commands, monitor_interval_ms=monitor_interval_ms)

    raise RuntimeError(f"Unsupported COMMANDS_IMPL: {commands_impl}")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Robot hand dispatcher server")
    parser.add_argument("--host", default=None, help="WebSocket host")
    parser.add_argument("--port", type=int, default=None, help="WebSocket port")
    return parser.parse_args()


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


async def _run() -> None:
    load_dotenv()
    args = _parse_args()

    host = args.host or os.getenv("SERVER_HOST")
    port_raw = args.port if args.port is not None else os.getenv("SERVER_PORT")

    if not host or port_raw is None:
        raise RuntimeError("host/port are required via args or .env")

    port = int(port_raw)
    runtime = _build_runtime_from_env()
    await runtime.start()
    app = ServerApp(runtime=runtime, log_json_verbose=_env_bool("SERVER_LOG_JSON_VERBOSE", False))

    LOGGER.info("Starting server on ws://%s:%s", host, port)
    try:
        async with websockets.serve(app.handle_connection, host, port):
            await asyncio.Future()
    finally:
        await runtime.stop()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("websockets.server").setLevel(logging.WARNING)
    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        LOGGER.info("Server stopped by user")
    except Exception as exc:  # noqa: BLE001
        LOGGER.error("Fatal server error: %s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
