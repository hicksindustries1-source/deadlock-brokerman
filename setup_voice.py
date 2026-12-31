"""
Run by setup_voice.bat. Installs the speech parts, fetches the speech model once, checks your
microphone, and turns the Brokerman's ears on. After this nothing needs the internet.
"""
import hashlib
import json
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL_DIR = HERE / "voice"
SETTINGS_FILE = HERE / "broker_ears.json"
PACKAGES = ["sherpa-onnx==2.0.4", "sherpa-onnx-core==2.0.4", "sounddevice==0.5.6", "numpy"]
MODEL_URL = (
    "https://github.com/hicksindustries1-source/deadlock-brokerman/releases/download/voice-model/"
    "brokerman-speech-model.tar.bz2"
)
SHA256 = {
    "encoder-epoch-30-avg-1.int8.onnx": "d3eff4b1bd747bd781a47966795988539227d05638524b0313f26d3a166962d7",
    "decoder-epoch-30-avg-1.onnx": "852b65653e65ec5436b61ab8cea819847666c1dd4c5821a94989788f85adbe76",
    "joiner-epoch-30-avg-1.int8.onnx": "80160e45cca71dd52f6b0a6d3d12be18126f5308b2d4ba03f001300fea377c64",
    "tokens.txt": "0ef7d736bf4de3ef947292e4b119ef13f6808cd5f3aec225a843a7135ac1c2ce",
}


def _is_tested(data: bytes, name: str) -> bool:
    return hashlib.sha256(data).hexdigest() == SHA256[name]


def _fine(name: str) -> bool:
    path = MODEL_DIR / name
    return path.is_file() and _is_tested(path.read_bytes(), name)


class _Counted:
    """The download, printing how far it is."""

    def __init__(self, response):
        self._response, self._done, self._shown = response, 0, -1
        self._total = int(response.headers.get("Content-Length") or 0)

    def read(self, size=-1):
        block = self._response.read(size)
        self._done += len(block)
        percent = self._done * 100 // self._total if self._total else 0
        if percent // 5 > self._shown:
            self._shown = percent // 5
            print(f"  {percent}% of {self._total // 1_000_000} MB", flush=True)
        return block


def fetch_model():
    wanted = {name for name in SHA256 if not _fine(name)}
    if not wanted:
        print("Speech model: already here.")
        return
    MODEL_DIR.mkdir(exist_ok=True)
    print("Fetching the speech model. Once only.", flush=True)
    other = []
    with urllib.request.urlopen(MODEL_URL, timeout=60) as response:
        with tarfile.open(fileobj=_Counted(response), mode="r|bz2") as archive:
            for member in archive:
                name = Path(member.name).name
                if member.isfile() and name in wanted:  # only these names, only into this folder
                    data = archive.extractfile(member).read()
                    if _is_tested(data, name):
                        (MODEL_DIR / name).write_bytes(data)
                    else:
                        other.append(name)  # whole, but not the file he was tested with: never used
    if other:
        raise OSError(
            f"the site now has a different file than the one he was tested with ({', '.join(other)}), so it was "
            "not used. Trying again won't help until he gets an update. The overlay works as before without it"
        )
    bad = [name for name in SHA256 if not _fine(name)]
    if bad:
        raise OSError(f"the download is damaged ({', '.join(bad)}). Run this again")


def check() -> int:
    """Its own process: if the speech part cannot run on this PC, only this check stops."""
    import time
    import PyQt6.QtCore, PyQt6.QtGui, PyQt6.QtWidgets  # noqa: E401,F401  broker_ears needs Qt loaded first
    import broker_ears as ears

    speech = ears.Speech()
    import numpy as np
    speech.words(np.zeros(ears.RATE, dtype=np.float32))
    print("Speech model: works on this PC.", flush=True)
    mic = ears.Microphone(ears.read_settings()["microphone"])
    for _ in range(3):
        input('\nPress Enter, then say: "What do I do against Haze?" ')
        try:
            mic.open()
        except Exception as e:
            print(f"No microphone found ({e}). Plug one in and run this again.")
            return 2
        print("Listening for 4 seconds...", flush=True)
        time.sleep(4)
        sound = mic.close()
        loud = ears.loudness(sound - sound.mean()) if len(sound) else 0.0
        if loud < ears.LOUD_ENOUGH:
            print("I hear nothing. In Windows Settings, Privacy, Microphone, allow desktop apps, and check it is not muted.")
            continue
        start = time.perf_counter()
        text = ears.repair(speech.words(ears.level_out(sound)))
        print(f'Heard: "{text}"  ({(time.perf_counter() - start) * 1000:.0f} ms)')
        if input("Good enough? Y or N: ").strip().lower() != "n":
            return 0
    return 2


def turn_on():
    try:
        settings = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        settings = {}
    settings = {"key": "N", "microphone": "", **(settings if isinstance(settings, dict) else {}), "on": True}
    SETTINGS_FILE.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    return settings["key"]


def main() -> int:
    if "--check" in sys.argv:
        return check()
    if subprocess.call([sys.executable, "-m", "pip", "install", "--only-binary=:all:", *PACKAGES]):
        print("The install did not finish. Check the internet connection, then run this again.")
        return 1
    try:
        fetch_model()
    except (OSError, tarfile.TarError, EOFError) as e:
        print(f"Could not get the speech model: {e}.")
        return 1
    result = subprocess.call([sys.executable, str(Path(__file__).resolve()), "--check"])
    if result not in (0, 2):
        print("The speech part does not run on this PC, so his ears stay off. The overlay works as before.")
        return 1
    if result == 2:
        print("\nThe microphone check did not pass. His ears are off until it does. Run this again.")
        return 1
    key = turn_on()
    print(f"\nHe's listening. Restart the overlay, hold {key}, talk, let go.")
    print('Another key or microphone, or off again: edit broker_ears.json.')
    return 0


if __name__ == "__main__":
    sys.exit(main())
