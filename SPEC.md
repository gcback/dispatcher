# 5지 로봇손 Dispatcher 설계 명세

## 1. 문서 목적
- 본 문서는 설계 단계 명세서이다.
- 구현 코드는 포함하지 않는다.
- 목표는 모듈 간 의존관계를 단순하게 유지하면서, WebSocket 기반 client/server dispatcher 구조를 정의하는 것이다.

## 2. 기술 스택
- Python 3.12+
- asyncio
- websockets
- python-dotenv
- pydantic (message schema/validation)
- typing.Protocol (command interface)

## 3. 시스템 개요
- server는 로봇손 제어 command를 받아 dispatcher로 처리한다.
- client는 단일 client 사용을 전제로 한다.
- 따라서 message에 `client_id`는 포함하지 않는다.
- server는 `.env` 설정으로 `mock` 또는 `real` command 구현체를 선택해 실행한다.
- server는 기동 시점에 디바이스를 1회 연결(open)하고, 종료 시점에 1회 해제(close)한다.
- server 프로세스는 단일 디바이스 연결 객체를 singleton으로 유지하며 모든 command 처리에 재사용한다.
- 디바이스 연결/상태 관리는 `DeviceRuntime/Monitor`(async task 기반)로 분리한다.

## 4. 모듈별 책임

### 4.1 `server.py`
- 독립 실행 가능한 WebSocket server 엔트리포인트
- 책임
  - 실행 인자/환경 설정 로드
  - `DeviceRuntime` 시작/종료 훅 호출 (startup/shutdown)
  - client 연결 수락 및 요청 message 수신
  - request validation 수행
  - command dispatcher를 통해 `DeviceRuntime`에 실행 위임
  - response message 송신
  - 연결/송신 오류 처리 및 리소스 정리
  - `.env` 플래그 기반 command message 로그 모드 제어
    - 기본: 요약 로그
    - verbose: request/response JSON pretty 출력
- 의존
  - `message.py`
  - `command_types.py`
  - `device_runtime.py`
  - `asyncio`, `websockets`, `python-dotenv`

### 4.2 `client.py`
- 독립 실행 가능한 WebSocket client 엔트리포인트
- 책임
  - URI 해석 (argv 1개 또는 `.env`의 `SERVER_URI`)
  - server와 WebSocket 연결 유지
  - `async_readline` 기반 인터랙티브 명령 입력 처리
  - `readline` 대기와 `websocket.wait_closed()` 동시 감시
  - 서버 종료 감지 시 입력 대기를 중단하고 즉시 종료
  - request message 생성/송신 및 response 수신/출력
  - `help/exit` 로컬 명령 처리
- 의존
  - `message.py`
  - `command_types.py`
  - `async_readline.py`
  - `asyncio`, `websockets`

### 4.3 `message.py`
- client/server 공통 message 타입 정의 모듈
- 책임
  - request/response schema 정의
  - schema validation
  - 직렬화/역직렬화 규약의 기준 제공
- 구현 기준
  - `pydantic` 모델 기반
  - `command` 필드는 `command_types.py`의 `Command` enum을 사용
  - 명령별 `parameters`/`result` 서브 모델 분리 가능

### 4.4 `commands_if.py`
- server가 사용하는 command 인터페이스 정의
- 책임
  - 지원 command method 시그니처 표준화
  - mock/real 구현체 교체 가능성 보장
- 구현 기준
  - `typing.Protocol` 사용
  - 비동기 method (`async`) 중심 계약
  - 외부 디바이스 API 결합은 구현체에서 처리

### 4.5 `command_types.py`
- command enum 전용 공용 타입 모듈
- 책임
  - client/server/message가 공유하는 command 식별자의 단일 원천 제공
  - enum 값 변경 시 영향 범위를 명확히 제한
- 구현 기준
  - `Enum` 또는 `StrEnum` 기반의 `Command` 정의
  - message schema의 `command` 필드에서 재사용

