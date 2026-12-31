"""Run with the zip's own Python on Windows: starts the demo, presses his keys, saves screenshots."""
import ctypes
import subprocess
import sys
import time
from pathlib import Path

import mss
import mss.tools

APP, SHOTS = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
SHOTS.mkdir(exist_ok=True)


def shot(name):
    with mss.mss() as screen:
        picture = screen.grab(screen.monitors[1])
        mss.tools.to_png(picture.rgb, picture.size, output=str(SHOTS / f"{name}.png"))
        return picture.rgb


def press(code):
    ctypes.windll.user32.keybd_event(code, 0, 0, 0)
    time.sleep(0.1)
    ctypes.windll.user32.keybd_event(code, 0, 2, 0)
    time.sleep(2)


subprocess.check_call([sys.executable, "-c", "import live_api as a; a.sync_hero_portraits(); a.sync_item_icons(verbose=False)"], cwd=APP)
before = shot("0-before")
app = subprocess.Popen([sys.executable, "overlay.py", "--demo"], cwd=APP)
time.sleep(20)
seen = [before, shot("1-started")]
for name, code in (("2-F9", 0x78), ("3-F6", 0x75), ("4-F8", 0x77)):
    press(code)
    seen.append(shot(name))
alive = app.poll() is None
app.kill()
log = APP / "overlay_errors.log"
errors = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
print("still running:", alive, "| each step changed the screen:", [a != b for a, b in zip(seen, seen[1:])])
print(errors)
sys.exit(0 if alive and not errors and all(a != b for a, b in zip(seen, seen[1:])) else 1)
