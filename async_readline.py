"""
async_readline.py — 논블럭킹 콘솔 입력 공용 유틸리티
=====================================================

■ 개요
    동기식 input() / sys.stdin.readline() 대신 asyncio 이벤트 루프를
    블럭하지 않는 비동기 readline을 제공합니다.
    한글(CJK) 입력 시 백스페이스 컬럼 폭 보정, UTF-8 멀티바이트
    경계 처리, IME 이스케이프 시퀀스 소비를 모두 내장합니다.

■ 제공 API
    await readline_async() → str | None
        프롬프트 없이 입력된 문자열만 반환합니다.
        프롬프트가 필요하면 호출 전 직접 출력하십시오.

■ 인터럽트 처리 정책
    Ctrl+C  (SIGINT,  0x03) → None 반환. 예외 없이 조용히 종료.
    Ctrl+D  (EOF,     0x04) → None 반환.
    OSError (파이프/FD 끊김) → None 반환.
    호출자는 반환값이 None이면 입력 루프를 종료하면 됩니다.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
사용 사례 1 ─ 기본 비동기 입력 (프롬프트는 호출자가 출력)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    import asyncio
    from async_readline import readline_async

    async def main():
        while True:
            print("> ", end="", flush=True)
            line = await readline_async()
            if line is None or line == "q":
                break
            print(f"입력: {line!r}")

    asyncio.run(main())

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
사용 사례 2 ─ 다른 비동기 태스크와 동시 실행
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    import asyncio
    from async_readline import readline_async

    async def background_worker():
        for i in range(100):
            await asyncio.sleep(1)
            print(f"\r[워커] {i}초 경과  ", end="", flush=True)

    async def main():
        worker = asyncio.create_task(background_worker())

        while True:
            print("\ncmd> ", end="", flush=True)
            input_task = asyncio.create_task(readline_async())

            done, _ = await asyncio.wait(
                [input_task, worker],
                return_when=asyncio.FIRST_COMPLETED,
            )

            if worker in done:          # 워커가 먼저 끝난 경우
                input_task.cancel()
                print("\n[워커 종료]")
                break

            line = input_task.result()  # 입력이 먼저 완료
            if line is None or line == "exit":
                worker.cancel()
                break
            print(f"명령: {line!r}")

    asyncio.run(main())

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
사용 사례 3 ─ MQTT / WebSocket 수신 큐와 병행
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    import asyncio
    from async_readline import readline_async

    async def mqtt_receive_loop(queue: asyncio.Queue):
        \"\"\"외부 브로커에서 메시지를 받아 큐에 적재 (예시)\"\"\"
        for msg in ["msg1", "msg2", "msg3"]:
            await asyncio.sleep(2)
            await queue.put(msg)
        await queue.put(None)           # 종료 시그널

    async def main():
        queue: asyncio.Queue = asyncio.Queue()
        broker = asyncio.create_task(mqtt_receive_loop(queue))

        while True:
            print("mqtt> ", end="", flush=True)
            input_task = asyncio.create_task(readline_async())
            queue_task = asyncio.create_task(queue.get())

            done, pending = await asyncio.wait(
                [input_task, queue_task],
                return_when=asyncio.FIRST_COMPLETED,
            )
            for t in pending:
                t.cancel()

            if queue_task in done:
                msg = queue_task.result()
                if msg is None:
                    print("\n[브로커 종료]")
                    break
                print(f"\n[수신] {msg}")
                continue

            if input_task in done:
                line = input_task.result()
                if line in (None, "exit"):
                    broker.cancel()
                    break
                print(f"[발행] {line!r}")

    asyncio.run(main())

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
주의사항
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    - Linux / macOS 전용입니다. (termios 의존)
    - Windows는 msvcrt.getwch() 또는 windows-curses 로 대체 필요합니다.
    - readline_async()는 내부적으로 run_in_executor(스레드)를 사용합니다.
      동시에 여러 곳에서 호출하면 터미널 raw mode 충돌이 발생합니다.
      한 번에 하나의 입력 태스크만 생성하십시오.
"""