### 4.6 `mock_commands.py`
- `commands_if.py` Protocol을 따르는 mock 구현체
- 책임
  - 통신 기능 테스트용 동작 제공
  - 성능/부하 테스트를 위한 예측 가능한 응답 제공
  - 실제 장치 없이 command 흐름 검증 지원

### 4.7 `real_commands.py`
- `commands_if.py` Protocol을 따르는 real 구현체
- 책임
  - 외부 디바이스 API 호출로 실제 로봇손 제어 수행
  - 디바이스 반환값을 시스템 표준 response 형태로 변환
  - 구현체 내부 오류를 상위 정책에 맞춰 전달

### 4.8 `device_runtime.py`
- 디바이스 연결 singleton과 monitor task를 담당하는 런타임 모듈
- 책임
  - server startup 시 디바이스 open 1회 수행
  - server shutdown 시 디바이스 close 1회 수행
  - `execute(command, parameters)` 즉시 실행 경로 제공
  - 내부 `asyncio.Lock` 기반 최소 직렬화 보장
  - monitor task로 디바이스 health/state 감시
  - 디바이스 비정상 상태를 server에 전달
- 의존
  - `commands_if.py`
  - `message.py`
  - `command_types.py`
  - `asyncio`

## 5. 메시지 규약 (`message.py`)

## 5.1 Request message
- 필드
  - `request_id: str`
  - `command: Command` (`command_types.py`)
  - `parameters: object` (command별 파라미터 모델)
- 규칙
  - `request_id`는 client가 생성한다.
  - server는 `request_id`를 그대로 response에 반영한다.
  - 단일 client 구조이므로 `client_id`는 사용하지 않는다.

## 5.2 Response message
- 필드
  - `request_id: str`
  - `status: "ok" | "fail"`
  - `result: object | null`
  - `error: ErrorPayload | null`
- `ErrorPayload`
  - `code: str`
  - `message: str`
- 규칙
  - 성공 시 `status=ok`, `result` 채움, `error=null`
  - 실패 시 `status=fail`, `error` 채움, `result=null`

## 5.3 명령별 파라미터/결과 기준
- 공통 범위
  - 손가락별 `position/speed/current`: `0 ~ 1000`
- 손가락 식별
  - `thumb1`, `thumb2`, `index`, `middle`, `ring`, `pinky`

## 6. 지원 command 목록
- `get_device_state`
  - 결과: 손가락별 `position/speed/current`
- `set_finger_position`
- `set_finger_speed`
- `set_finger_current`
- `move_fingers_home`

## 7. 예외/오류 처리 규칙

## 7.1 정의
- `error`
  - 프로그램에서 나오지 말아야 할 치명 결함
  - 사용자 안내 후 리소스 정리, 프로그램 종료
- `exception`
  - 안내 후 계속 진행 가능하거나 상위 모듈 위임 가능한 상황

## 7.2 상황별 정책
- server/client run-time argument missing
  - `error`
- server startup 시 device open 실패
  - `error` (서버 시작 중단)
- client의 server 연결 시도 실패
  - `error`
- 연결 중 server 측 연결 종료 (client 관점)
  - `error`
- client -> server 통신 실패
  - `error`
- server에서 연결된 client의 연결 종료 감지
  - `exception` (안내 후 상위 처리 위임)
- server -> client 통신 실패
  - `exception` (안내 후 해당 client 리소스 정리, server는 계속 진행)
- server shutdown 시 device close 실패
  - `exception` (로그/정리 후 종료 지속)
- monitor가 device 비정상 상태 감지
  - runtime 상태를 `UNAVAILABLE`로 전환, 이후 요청은 `DEVICE_UNAVAILABLE` fail 응답

## 8. 설정 규약 (`.env`)
- `COMMANDS_IMPL=mock|real`
- `SERVER_HOST=<host>`
- `SERVER_PORT=<port>`
- `SERVER_LOG_JSON_VERBOSE=0|1` (`1`이면 command request/response를 JSON verbose 로그로 출력)
- `DEVICE_MONITOR_INTERVAL_MS=<interval>`
- `REAL_DEVICE_API_FACTORY=<module>:<factory>` (`COMMANDS_IMPL=real`일 때 필수)
- server는 시작 시 `COMMANDS_IMPL` 값을 읽어 구현체를 단일 선택한다.

