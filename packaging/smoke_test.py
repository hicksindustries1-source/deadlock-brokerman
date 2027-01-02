"""Run with the zip's own Python on Windows: checks every piece, starts the demo, presses his keys, saves screenshots."""
import ctypes
import faulthandler
import subprocess
import sys
import time
from pathlib import Path

import mss
import mss.tools

ROOT, SHOTS = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
APP = ROOT / "app"
SHOTS.mkdir(exist_ok=True)
faulthandler.dump_traceback_later(270, exit=True)  # says where it hangs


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


PIECES = """
import sys, PyQt6.QtWidgets, live_api, launcher, broker_ears, numpy
import winreg, broker_season
with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\\CurrentControlSet\\Control\\TimeZoneInformation") as key:
    zone = winreg.QueryValueEx(key, "TimeZoneKeyName")[0]
print(f"::notice::time zone {zone!r}, southern: {broker_season.is_south()}, season: {broker_season.current()}", file=sys.stderr, flush=True)
assert not broker_season.is_south()
from PIL import Image, ImageDraw, ImageFont
picture = Image.new("L", (900, 120), 255)
ImageDraw.Draw(picture).text((20, 20), "MATCH 12345678", font=ImageFont.truetype("assets/fonts/Laila-SemiBold.ttf", 48), fill=0)
assert "12345678" in live_api.read_text(picture), "screen text"
broker_ears.Speech().words(numpy.zeros(16000, dtype=numpy.float32))
assert "Everything is here" in launcher.look_at_voice()[1], "voice"
assert launcher.look_at_pictures()[0] == launcher.NEEDED, "pictures before"
launcher.get_pictures(print)
assert launcher.look_at_log()[0] == launcher.NEEDED and launcher.look_at_words()[0] == launcher.OPTIONAL
"""
subprocess.check_call([sys.executable, "-c", PIECES], cwd=APP)
SOUND = """
import sys, winsound, broker_sound
wav = broker_sound.make_wav("Hey!", 0.2)
assert wav[:4] == b"RIFF" and len(wav) > 10000, "his boop is empty"
try:
    broker_sound._play(wav)
    heard = "played"
except RuntimeError as e:  # a PC without speakers. Any other error is ours
    heard = f"no speakers here: {e}"
broker_sound._play = lambda wav: (_ for _ in ()).throw(RuntimeError("no speakers"))
broker_sound.VOICE.say("Hey!")
import time; time.sleep(1)
assert broker_sound.VOICE._told and broker_sound.VOICE._thread.is_alive(), "no speakers must not end his voice"
print(f"::notice::sound: {heard}", file=sys.stderr, flush=True)
"""
subprocess.run([sys.executable, "-c", SOUND], cwd=APP, check=True, timeout=60)
before = shot("0-before")
window = subprocess.Popen([sys.executable, str(APP / "launcher.py")])
time.sleep(12)
setup_window = shot("1-setup")
assert setup_window != before and window.poll() is None, "the setup window did not open"
window.kill()
time.sleep(1)
subprocess.check_call([str(ROOT / "Deadlock Brokerman.exe"), "--demo"], cwd=ROOT)
# A slow machine gets its time: keys pressed before he is up would be lost. How long he took is in the notice.
began = time.monotonic()
started = APP / "overlay_start.log"
while time.monotonic() - began < 90 and not (started.exists() and "He is up." in started.read_text(encoding="utf-8", errors="replace")):
    time.sleep(0.5)
print(f"::notice::demo up after {time.monotonic() - began:.0f} s")
time.sleep(12)
seen = [before, shot("1-started")]
for name, code in (("2-F9", 0x78), ("2-F11", 0x7A), ("3-F6", 0x75), ("4-F8", 0x77)):
    press(code)
    seen.append(shot(name))
names = subprocess.run(
    ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Process).CommandLine"], capture_output=True, text=True).stdout
alive = "overlay.py" in names
if "launcher.py" in names:
    print("::error::the setup window opened instead of the demo, or he took over 90 seconds")
log = APP / "overlay_errors.log"
errors = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
print("still running:", alive, "| each step changed the screen:", [a != b for a, b in zip(seen, seen[1:])])
print(errors, (APP / "overlay_start.log").read_text(encoding="utf-8", errors="replace"))
for line in subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
                            "? { $_.CommandLine -match 'overlay.py|launcher.py' } | % ProcessId"], capture_output=True, text=True).stdout.split():
    subprocess.run(["taskkill", "/F", "/T", "/PID", line], capture_output=True)
sys.exit(0 if alive and not errors and all(a != b for a, b in zip(seen, seen[1:])) else 1)
