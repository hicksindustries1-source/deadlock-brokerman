"""
Run with the zip's own Python on Windows, only when asked for: fetches the engine and the 2 GB model the way the
launcher does, gets one real answer, and checks that no server is left behind.
"""
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

APP = Path(sys.argv[1]).resolve() / "app"
sys.path.insert(0, str(APP))
import broker_engine as e  # noqa: E402
import launcher  # noqa: E402

last = [0.0]


def note(words):
    print("::notice::" + str(words).replace("\r", "").replace("\n", "%0A"), flush=True)


def tell(words):
    if time.monotonic() - last[0] > 10:
        last[0] = time.monotonic()
        print(words, flush=True)


def servers() -> int:
    listed = subprocess.run(["tasklist", "/FI", "IMAGENAME eq llama-server.exe"], capture_output=True, text=True).stdout
    return listed.count("llama-server.exe")


def gone() -> bool:
    ends = time.monotonic() + 15
    while servers() and time.monotonic() < ends:
        time.sleep(0.5)
    return not servers()


def fail(kind, error, _tb):
    print(f"::error::{kind.__name__}: {error}", flush=True)


sys.excepthook = fail
assert e.missing() == ["model"], f"the zip should lack only the model, not {e.missing()}"
devices = subprocess.run([str(e.ENGINE_DIR / e.PROGRAM), "--list-devices"], capture_output=True, text=True, timeout=60, cwd=e.ENGINE_DIR)
note(f"devices ({devices.returncode}): {(devices.stdout + devices.stderr)[-1200:]}")
load = "import ctypes, sys; ctypes.windll.kernel32.SetErrorMode(1); ctypes.WinDLL(sys.argv[1])"  # apart, or the files stay in use
loads = subprocess.run([sys.executable, "-c", load, str(e.ENGINE_DIR / "ggml-vulkan.dll")], capture_output=True, text=True)
note(f"ggml-vulkan.dll loads: {not loads.returncode} {loads.stderr[-200:]}")

shutil.rmtree(e.ENGINE_DIR)  # like a folder that did not come from the zip
start = time.monotonic()
launcher.get_words(tell)
assert launcher.look_at_words()[0] == launcher.READY and not e.missing()
assert gone(), "a server is left after the launcher's own try"
note(f"engine and model fetched and tried in {time.monotonic() - start:.0f} s")

start = time.monotonic()
assert e.ENGINE.start(), "the server did not start"
up = time.monotonic() - start
start = time.monotonic()
answer = e.ENGINE.chat([{"role": "user", "content": "What is the capital of France? One sentence."}], 60)
note(f"up in {up:.1f} s, answered in {time.monotonic() - start:.1f} s: {answer}")
assert "paris" in answer.lower() and servers() == 1
shown = subprocess.run(["tasklist", "/FI", "IMAGENAME eq llama-server.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout.strip()
note(f"{os.cpu_count()} processors, {e.threads()} threads for the words, server: {shown}")

told = {}


def long_talk():
    begun = time.monotonic()
    try:
        told["said"] = e.ENGINE.chat([{"role": "user", "content": "Tell me a very long story about a harbour town."}], 120, max_tokens=1500)
    except OSError as error:
        told["error"] = repr(error)
    told["after"] = time.monotonic() - begun


talk = threading.Thread(target=long_talk)
talk.start()
time.sleep(3)
e.ENGINE.drop()
start = time.monotonic()
answer = e.ENGINE.chat([{"role": "user", "content": "What is the capital of Italy? One sentence."}], 60)
note(f"old answer dropped: {told}. The next took {time.monotonic() - start:.1f} s: {answer}")
talk.join(5)
assert "error" in told and "rome" in answer.lower() and servers() == 1
e.ENGINE.close()
assert gone(), "a server is left after close()"

code = "import broker_engine as e, time; print(e.ENGINE.start(), flush=True); time.sleep(600)"
him = subprocess.Popen([sys.executable, "-c", code], cwd=APP, stdout=subprocess.PIPE, text=True)
assert him.stdout.readline().strip() == "True" and servers() == 1
subprocess.run(["taskkill", "/F", "/PID", str(him.pid)], check=True)
assert gone(), "a server is left after he was ended by force"
note("no server left after closing him, nor after ending him by force")
