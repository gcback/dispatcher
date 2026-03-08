from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from command_types import Command, FingerName

MIN_VALUE = 0
MAX_VALUE = 1000


class ErrorPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str


class _ValueRangeModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("value", check_fields=False)
    @classmethod
    def _validate_value(cls, value: int) -> int:
        if not (MIN_VALUE <= value <= MAX_VALUE):
            raise ValueError(f"value must be between {MIN_VALUE} and {MAX_VALUE}")
        return value


class GetDeviceStateParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MoveFingersHomeParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SetFingerPositionParams(_ValueRangeModel):
    finger: FingerName
    value: int


class SetFingerSpeedParams(_ValueRangeModel):
    finger: FingerName
    value: int


class SetFingerCurrentParams(_ValueRangeModel):
    finger: FingerName
    value: int


class RequestMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1)
    command: Command
    parameters: dict[str, Any] = Field(default_factory=dict)


class ResponseMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1)
    status: str
    result: dict[str, Any] | None = None
    error: ErrorPayload | None = None

    @model_validator(mode="after")
    def _validate_consistency(self) -> "ResponseMessage":
        if self.status not in {"ok", "fail"}:
            raise ValueError("status must be 'ok' or 'fail'")

        if self.status == "ok":
            if self.error is not None:
                raise ValueError("error must be null when status is ok")
        else:
            if self.error is None:
                raise ValueError("error must be provided when status is fail")
            if self.result is not None:
                raise ValueError("result must be null when status is fail")

        return self


class FingerState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finger: FingerName
    position: int
    speed: int
    current: int

    @field_validator("position", "speed", "current")
    @classmethod
    def _validate_range(cls, value: int) -> int:
        if not (MIN_VALUE <= value <= MAX_VALUE):
            raise ValueError(f"value must be between {MIN_VALUE} and {MAX_VALUE}")
        return value


class DeviceStateResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fingers: list[FingerState]


class SetFingerPositionResult(_ValueRangeModel):
    applied: bool
    finger: FingerName
    value: int


class SetFingerSpeedResult(_ValueRangeModel):
    applied: bool
    finger: FingerName
    value: int


class SetFingerCurrentResult(_ValueRangeModel):
    applied: bool
    finger: FingerName
    value: int


class MoveFingersHomeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    homed: bool


PARAMETER_MODEL_BY_COMMAND: dict[Command, type[BaseModel]] = {
    Command.GET_DEVICE_STATE: GetDeviceStateParams,
    Command.SET_FINGER_POSITION: SetFingerPositionParams,
    Command.SET_FINGER_SPEED: SetFingerSpeedParams,
    Command.SET_FINGER_CURRENT: SetFingerCurrentParams,
    Command.MOVE_FINGERS_HOME: MoveFingersHomeParams,
}

RESULT_MODEL_BY_COMMAND: dict[Command, type[BaseModel]] = {
    Command.GET_DEVICE_STATE: DeviceStateResult,
    Command.SET_FINGER_POSITION: SetFingerPositionResult,
    Command.SET_FINGER_SPEED: SetFingerSpeedResult,
    Command.SET_FINGER_CURRENT: SetFingerCurrentResult,
    Command.MOVE_FINGERS_HOME: MoveFingersHomeResult,
}


def parse_parameters(command: Command, raw_parameters: dict[str, Any] | None) -> BaseModel:
    model_cls = PARAMETER_MODEL_BY_COMMAND[command]
    payload = raw_parameters or {}
    return model_cls.model_validate(payload)


def parse_result(command: Command, raw_result: dict[str, Any]) -> BaseModel:
    model_cls = RESULT_MODEL_BY_COMMAND[command]
    return model_cls.model_validate(raw_result)


def result_to_dict(result: BaseModel | dict[str, Any] | None) -> dict[str, Any] | None:
    if result is None:
        return None
    if isinstance(result, BaseModel):
        return result.model_dump(mode="json")
    return result


def ok_response(request_id: str, result: BaseModel | dict[str, Any] | None) -> ResponseMessage:
    return ResponseMessage(
        request_id=request_id,
        status="ok",
        result=result_to_dict(result),
        error=None,
    )


def fail_response(request_id: str, code: str, message: str) -> ResponseMessage:
    return ResponseMessage(
        request_id=request_id,
        status="fail",
        result=None,
        error=ErrorPayload(code=code, message=message),
    )


def decode_request_json(raw: str) -> RequestMessage:
    return RequestMessage.model_validate_json(raw)


def decode_response_json(raw: str) -> ResponseMessage:
    return ResponseMessage.model_validate_json(raw)


def encode_response_json(response: ResponseMessage) -> str:
    return response.model_dump_json()


def encode_request_json(request: RequestMessage) -> str:
    return request.model_dump_json()


__all__ = [
    "Command",
    "FingerName",
    "ValidationError",
    "ErrorPayload",
    "RequestMessage",
    "ResponseMessage",
    "GetDeviceStateParams",
    "MoveFingersHomeParams",
    "SetFingerPositionParams",
    "SetFingerSpeedParams",
    "SetFingerCurrentParams",
    "FingerState",
    "DeviceStateResult",
    "SetFingerPositionResult",
    "SetFingerSpeedResult",
    "SetFingerCurrentResult",
    "MoveFingersHomeResult",
    "parse_parameters",
    "parse_result",
    "result_to_dict",
    "ok_response",
    "fail_response",
    "decode_request_json",
    "decode_response_json",
    "encode_request_json",
    "encode_response_json",
]
