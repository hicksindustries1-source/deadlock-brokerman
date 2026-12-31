"""Run with the zip's own Python on Windows, only when asked for: the real Ollama installer, the real model, one real answer."""
import subprocess
import sys
import time
from pathlib import Path

APP = Path(sys.argv[1]).resolve() / "app"
sys.path.insert(0, str(APP))
import PyQt6.QtWidgets  # noqa: E402,F401
import agent  # noqa: E402
import broker_mind  # noqa: E402
import launcher  # noqa: E402

real_run, last = subprocess.run, [0.0]


def run(command, **more):
    if str(command[0]).endswith("OllamaSetup.exe"):  # nobody is here to click through it
        command = [*command, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
    return real_run(command, **more)


def tell(words):
    if time.monotonic() - last[0] > 10:
        last[0] = time.monotonic()
        print(words, flush=True)


subprocess.run = run
sys.excepthook = lambda kind, error, _tb: print(f"::error::{kind.__name__}: {error}", flush=True)
check = launcher._is_from_ollama


def explain(setup):
    good = check(setup)
    print(f"::notice::{setup.name}, {setup.stat().st_size / 1e6:.0f} MB, signed by Ollama: {good}", flush=True)
    return good


launcher._is_from_ollama = explain
assert not launcher._is_from_ollama(APP.parent / "python" / "python.exe"), "a file that is not Ollama's was accepted"
launcher.get_words(tell)
state = launcher.look_at_words()
print(f"::notice::{state[0]}: {state[1]} At {broker_mind.find_ollama()}, {[(m['name'], m.get('size')) for m in launcher.ollama_models()]}")
launcher.rest_ollama()
sys.exit(state[0] != launcher.READY)
