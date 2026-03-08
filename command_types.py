from __future__ import annotations

from enum import StrEnum


class Command(StrEnum):
    GET_DEVICE_STATE = "get_device_state"
    SET_FINGER_POSITION = "set_finger_position"
    SET_FINGER_SPEED = "set_finger_speed"
    SET_FINGER_CURRENT = "set_finger_current"
    MOVE_FINGERS_HOME = "move_fingers_home"


class FingerName(StrEnum):
    THUMB1 = "thumb1"
    THUMB2 = "thumb2"
    INDEX = "index"
    MIDDLE = "middle"
    RING = "ring"
    PINKY = "pinky"
