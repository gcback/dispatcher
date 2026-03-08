from __future__ import annotations

import asyncio
from contextlib import suppress
import json
import os
import shlex
import sys
import threading
import uuid
from typing import Any

from dotenv import load_dotenv
import websockets
from websockets.exceptions import ConnectionClosed

from async_readline import readline_async
from command_types import Command, FingerName
from message import RequestMessage, decode_response_json, encode_request_json


HELP_TEXT = """Available commands:
  get_device_state
  move_fingers_home
  set_finger_position --finger <thumb1|thumb2|index|middle|ring|pinky> --value <0..1000>
  set_finger_speed --finger <thumb1|thumb2|index|middle|ring|pinky> --value <0..1000>
  set_finger_current --finger <thumb1|thumb2|index|middle|ring|pinky> --value <0..1000>
  help
  exit
"""

def _parse_kv_options(tokens: list[str]) -> dict[str, str]:
    options: dict[str, str] = {}
    index = 0

    while index < len(tokens):
        key = tokens[index]
        if not key.startswith("--"):
            raise ValueError(f"invalid option: {key}")
        if index + 1 >= len(tokens):
            raise ValueError(f"missing value for option: {key}")

        options[key] = tokens[index + 1]
        index += 2

    return options


def _parse_command_line(line: str) -> tuple[Command, dict[str, Any]]:
    tokens = shlex.split(line)
    if not tokens:
        raise ValueError("empty command")

    try:
        command = Command(tokens[0])
    except ValueError as exc:
        raise ValueError(f"unsupported command: {tokens[0]}") from exc

    if command in {Command.GET_DEVICE_STATE, Command.MOVE_FINGERS_HOME}:
        if len(tokens) != 1:
            raise ValueError(f"{command.value} does not take parameters")
        return command, {}

    options = _parse_kv_options(tokens[1:])
    if set(options.keys()) != {"--finger", "--value"}:
        raise ValueError("required options: --finger <name> --value <0..1000>")

    finger_text = options["--finger"]
    value_text = options["--value"]

    try:
        finger = FingerName(finger_text)
    except ValueError as exc:
        raise ValueError(f"invalid finger: {finger_text}") from exc

    try:
        value = int(value_text)
    except ValueError as exc:
        raise ValueError(f"invalid value: {value_text}") from exc

    return command, {"finger": finger.value, "value": value}


async def _run_client(uri: str) -> None:
    try:
        async with websockets.connect(uri) as websocket:
            print(f"connected to {uri}")
            print(HELP_TEXT, end="")
            wait_closed_task = asyncio.create_task(websocket.wait_closed())
            input_stop_event = threading.Event()

            try:
                while True:
                    print("cmd> ", end="", flush=True)
                    input_stop_event.clear()
                    input_task = asyncio.create_task(readline_async(stop_event=input_stop_event))
                    done, _ = await asyncio.wait(
                        {input_task, wait_closed_task},
                        return_when=asyncio.FIRST_COMPLETED,
                    )

                    if wait_closed_task in done:
                        input_stop_event.set()
                        with suppress(asyncio.CancelledError, asyncio.TimeoutError):
                            await asyncio.wait_for(input_task, timeout=0.5)
                        code = websocket.close_code
                        reason = websocket.close_reason or ""
                        raise RuntimeError(f"server closed connection (code={code}, reason={reason})")

                    line = input_task.result()
                    if line is None:
                        print("input closed")
                        return

                    text = line.strip()
                    if not text:
                        continue

                    if text in {"exit", "quit"}:
                        print("bye")
                        return

                    if text in {"help", "?"}:
                        print(HELP_TEXT, end="")
                        continue

                    try:
                        command, parameters = _parse_command_line(text)
                    except ValueError as exc:
                        print(f"ERROR: {exc}")
                        continue

                    request = RequestMessage(
                        request_id=str(uuid.uuid4()),
                        command=command,
                        parameters=parameters,
                    )

                    await websocket.send(encode_request_json(request))
                    raw_response = await websocket.recv()
                    response = decode_response_json(raw_response)
                    print(json.dumps(response.model_dump(mode="json"), indent=2, ensure_ascii=False))
            finally:
                if not wait_closed_task.done():
                    wait_closed_task.cancel()
                    with suppress(asyncio.CancelledError):
                        await wait_closed_task

    except ConnectionClosed as exc:
        raise RuntimeError(f"connection closed by server: {exc}") from exc
    except OSError as exc:
        raise RuntimeError(f"failed to connect/send to server: {exc}") from exc


def main() -> None:
    load_dotenv()
    if len(sys.argv) > 2:
        print("ERROR: usage: python3 client.py [ws://host:port]")
        raise SystemExit(1)

    uri = sys.argv[1] if len(sys.argv) == 2 else os.getenv("SERVER_URI")
    if not uri:
        print("ERROR: uri is required via argv or SERVER_URI")
        raise SystemExit(1)

    try:
        asyncio.run(_run_client(uri))
    except KeyboardInterrupt:
        raise SystemExit(130)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}")
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
