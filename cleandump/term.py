"""Raw keyboard input and full-screen drawing for POSIX terminals and the Windows console."""

from __future__ import annotations

import os
import shutil
import sys
import time

ESC_MAP = {
    b"[A": "up", b"[B": "down", b"[C": "right", b"[D": "left",
    b"OA": "up", b"OB": "down", b"OC": "right", b"OD": "left",
    b"[H": "home", b"[F": "end", b"OH": "home", b"OF": "end",
    b"[1~": "home", b"[4~": "end", b"[7~": "home", b"[8~": "end",
    b"[5~": "pgup", b"[6~": "pgdn", b"[3~": "delete",
}
WIN_MAP = {"H": "up", "P": "down", "K": "left", "M": "right", "G": "home", "O": "end",
           "I": "pgup", "Q": "pgdn", "S": "delete"}


def supports_unicode() -> bool:
    enc = (getattr(sys.stdout, "encoding", "") or "").lower()
    return "utf" in enc


class Terminal:
    def __init__(self):
        self.windows = os.name == "nt"
        self._old = None

    def __enter__(self):
        if self.windows:
            self._enable_vt()
        else:
            import termios
            import tty
            fd = sys.stdin.fileno()
            self._old = termios.tcgetattr(fd)
            tty.setcbreak(fd)
        self.write("\x1b[?1049h\x1b[?25l")
        self.flush()
        return self

    def __exit__(self, *exc):
        self.write("\x1b[0m\x1b[?25h\x1b[?1049l")
        self.flush()
        if not self.windows and self._old is not None:
            import termios
            termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, self._old)
        return False

    def _enable_vt(self):
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            h = k32.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            if k32.GetConsoleMode(h, ctypes.byref(mode)):
                k32.SetConsoleMode(h, mode.value | 0x0004)
            k32.SetConsoleOutputCP(65001)
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    def size(self) -> tuple[int, int]:
        s = shutil.get_terminal_size((100, 30))
        return max(40, s.columns), max(10, s.lines)

    def write(self, s: str) -> None:
        sys.stdout.write(s)

    def flush(self) -> None:
        sys.stdout.flush()

    def draw(self, lines: list[str]) -> None:
        buf = [f"\x1b[{i + 1};1H{line}\x1b[0m\x1b[K" for i, line in enumerate(lines)]
        self.write("".join(buf) + f"\x1b[{len(lines) + 1};1H\x1b[J")
        self.flush()

    def read_key(self, timeout: float | None = None) -> str | None:
        try:
            return self._read_win(timeout) if self.windows else self._read_posix(timeout)
        except KeyboardInterrupt:
            return "ctrl-c"

    def _read_posix(self, timeout):
        import select
        fd = sys.stdin.fileno()
        r, _, _ = select.select([fd], [], [], timeout)
        if not r:
            return None
        b = os.read(fd, 1)
        if not b:
            return "eof"
        if b == b"\x1b":
            seq = b""
            while True:
                r, _, _ = select.select([fd], [], [], 0.03)
                if not r:
                    break
                seq += os.read(fd, 1)
                if seq[:1] not in (b"[", b"O"):
                    break
                if len(seq) >= 2 and (seq[-1:].isalpha() or seq[-1:] == b"~"):
                    break
            return ESC_MAP.get(seq, "esc" if not seq else "unknown")
        if b in (b"\r", b"\n"):
            return "enter"
        if b in (b"\x7f", b"\x08"):
            return "backspace"
        if b == b"\x03":
            return "ctrl-c"
        if b == b"\t":
            return "tab"
        if b[0] < 0x20:
            return f"ctrl-{chr(b[0] + 96)}"
        n = 1 if b[0] < 0x80 else 2 if b[0] >> 5 == 0b110 else 3 if b[0] >> 4 == 0b1110 else 4
        while len(b) < n:
            b += os.read(fd, 1)
        return b.decode("utf-8", "replace")

    def _read_win(self, timeout):
        import msvcrt
        end = None if timeout is None else time.monotonic() + timeout
        while not msvcrt.kbhit():
            if end is not None and time.monotonic() > end:
                return None
            time.sleep(0.02)
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            return WIN_MAP.get(msvcrt.getwch(), "unknown")
        return {"\r": "enter", "\x08": "backspace", "\x1b": "esc", "\x03": "ctrl-c", "\t": "tab"}.get(ch, ch)


class FakeTerminal:
    """Scripted keys and recorded frames, for tests."""

    def __init__(self, keys, cols: int = 100, rows: int = 30):
        self.keys = list(keys)
        self.cols, self.rows = cols, rows
        self.frames: list[list[str]] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def size(self):
        return self.cols, self.rows

    def draw(self, lines):
        self.frames.append(list(lines))

    def write(self, s):
        pass

    def flush(self):
        pass

    def read_key(self, timeout=None):
        return self.keys.pop(0) if self.keys else "q"