import asyncio
import os
import select
import sys
import termios
import threading
import tty
import unicodedata
from typing import Optional


# ── 내부 헬퍼 ─────────────────────────────────────────────────────────────

def _char_display_width(ch: str) -> int:
    """
    유니코드 East Asian Width 기준으로 터미널 출력 컬럼 수를 반환합니다.

    한글(Hangul) / CJK 문자 = 2컬럼
    ASCII 및 일반 라틴 문자  = 1컬럼

    unicodedata.east_asian_width() 반환값:
        'W'(Wide), 'F'(Fullwidth) → 2컬럼
        'N', 'Na', 'H', 'A'      → 1컬럼
    """
    return 2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1


def _erase_char(ch: str) -> None:
    """
    이미 출력된 문자 ch를 터미널에서 시각적으로 지웁니다.

    동작 순서:
        1. \b * width  → 커서를 문자 폭만큼 왼쪽으로 이동
        2. ' ' * width → 공백으로 덮어쓰기
        3. \b * width  → 커서를 다시 왼쪽으로 복원

    일반 \b 하나는 1컬럼만 이동하므로 2컬럼인 한글은
    \b 두 개가 필요합니다.
    """
    w = _char_display_width(ch)
    sys.stdout.write('\b' * w + ' ' * w + '\b' * w)
    sys.stdout.flush()


def _consume_escape_sequence(fd: int) -> None:
    """
    raw mode에서 \x1b 이후 이어지는 CSI / IME 이스케이프 시퀀스를 소비합니다.

    한글 IME는 조합 중간 상태를 업데이트할 때 \x1b[...m 등의 시퀀스를
    터미널에 직접 보내는 경우가 있습니다. raw mode에서 이를 그대로
    버퍼에 쌓으면 입력 내용이 깨집니다.

    종료 조건: CSI 종료 문자(0x40~0x7E 범위) 수신, 또는 읽기 실패(OSError).
    """
    try:
        while True:
            nb = os.read(fd, 1)
            if not nb:
                break
            if 0x40 <= nb[0] <= 0x7E:   # CSI 시퀀스 종료 문자
                break
    except OSError:
        pass


# ── 핵심: 동기 readline (스레드에서 실행됨) ───────────────────────────────