## 9. 비기능 설계 원칙
- 구현 복잡도를 높이는 과도한 세부 오류처리는 본 단계에서 제외한다.
- 모듈 책임 분리를 우선한다.
- 교체 가능한 command 구현체 구조를 유지한다.

## 10. 의존관계 문서
- 모듈/메시지/커맨드 의존관계는 `dependency.md`를 기준으로 한다.

## 10.1 `command_types.py` 인터페이스 초안 (코드 없는 시그니처 표)

| 타입명 | 값 | 설명 |
|---|---|---|
| `Command` | `get_device_state` | 장치 상태 조회 |
| `Command` | `set_finger_position` | 손가락 position 설정 |
| `Command` | `set_finger_speed` | 손가락 speed 설정 |
| `Command` | `set_finger_current` | 손가락 current 설정 |
| `Command` | `move_fingers_home` | 기본 위치 이동 |

## 11. `message.py` 인터페이스 초안 (코드 없는 시그니처 표)

| 모델명 | 필드 | 타입 | 필수 | 제약/설명 |
|---|---|---|---|---|
| `FingerName` | 값 집합 | `str enum` | Y | `thumb1`, `thumb2`, `index`, `middle`, `ring`, `pinky` |
| `ErrorPayload` | `code` | `str` | Y | 오류 코드 |
| `ErrorPayload` | `message` | `str` | Y | 사용자 안내 메시지 |
| `RequestMessage` | `request_id` | `str` | Y | 요청-응답 상관관계 키 |
| `RequestMessage` | `command` | `Command` | Y | `command_types.py`에서 정의한 실행 명령 |
| `RequestMessage` | `parameters` | `object` | Y | 명령별 파라미터 모델(아래 참조) |
| `ResponseMessage` | `request_id` | `str` | Y | 요청 `request_id` 그대로 반영 |
| `ResponseMessage` | `status` | `\"ok\" \\| \"fail\"` | Y | 처리 결과 상태 |
| `ResponseMessage` | `result` | `object \\| null` | Y | 성공 시 결과 모델 |
| `ResponseMessage` | `error` | `ErrorPayload \\| null` | Y | 실패 시 오류 정보 |

### 11.1 Command별 `parameters` 모델 시그니처

| Command | Parameters 모델명 | 필드 | 타입 | 제약/설명 |
|---|---|---|---|---|
| `get_device_state` | `GetDeviceStateParams` | - | - | 파라미터 없음 |
| `set_finger_position` | `SetFingerPositionParams` | `finger` | `FingerName` | 대상 손가락 |
| `set_finger_position` | `SetFingerPositionParams` | `value` | `int` | `0~1000` |
| `set_finger_speed` | `SetFingerSpeedParams` | `finger` | `FingerName` | 대상 손가락 |
| `set_finger_speed` | `SetFingerSpeedParams` | `value` | `int` | `0~1000` |
| `set_finger_current` | `SetFingerCurrentParams` | `finger` | `FingerName` | 대상 손가락 |
| `set_finger_current` | `SetFingerCurrentParams` | `value` | `int` | `0~1000` |
| `move_fingers_home` | `MoveFingersHomeParams` | - | - | 파라미터 없음 |

### 11.2 Command별 `result` 모델 시그니처

| Command | Result 모델명 | 필드 | 타입 | 제약/설명 |
|---|---|---|---|---|
| `get_device_state` | `DeviceStateResult` | `fingers` | `list[FingerState]` | 6개 손가락 채널 상태 |
| `set_finger_position` | `SetFingerPositionResult` | `applied` | `bool` | 반영 여부 |
| `set_finger_position` | `SetFingerPositionResult` | `finger` | `FingerName` | 대상 손가락 |
| `set_finger_position` | `SetFingerPositionResult` | `value` | `int` | 반영값 `0~1000` |
| `set_finger_speed` | `SetFingerSpeedResult` | `applied` | `bool` | 반영 여부 |
| `set_finger_speed` | `SetFingerSpeedResult` | `finger` | `FingerName` | 대상 손가락 |
| `set_finger_speed` | `SetFingerSpeedResult` | `value` | `int` | 반영값 `0~1000` |
| `set_finger_current` | `SetFingerCurrentResult` | `applied` | `bool` | 반영 여부 |
| `set_finger_current` | `SetFingerCurrentResult` | `finger` | `FingerName` | 대상 손가락 |
| `set_finger_current` | `SetFingerCurrentResult` | `value` | `int` | 반영값 `0~1000` |
| `move_fingers_home` | `MoveFingersHomeResult` | `homed` | `bool` | 기본 위치 이동 완료 여부 |

