# Dependency Diagram (SPEC 기준)

- 단일 client 구조: message에 `client_id` 없음
- 공용 enum: `command_types.py`에서 `Command`, `FingerName` 관리
- `device open/close`는 외부 command가 아니라 `DeviceRuntime` startup/shutdown 내부 동작

## 1) Module Dependency

```mermaid
graph TD
    subgraph Entrypoints
        CLIENT["client.py"]
        SERVER["server.py"]
    end

    subgraph IOHelpers
        AR["async_readline.py<br/>readline_async(stop_event)"]
    end

    subgraph SharedTypes
        CT["command_types.py<br/>Command, FingerName"]
    end

    subgraph ProtocolModels
        MSG["message.py<br/>Pydantic message models"]
    end

    subgraph DeviceRuntimeLayer
        DR["device_runtime.py<br/>DeviceRuntime"]
        IF["commands_if.py<br/>RobotHandCommands Protocol"]
    end

    subgraph Implementations
        MOCK["mock_commands.py<br/>MockCommands"]
        REAL["real_commands.py<br/>RealCommands"]
    end

    subgraph RuntimeConfig
        ENV[".env<br/>COMMANDS_IMPL, SERVER_LOG_JSON_VERBOSE, DEVICE_MONITOR_INTERVAL_MS"]
    end

    subgraph ExternalLibraries
        ASYNC["asyncio"]
        WS["websockets"]
        DOTENV["python-dotenv"]
        PYD["pydantic"]
        TYP["typing.Protocol"]
        THR["threading"]
    end

    CLIENT --> MSG
    CLIENT --> CT
    CLIENT --> AR
    CLIENT --> ASYNC
    CLIENT --> WS
    CLIENT --> THR

    SERVER --> MSG
    SERVER --> CT
    SERVER --> DR
    SERVER --> MOCK
    SERVER --> REAL
    SERVER --> ENV
    SERVER --> ASYNC
    SERVER --> WS
    SERVER --> DOTENV

    MSG --> CT
    MSG --> PYD

    DR --> IF
    DR --> CT
    DR --> MSG
    DR --> ASYNC

    IF --> MSG
    IF --> CT
    IF --> TYP

    MOCK --> IF
    MOCK --> MSG
    MOCK --> CT

    REAL --> IF
    REAL --> MSG
    REAL --> CT
```

## 2) Key Class and Type Dependency

```mermaid
classDiagram
    class Command {
        <<enumeration>>
        get_device_state
        set_finger_position
        set_finger_speed
        set_finger_current
        move_fingers_home
    }

    class FingerName {
        <<enumeration>>
        thumb1
        thumb2
        index
        middle
        ring
        pinky
    }

    class RuntimeState {
        <<enumeration>>
        INIT
        STARTING
        READY
        UNAVAILABLE
        STOPPING
        STOPPED
    }

    class ErrorPayload {
        code: str
        message: str
    }

    class RequestMessage {
        request_id: str
        command: Command
        parameters: object
    }

    class ResponseMessage {
        request_id: str
        status: str
        result: object_or_null
        error: ErrorPayload_or_null
    }

    class SetFingerPositionParams {
        finger: FingerName
        value_0_to_1000: int
    }

    class SetFingerSpeedParams {
        finger: FingerName
        value_0_to_1000: int
    }

    class SetFingerCurrentParams {
        finger: FingerName
        value_0_to_1000: int
    }

    class FingerState {
        finger: FingerName
        position_0_to_1000: int
        speed_0_to_1000: int
        current_0_to_1000: int
    }

    class DeviceStateResult {
        fingers: FingerState[]
    }

    class RobotHandCommands {
        <<Protocol>>
        +get_device_state()
        +set_finger_position(finger, value)
        +set_finger_speed(finger, value)
        +set_finger_current(finger, value)
        +move_fingers_home()
    }

    class DeviceRuntime {
        +start()
        +stop()
        +execute(command, parameters)
    }

    class DeviceMonitor {
        +run_loop()
    }

    class MockCommands
    class RealCommands
    class ServerApp
    class ClientApp
    class AsyncReadline {
        +readline_async(stop_event)
    }

    RequestMessage --> Command
    ResponseMessage o-- ErrorPayload

    SetFingerPositionParams --> FingerName
    SetFingerSpeedParams --> FingerName
    SetFingerCurrentParams --> FingerName
    FingerState --> FingerName
    DeviceStateResult *-- FingerState

    DeviceRuntime --> RuntimeState
    DeviceRuntime *-- DeviceMonitor
    DeviceRuntime --> RobotHandCommands

    MockCommands ..|> RobotHandCommands
    RealCommands ..|> RobotHandCommands

    ServerApp ..> DeviceRuntime
    ServerApp ..> RequestMessage
    ServerApp ..> ResponseMessage

    ClientApp ..> RequestMessage
    ClientApp ..> ResponseMessage
    ClientApp ..> AsyncReadline
```
