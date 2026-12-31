"""
Run with the zip's own Python on Windows: python start_test.py FOLDER MODE [TIMES]
again   starts the demo TIMES times, closes it, and says how long he took and what went wrong
names   pictures, screen text, speech and (with "engine" as third word) the language model, from a folder with foreign letters
locked  a folder Windows does not let him write in: the window has to say so and stay open
"""
import ctypes
import faulthandler
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT, MODE = Path(sys.argv[1]).resolve(), sys.argv[2]
APP = ROOT / "app"
faulthandler.dump_traceback_later(1500, exit=True)
said = []


def note(words, kind="notice"):
    print(f"::{kind}::" + str(words).replace("%", "%25").replace("\r", "").replace("\n", "%0A"), flush=True)


def running() -> list[str]:
    listed = subprocess.run(["powershell", "-NoProfile", "-Command",
                             "Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | % { \"$($_.ProcessId) $($_.CommandLine)\" }"],
                            capture_output=True, text=True, errors="replace").stdout
    return [line for line in listed.splitlines() if "overlay.py" in line or "launcher.py" in line]


def close_all():
    for line in running():
        subprocess.run(["taskkill", "/F", "/T", "/PID", line.split()[0]], capture_output=True)


def windows() -> list[str]:
    found, user = [], ctypes.windll.user32
    kind = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def look(window, _):
        text = ctypes.create_unicode_buffer(200)
        user.GetWindowTextW(ctypes.c_void_p(window), text, 200)
        if user.IsWindowVisible(ctypes.c_void_p(window)) and "Brokerman" in text.value:
            found.append(text.value)
        return True

    user.EnumWindows(kind(look), None)
    return found


def read(name) -> str:
    try:
        return (APP / name).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def another_python() -> dict:
    """A PC where somebody else's Python and Qt have left their settings and a broken package."""
    mess = Path(os.environ["TEMP"]) / "other"
    users = Path(os.environ["APPDATA"]) / "Python" / "Python312" / "site-packages"
    for folder, name in ((mess, "numpy"), (users, "PyQt6")):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.py").write_text(f"raise ImportError('the wrong {name}')")
    return {**os.environ, "PYTHONPATH": str(mess), "QT_PLUGIN_PATH": str(mess), "QT_QPA_PLATFORM_PLUGIN_PATH": str(mess)}


def again(times: int, env=None) -> bool:
    good = True
    for turn in range(times):
        began = time.monotonic()
        subprocess.check_call(["cmd", "/c", "Try the demo.bat"], cwd=ROOT, env=env)
        up = 0.0
        while time.monotonic() - began < 60:
            now = running()
            if not up and any("overlay.py" in x for x in now):
                up = time.monotonic() - began
            if up and not any("launcher.py" in x for x in now):
                break
            time.sleep(0.5)
        done = time.monotonic() - began
        time.sleep(4)
        now = running()
        ok = len(now) == 1 and "overlay.py" in now[0] and not read("overlay_errors.log")
        good &= ok
        said.append(f"{turn}: {'ok' if ok else 'BAD'} overlay after {up:.1f} s, launcher gone after {done:.1f} s, {len(now)} left")
        if not ok:
            said.append(f"  running {now}\n  windows {windows()}\n  start log {read('overlay_start.log')[-1500:]}\n  errors {read('overlay_errors.log')[-1500:]}")
        close_all()
        time.sleep(1)
    return good


NAMES = """
import sys, time, traceback, numpy
def step(name, do):
    began = time.time()
    try: print(name, "->", do(), f"{time.time() - began:.1f} s", flush=True)
    except BaseException as e: print("BAD", name, "->", repr(e)[:600], flush=True)
import PyQt6.QtWidgets, live_api as l, launcher, broker_ears, broker_engine as e
from PIL import Image, ImageDraw, ImageFont
def text():
    picture = Image.new("L", (900, 120), 255)
    ImageDraw.Draw(picture).text((20, 20), "MATCH 12345678", font=ImageFont.truetype("assets/fonts/Laila-SemiBold.ttf", 48), fill=0)
    assert "12345678" in l.read_text(picture)
def pictures():
    launcher.get_pictures(lambda words: None)
    return launcher.look_at_pictures()[0]
def faces():
    reader = l.TopBarReader(); reader._load_templates()
    count = len(reader._bank['names']) if reader._bank else 0
    assert count > 30, count
    return count
def icons():
    count = len(l._load_item_templates(40))
    assert count > 100, count
    return count
def words():
    if len(sys.argv) < 2: return "skipped, only when asked for"
    launcher.get_words(lambda words: None)
    said = e.ENGINE.chat([{"role": "user", "content": "What is the capital of France? One sentence."}], 120)
    e.ENGINE.close()
    assert "paris" in said.lower(), said
    return said
step("folder", lambda: ascii(str(l.BASE_DIR)))
step("screen text", text)
step("pictures", pictures)
step("faces", faces)
step("icons", icons)
step("speech", lambda: broker_ears.Speech().words(numpy.zeros(16000, dtype=numpy.float32)))
step("microphone part", lambda: len(__import__("sounddevice").query_hostapis()))
step("shortcut", lambda: __import__("broker_mark").make_shortcut(l.BASE_DIR.parent).is_file())
step("words", words)
"""


def names() -> bool:
    done = subprocess.run([sys.executable, "-c", NAMES, *sys.argv[3:]], cwd=APP, capture_output=True, text=True, errors="replace")
    said.append(done.stdout + done.stderr[-1500:])
    return "BAD" not in done.stdout and "words ->" in done.stdout


def press_start():
    """The purple button sits in the bottom right corner of the setup window."""
    user, box = ctypes.windll.user32, (ctypes.c_long * 4)()
    window = user.FindWindowW(None, "Deadlock Brokerman")
    user.GetWindowRect(ctypes.c_void_p(window), box)
    user.SetForegroundWindow(ctypes.c_void_p(window))
    user.SetCursorPos(box[2] - 90, box[3] - 48)
    user.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.1)
    user.mouse_event(4, 0, 0, 0, 0)


def shot(name):
    import mss
    import mss.tools
    Path("shots").mkdir(exist_ok=True)
    with mss.mss() as screen:
        picture = screen.grab(screen.monitors[1])
        mss.tools.to_png(picture.rgb, picture.size, output=f"shots/{name}.png")


def locked() -> bool:
    him = subprocess.Popen([sys.executable.replace("python.exe", "pythonw.exe"), str(APP / "launcher.py")])
    time.sleep(12)
    open_before = him.poll() is None
    shot('locked-1')
    press_start()
    time.sleep(8)
    shot('locked-2')
    said.append(f"window open {open_before}, after pressing start {him.poll() is None}, windows {windows()}, running {len(running())}")
    good = open_before and him.poll() is None
    close_all()
    return good


try:
    fine = again(int(sys.argv[3])) & again(2, another_python()) if MODE == "again" else names() & again(1) if MODE == "names" else locked()
except Exception as error:
    fine = False
    said.append(repr(error))
note(f"{MODE}\n" + "\n".join(said), "notice" if fine else "error")
sys.exit(not fine)