`FingerState` 모델 필드:
- `finger: FingerName`
- `position: int (0~1000)`
- `speed: int (0~1000)`
- `current: int (0~1000)`

## 12. `commands_if.py` 인터페이스 초안 (코드 없는 시그니처 표)

### 12.1 Protocol 이름
- `RobotHandCommands`

### 12.2 Method 시그니처 표

| Method | 입력 파라미터 | 반환 타입 | 설명 |
|---|---|---|---|
| `get_device_state` | 없음 | `DeviceStateResult` | 손가락 상태 조회 |
| `set_finger_position` | `finger: FingerName`, `value: int` | `SetFingerPositionResult` | 손가락 위치 설정 (`0~1000`) |
| `set_finger_speed` | `finger: FingerName`, `value: int` | `SetFingerSpeedResult` | 손가락 속도 설정 (`0~1000`) |
| `set_finger_current` | `finger: FingerName`, `value: int` | `SetFingerCurrentResult` | 손가락 전류/세기 설정 (`0~1000`) |
| `move_fingers_home` | 없음 | `MoveFingersHomeResult` | 손가락 기본 위치 이동 |

### 12.3 인터페이스 계약 규칙
- 모든 method는 비동기(`async`) 계약으로 정의한다.
- 입력 값 범위 검증(`0~1000`) 실패 시 구현체는 예외를 발생시키고, server가 `fail` 응답으로 변환한다.
- 구현체(`mock_commands.py`, `real_commands.py`)는 동일한 method 시그니처를 유지해야 한다.
- device open/close는 Protocol 외부이며, `DeviceRuntime` startup/shutdown 내부 메서드에서만 수행한다.

## 13. `DeviceRuntime/Monitor` 설계

### 13.1 목표
- 디바이스 연결 singleton 관리와 command 실행 경로를 server 통신 경로에서 분리한다.
- 모듈 의존성과 동기화 복잡도를 최소화한다.

### 13.2 구성 요소
- `DeviceRuntime`
  - `start()`: 디바이스 open, monitor task 시작
  - `stop()`: monitor task 종료, 디바이스 close
  - `execute(command, parameters)`: server가 받은 command를 즉시 실행
- `DeviceMonitor` (runtime 내부 task)
  - 주기 health check 또는 상태 점검 (`DEVICE_MONITOR_INTERVAL_MS > 0`일 때 활성)
  - 비정상 감지 시 runtime 상태를 `UNAVAILABLE`로 전환

### 13.3 상태 모델
- `INIT`: runtime 초기화 전
- `STARTING`: open 및 task 시작 중
- `READY`: command 처리 가능
- `UNAVAILABLE`: device 이상으로 제어 불가
- `STOPPING`: 종료 처리 중
- `STOPPED`: 종료 완료

### 13.4 동기화 원칙
- 서버는 `execute(...)` API만 호출한다.
- `execute(...)`는 내부 락(`asyncio.Lock`)으로 실행 경로를 최소 직렬화한다.
- 별도 worker/queue 계층은 두지 않는다.

### 13.5 의존성 원칙
- `server.py -> device_runtime.py -> commands_if.py`
- `server.py -> (mock_commands.py | real_commands.py)` (구현체 선택/주입)
- `message.py`, `command_types.py`는 공용 타입 모듈로 server와 runtime에서 참조한다.
- `server.py`는 디바이스 구현 상세를 직접 참조하지 않는다.
