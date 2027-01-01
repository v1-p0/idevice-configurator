# ABOUTME: Runs a command in a hidden console of Windows and prints the lines on its screen as JSON, for the tests.
# ABOUTME: Usage: python console.py COLUMNS KEYS COMMAND [ARGUMENT ...]. KEYS are pressed before the command starts.
import ctypes
import json
import os
import subprocess
import sys

BUFFER = (400, 3000)  # wider than the window, so that a long line stays one line

if sys.platform == "win32":
    import msvcrt
    from ctypes import wintypes

    class Position(ctypes.Structure):
        _fields_ = (("X", ctypes.c_short), ("Y", ctypes.c_short))

    class KeyEvent(ctypes.Structure):
        _fields_ = (
            ("EventType", wintypes.WORD),
            ("KeyDown", wintypes.BOOL),
            ("RepeatCount", wintypes.WORD),
            ("VirtualKeyCode", wintypes.WORD),
            ("VirtualScanCode", wintypes.WORD),
            ("Char", wintypes.WCHAR),
            ("ControlKeyState", wintypes.DWORD),
        )

    class ScreenInfo(ctypes.Structure):
        _fields_ = (
            ("Size", Position),
            ("Cursor", Position),
            ("Attributes", wintypes.WORD),
            ("Window", wintypes.SMALL_RECT),
            ("MaximumWindow", Position),
        )

    def main(columns: int, keys: str, command: list[str]) -> None:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)

        def check(result: int) -> None:
            if not result:
                raise ctypes.WinError(ctypes.get_last_error())

        # Not open(), because Python opens a console only for reading or only for writing.
        screen, keyboard = os.open("CONOUT$", os.O_RDWR), os.open("CONIN$", os.O_RDWR)
        output = wintypes.HANDLE(msvcrt.get_osfhandle(screen))
        check(kernel.SetConsoleWindowInfo(output, True, ctypes.byref(wintypes.SMALL_RECT(0, 0, 9, 9))))
        check(kernel.SetConsoleScreenBufferSize(output, Position(*BUFFER)))
        check(kernel.SetConsoleWindowInfo(output, True, ctypes.byref(wintypes.SMALL_RECT(0, 0, columns - 1, 9))))
        written = wintypes.DWORD()
        for key in keys:
            event = KeyEvent(1, True, 1, 0, 0, key, 0)
            handle = wintypes.HANDLE(msvcrt.get_osfhandle(keyboard))
            check(kernel.WriteConsoleInputW(handle, ctypes.byref(event), 1, ctypes.byref(written)))
        status = subprocess.run(command, stdin=keyboard, stdout=screen, stderr=screen, check=False).returncode
        info = ScreenInfo()
        check(kernel.GetConsoleScreenBufferInfo(output, ctypes.byref(info)))
        lines: list[str] = []
        text = ctypes.create_unicode_buffer(BUFFER[0])
        for row in range(info.Cursor.Y + 1):
            place = Position(0, row)
            check(kernel.ReadConsoleOutputCharacterW(output, text, BUFFER[0], place, ctypes.byref(written)))
            lines.append(ctypes.wstring_at(text, written.value).rstrip())
        print(json.dumps({"status": status, "lines": lines[:-1] if not lines[-1] else lines}))

    if __name__ == "__main__":
        # The terminal of the tests must not decide the width.
        os.environ.pop("COLUMNS", None)
        main(int(sys.argv[1]), sys.argv[2], sys.argv[3:])
