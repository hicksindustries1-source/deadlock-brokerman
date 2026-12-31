"""
Run with the zip's own Python on Windows, after smoke_test.py: with a stand-in game window, he gives the keyboard back
once the pointer leaves his panel, and keeps it while half a line is in his box.
"""
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

APP = Path(sys.argv[1]).resolve() / "app"
user32 = ctypes.windll.user32
user32.SetProcessDPIAware()
user32.GetForegroundWindow.restype = wintypes.HWND
GAME = """
import sys
from PyQt6.QtWidgets import QApplication, QLabel
app = QApplication(sys.argv)
game = QLabel("a stand-in for the game")
game.setWindowTitle("Deadlock")
game.showMaximized()
app.exec()
"""
CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def note(words):
    print("::notice::" + str(words).replace("\n", "%0A"), flush=True)


def fail(kind, error, _tb):
    print(f"::error::{kind.__name__}: {error}", flush=True)


def owner(window) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
    return pid.value


def windows(pid) -> list:
    """(height, window, left, top, right, bottom) of its visible windows, tallest first."""
    found = []

    def one(window, _):
        if owner(window) == pid and user32.IsWindowVisible(window):
            r = wintypes.RECT()
            user32.GetWindowRect(window, ctypes.byref(r))
            found.append((r.bottom - r.top, window, r.left, r.top, r.right, r.bottom))
        return True

    user32.EnumWindows(CALLBACK(one), 0)
    return sorted(found, reverse=True)


def click(x, y):
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.15)
    user32.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(4, 0, 0, 0, 0)
    time.sleep(0.5)


def tap(code):
    user32.keybd_event(code, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(code, 0, 2, 0)
    time.sleep(0.05)


def front() -> int:
    return owner(user32.GetForegroundWindow())


def back_after(limit) -> float | None:
    start = time.monotonic()
    while time.monotonic() - start < limit:
        if front() == game.pid:
            return round(time.monotonic() - start, 2)
        time.sleep(0.05)
    return None


sys.excepthook = fail
subprocess.run(["powershell", "-NoProfile", "-Command",
                "Get-CimInstance Win32_Process | ? { $_.CommandLine -like '*overlay.py*' -and $_.Name -like 'py*' } | % { Stop-Process -Id $_.ProcessId -Force }"])
time.sleep(2)
game = subprocess.Popen([sys.executable, "-c", GAME])
time.sleep(4)
him = subprocess.Popen([sys.executable, "overlay.py", "--demo"], cwd=APP)
try:
    time.sleep(25)
    assert him.poll() is None and game.poll() is None, "one of them did not stay open"
    away = (20, user32.GetSystemMetrics(1) - 120)
    click(*away)
    assert front() == game.pid, "the stand-in game did not come to the front"
    tap(0x77)  # F8
    time.sleep(2)
    height, panel, left, top, right, bottom = windows(him.pid)[0]
    width = right - left
    note(f"his panel: {width} x {height} at {left}, {top}; in front after F8: {'game' if front() == game.pid else 'him'}")
    assert height > 300, "his panel did not open"
    assert not (left <= away[0] <= right and top <= away[1] <= bottom), "the resting place lies on his panel"

    if front() != game.pid:
        click(*away)
    time.sleep(1)  # he notes who was in front
    click(left + width * 0.5, top + height * 0.245)
    assert front() == him.pid, "a click did not give him the keyboard"
    time.sleep(3)
    stayed = front() == him.pid
    user32.SetCursorPos(*away)
    back = back_after(10)
    note(f"pointer on his panel for 3 s: he {'keeps' if stayed else 'loses'} the keyboard; pointer off: the game has it back after {back} s")

    if back is None:
        click(*away)
    time.sleep(1)
    click(left + width * 0.38, top + height * 0.915)
    assert front() == him.pid, "a click in his box did not give him the keyboard"
    for letter in "GOING TO":
        tap(ord(letter))
    user32.SetCursorPos(*away)
    half = back_after(25)
    note(f"half a line in his box, pointer off: the game has it back after {half} s")
    assert stayed and back is not None and back < 2, f"the keyboard went back after {back} s"
    assert half is None or half >= 10, f"he lost the keyboard after {half} s, in the middle of a line"
    assert him.poll() is None, "he did not survive it"
finally:
    him.kill()
    game.kill()
