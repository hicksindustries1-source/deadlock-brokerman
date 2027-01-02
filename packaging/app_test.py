"""
Run on Windows with the zip's own Python: python app_test.py SETUP_EXE PROGRAM_EXE [OLD_ZIP_FOLDER] [OLD_SETUP_EXE]
OLD_ZIP_FOLDER  a zip of an older version, unpacked: he moves from there with everything he remembers
OLD_SETUP_EXE   an older installer: the newer one goes over that, instead of over itself
What a player does who never saw GitHub: open the one file, press Start, install a newer one over him while he runs,
remove him again. And the program alone, as when it is opened inside the zip.
"""
import ctypes
import faulthandler
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

SETUP, PROGRAM = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
OLD_ZIP, OLD_SETUP = (Path(x).resolve() if x else None for x in (sys.argv[3:] + ["", ""])[:2])
HOME = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Deadlock Brokerman"
LINKS = [Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Deadlock Brokerman.lnk", Path(os.environ["USERPROFILE"]) / "Desktop/Deadlock Brokerman.lnk"]
NOTES = Path(os.environ["TEMP"]) / "installer.log"
faulthandler.dump_traceback_later(1140, exit=True)
user, wrong = ctypes.windll.user32, []
user.FindWindowW.restype = ctypes.c_void_p


def check(what, good, more=""):
    print(f"::{'notice' if good else 'error'}::app: {what}: {'yes' if good else 'NO'} {more}".replace("\n", "%0A"), flush=True)
    if not good:
        wrong.append(what)
    return good


def windows() -> list[tuple]:
    """(title, window, minimized) of what can be seen."""
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def look(window, _):
        text = ctypes.create_unicode_buffer(200)
        user.GetWindowTextW(ctypes.c_void_p(window), text, 200)
        if text.value and user.IsWindowVisible(ctypes.c_void_p(window)):
            found.append((text.value, window, bool(user.IsIconic(ctypes.c_void_p(window)))))
        return True

    user.EnumWindows(look, None)
    return found


def his(small: bool):
    return next((window for name, window, is_small in windows() if name == "Deadlock Brokerman" and is_small == small), None)


def wait_for(what, seconds: float):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := what():
            return found
        time.sleep(0.5)
    return None


def running() -> list[str]:
    done = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Process | ? { $_.Path -like \"$env:LOCALAPPDATA\\Programs\\Deadlock Brokerman\\*\" } | % { \"$($_.Id) $($_.ProcessName)\" }"],
                          capture_output=True, text=True, errors="replace")
    return done.stdout.split("\n")[:-1]


def press_enter(window):
    user.SetForegroundWindow(ctypes.c_void_p(window))
    time.sleep(0.3)
    user.keybd_event(13, 0, 0, 0)
    user.keybd_event(13, 0, 2, 0)


def install(setup=SETUP) -> bool:
    began = time.monotonic()
    setup = subprocess.Popen([str(setup), f"/LOG={NOTES}"])
    page = wait_for(lambda: next((window for name, window, _ in windows() if name.startswith("Setup - Deadlock Brokerman")), None), 60)
    time.sleep(2)
    press_enter(page)
    up = wait_for(lambda: setup.poll() is not None and his(False), 240)
    return check("one file opened, one click, and his window is there", up, f"after {time.monotonic() - began:.0f} s, {windows() if not up else ''}")


def press_start() -> bool:
    window = his(False)
    for _ in range(40):  # Start waits for the pictures
        press_enter(window)
        if wait_for(lambda: his(True) and not his(False), 5):
            return True
    return False


def remove():
    subprocess.run([str(HOME / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES"])
    wait_for(lambda: not HOME.exists(), 60)
    left = [str(x.relative_to(HOME)) for x in HOME.rglob("*")][:10] if HOME.exists() else []
    check("removed without a trace", not HOME.exists() and not any(link.exists() for link in LINKS) and not running(), str(left))


def move_from_zip():
    """From the zip of an older version, with his icon on the desktop and the old one still running."""
    old, python = OLD_ZIP / "app", OLD_ZIP / "python" / "python.exe"
    memory = {"broker_habits.json": '{"kept": 1}', "broker_goods.json": '{"kept": 2}', "match_history.jsonl": '{"kept": 3}\n', "model/kept.gguf": "not a real model",
              "assets/heroes/kept.webp": "a picture", "assets/items/kept.webp": "another", "broker_items.json": "an older version's own file"}
    for name, text in memory.items():
        (old / name).parent.mkdir(parents=True, exist_ok=True)
        (old / name).write_text(text)
    before = {str(x.relative_to(old)) for x in old.rglob("*") if x.is_file() and "__pycache__" not in x.parts}
    subprocess.run([str(python), "-E", "-s", "-c", "from PyQt6.QtWidgets import QApplication; import broker_mark; a = QApplication([]); print(broker_mark.make_shortcut(broker_mark.desktop()))"], cwd=old, check=True)
    subprocess.Popen([str(python), "-E", "-s", str(old / "overlay.py"), "--demo"], cwd=old, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    check("the older one runs", wait_for(lambda: his(True), 60))
    if not install():
        return
    new = HOME / "app"
    lost = [name for name, text in memory.items() if name != "broker_items.json" and (not (new / name).is_file() or (new / name).read_text() != text)]
    check("from the zip: what he remembers, his pictures and his model came along", not lost, f"{lost} " + " / ".join(x[24:] for x in NOTES.read_text(encoding="utf-8-sig", errors="replace").splitlines() if "older" in x or "robocopy" in x) if lost else "")
    check("from the zip: no older file took the place of a newer one", (new / "broker_items.json").read_bytes() == (PROGRAM.parent / "app" / "broker_items.json").read_bytes())
    check("from the zip: the old one was closed", not his(True))
    gone = before - {str(x.relative_to(old)) for x in old.rglob("*") if x.is_file()}
    check("from the zip: the old folder is still whole", not gone, str(gone))
    check("from the zip: he starts", press_start(), log())
    remove()
    check("from the zip: removing him leaves the old folder alone", (old / "broker_habits.json").is_file())


def log() -> str:
    return "".join((HOME / "app" / name).read_text(encoding="utf-8", errors="replace")[-700:] for name in ("overlay_errors.log", "overlay_start.log") if (HOME / "app" / name).is_file())


alone = Path(os.environ["TEMP"]) / "alone"
alone.mkdir(exist_ok=True)
shutil.copy(PROGRAM, alone / PROGRAM.name)
him = subprocess.Popen([str(alone / PROGRAM.name)])
said = wait_for(lambda: his(False), 10)
check("opened inside the zip, he says so", said and him.poll() is None)
him.kill()
time.sleep(1)

if OLD_ZIP:
    move_from_zip()
if install(OLD_SETUP or SETUP):
    check("start menu and desktop icons", all(link.is_file() for link in LINKS))
    check("Start brings him up and the window goes", press_start(), log())
    mine = HOME / "app" / "broker_switches.json"
    mine.write_text('{"season": "off"}')
    (HOME / "python" / "old.txt").write_text("from an older version")
    before = running()
    check("a newer one over him while he runs", install())
    after = running()
    check("the old one was closed", before and not set(before) & set(after), f"{before} {after}")
    check("what he remembers stays, his old Python goes", mine.read_text() == '{"season": "off"}' and not (HOME / "python" / "old.txt").exists())
    check("his pictures stay", any((HOME / "app/assets/heroes").glob("*")))
    check("and he starts again", press_start(), log())
    remove()
print("wrong:", wrong)
sys.stdout.flush()
os._exit(bool(wrong))