def _readline_blocking(stop_event: threading.Event | None = None) -> Optional[str]:
    """
    터미널을 raw mode로 전환하여 한 줄을 읽고 반환합니다.
    프롬프트 출력은 포함하지 않으며 입력된 문자열만 반환합니다.
    이 함수 자체는 동기(블럭킹)이며, run_in_executor()를 통해
    별도 스레드에서 실행되어 이벤트 루프를 블럭하지 않습니다.

    Returns:
        str  : 사용자가 Enter를 누른 줄 (빈 문자열 포함)
        None : Ctrl+C, EOF(Ctrl+D), OSError (파이프 / FD 강제 종료)
               — 모든 인터럽트는 예외 없이 None으로 통일합니다.
    """
    fd = sys.stdin.fileno()
    saved_attrs = termios.tcgetattr(fd)     # 현재 터미널 설정 저장

    buf: list[str] = []   # 완성된 유니코드 문자 목록
    byte_acc = b""        # UTF-8 불완전 바이트 누적 버퍼

    try:
        tty.setraw(fd)    # raw mode: 에코 끔, 라인 버퍼링 끔

        while True:
            if stop_event is not None and stop_event.is_set():
                return None

            try:
                ready, _, _ = select.select([fd], [], [], 0.1)
                if not ready:
                    continue
                b = os.read(fd, 1)
            except OSError:
                return None

            if not b:
                return None     # EOF

            # ── Enter (CR 또는 LF) ────────────────────────────────────────
            if b in (b'\r', b'\n'):
                sys.stdout.write('\r\n')
                sys.stdout.flush()
                return ''.join(buf)

            # ── Ctrl+C (SIGINT 0x03) ──────────────────────────────────────
            #
            #   raw mode에서는 커널의 SIGINT 처리가 비활성화되므로
            #   0x03 바이트가 그대로 전달됩니다.
            #   KeyboardInterrupt를 raise하면 run_in_executor 스레드에서
            #   asyncio Future 예외로 래핑되어 await 지점에서 다시 터지고,
            #   호출자가 잡지 않으면 스택 트레이스가 출력됩니다.
            #   → None을 반환해 예외 없이 조용히 입력 루프를 끝냅니다.
            #
            if b == b'\x03':
                sys.stdout.write('\r\n')
                sys.stdout.flush()
                return None

            # ── Ctrl+D (EOF 시그널) ───────────────────────────────────────
            if b == b'\x04':
                sys.stdout.write('\r\n')
                sys.stdout.flush()
                return None

            # ── Backspace: DEL(0x7f) 또는 BS(0x08) ───────────────────────
            #
            #   문제: 한글은 2컬럼 문자이므로 \b 1개로는 반쪽만 지워짐.
            #         UTF-8 3바이트 중간에서 끊기면 버퍼 불일치 발생.
            #   해결: buf에서 완성된 유니코드 문자 단위로 pop() 후
            #         _erase_char()가 컬럼 폭에 맞게 커서를 이동.
            #
            if b in (b'\x7f', b'\x08'):
                if buf:
                    removed = buf.pop()
                    _erase_char(removed)
                byte_acc = b""  # 불완전 누적 바이트도 함께 초기화
                continue

            # ── IME / 터미널 이스케이프 시퀀스 소비 ──────────────────────
            #
            #   한글 IME는 조합 중 \x1b[...m 시퀀스를 보낼 수 있음.
            #   raw mode에서 무시하지 않으면 buf가 오염됨.
            #
            if b == b'\x1b':
                _consume_escape_sequence(fd)
                continue

            # ── UTF-8 멀티바이트 누적 및 디코딩 ─────────────────────────
            #
            #   한글 1자 = UTF-8 3바이트. os.read(1)로 1바이트씩 읽으므로
            #   완전한 코드포인트가 될 때까지 byte_acc에 누적.
            #   4바이트 초과 시 잘못된 시퀀스로 간주하고 버림.
            #
            byte_acc += b
            try:
                ch = byte_acc.decode('utf-8')
                byte_acc = b""

                # 출력 가능한 문자만 버퍼에 추가 (제어문자 제외)
                if unicodedata.category(ch)[0] != 'C':
                    buf.append(ch)
                    sys.stdout.write(ch)
                    sys.stdout.flush()

            except UnicodeDecodeError:
                if len(byte_acc) > 4:
                    byte_acc = b""  # 복구 불가 시퀀스 폐기

    finally:
        # 예외, 정상 반환 모두 터미널 원상복구 보장
        termios.tcsetattr(fd, termios.TCSADRAIN, saved_attrs)


# ── 공개 API ──────────────────────────────────────────────────────────────

async def readline_async(stop_event: threading.Event | None = None) -> Optional[str]:
    """
    논블럭킹 비동기 readline.

    프롬프트 출력 없이 입력된 문자열만 반환합니다.
    프롬프트가 필요하면 호출 전에 직접 출력하십시오:

        print("> ", end="", flush=True)
        line = await readline_async()

    asyncio 기본 executor(ThreadPoolExecutor)에서 _readline_blocking()을
    실행하므로 이벤트 루프를 블럭하지 않습니다.

    Args:
        stop_event: set() 되면 입력 대기를 중단하고 None을 반환합니다.

    Returns:
        str  : 입력된 줄 (Enter 제외). 빈 줄이면 ""
        None : Ctrl+C, EOF(Ctrl+D), 또는 FD 오류
               — 모든 인터럽트는 예외 없이 None으로 통일됩니다.
    """
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _readline_blocking, stop_event)
