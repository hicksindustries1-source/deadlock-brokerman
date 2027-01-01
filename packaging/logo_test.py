"""Run with the zip's own Python on Windows, after smoke_test.py: his taskbar button, what a click on it does, and his start icon."""
import ctypes
import faulthandler
import os
import subprocess
import sys
import time
from pathlib import Path

faulthandler.dump_traceback_later(240, exit=True)  # says where it hangs
ROOT, SHOTS = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
user = ctypes.windll.user32
wrong = []


def fail(kind, error, _tb):
    print(f"::error::{kind.__name__}: {error}", flush=True)


sys.excepthook = fail


def check(what, good):
    print(f"::{'notice' if good else 'error'}::{what}: {'yes' if good else 'NO'}", flush=True)
    if not good:
        wrong.append(what)


@ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
def _each(window, _extra):
    text = ctypes.create_unicode_buffer(80)
    user.GetWindowTextW(ctypes.c_void_p(window), text, 80)
    if user.IsWindowVisible(ctypes.c_void_p(window)):
        pid = ctypes.c_uint32()
        user.GetWindowThreadProcessId(ctypes.c_void_p(window), ctypes.byref(pid))
        area = (ctypes.c_long * 4)()
        user.GetWindowRect(ctypes.c_void_p(window), area)
        seen.append((text.value, ctypes.c_void_p(window), pid.value, area[3] - area[1]))
    return True


seen = []


def look():
    seen.clear()
    user.EnumWindows(_each, None)
    return seen


def his() -> list:
    """(window, minimized) of each window that carries his name."""
    return [(window, bool(user.IsIconic(window))) for name, window, _, _ in look() if name == "Deadlock Brokerman"]


def shop_open(pid) -> bool:
    return any(owner == pid and height > 300 for _, _, owner, height in look())


def demo():
    subprocess.check_call([str(ROOT / "Deadlock Brokerman.exe"), "--demo"], cwd=ROOT)
    time.sleep(14)


demo()
buttons = his()
check("one minimized button on the taskbar", [small for _, small in buttons] == [True])
button = buttons[0][0]
pid = next(owner for name, _, owner, _ in seen if name == "Deadlock Brokerman")
check("it has a logo", bool(user.SendMessageW(button, 0x7F, 1, 0)))
states = [shop_open(pid)]
for _ in range(3):
    user.ShowWindow(button, 9)  # what Windows does when the button is clicked
    time.sleep(2.5)
    states.append(shop_open(pid))
check(f"each click opens or closes the shop {states}", all(a != b for a, b in zip(states, states[1:])))
check("the button stays minimized", bool(user.IsIconic(button)))

(SHOTS / "link.ps1").write_text("""$s = (New-Object -ComObject WScript.Shell).CreateShortcut($args[0]); $s.TargetPath; $s.Arguments; $s.IconLocation
$f = (New-Object -ComObject Shell.Application).Namespace((Split-Path $args[0])).ParseName((Split-Path $args[0] -Leaf)); $f.ExtendedProperty('System.AppUserModel.ID')""")
link = ROOT / "Deadlock Brokerman.lnk"  # what "Desktop icon" makes
subprocess.check_call([sys.executable, "-c", "import PyQt6.QtWidgets, broker_mark as m; m.make_shortcut(m.HERE.parent)"], cwd=ROOT / "app")
says = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SHOTS / "link.ps1"), str(link)],
                      capture_output=True, text=True).stdout
check("the start icon has the right program, logo and name",
      all(part in says for part in (str(ROOT / "Deadlock Brokerman.exe"), "brokerman.ico", "DeadlockBrokerman.Overlay")))

demo()
check("a second start still leaves one button", [small for _, small in his()] == [True])
os.startfile(link)  # this machine has no game, so the icon opens his window beside him
time.sleep(12)
check("the start icon starts him", sorted(small for _, small in his()) == [False, True])
for window, small in his():
    if small:
        user.PostMessageW(window, 0x10, 0, 0)
time.sleep(4)
check("Close window on the button closes him", [small for _, small in his()] == [False])
errors = ROOT / "app" / "overlay_errors.log"
check("no errors in his log", not errors.exists())
if errors.exists():
    print("::error::" + errors.read_text(encoding="utf-8", errors="replace")[-1500:].replace("\n", "%0A"))
faulthandler.cancel_dump_traceback_later()
subprocess.run(["taskkill", "/F", "/IM", "pythonw.exe"], capture_output=True)
sys.stdout.flush()
os._exit(1 if wrong else 0)
