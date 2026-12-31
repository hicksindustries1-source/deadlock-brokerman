"""
Start here: python launcher.py [--setup] [--demo] [--lore]

Looks for every piece the Brokerman uses. When something he needs is missing, or on the very first
start, it opens a window that says what is ready and gets the rest after a click. Otherwise it starts
overlay.py at once. --setup always opens the window. Nothing is installed without a yes.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEEN_FILE = HERE / "broker_setup.json"  # that this PC has been through the window once
START_LOG = HERE / "overlay_start.log"
OPTION = "-condebug"
OLLAMA_SETUP = "https://ollama.com/download/OllamaSetup.exe"
OLLAMA_PAGE = "https://ollama.com/download"
SPARE_GB = 4         # what Ollama itself takes up, by its own documentation
STARTS_IN_S = 6      # he is up by then, or he has failed
OVERLAY_ARGS = ("--demo", "--lore")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

READY, NEEDED, OPTIONAL, BUSY = "Ready", "Needed", "Optional", "Working"


class Trouble(Exception):
    """Something the player can read and act on."""


# --- Steam and the game's log ---

def steam_folder() -> Path | None:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            return Path(str(winreg.QueryValueEx(key, "SteamPath")[0]))
    except OSError:
        return None


def launch_options(text: str, app_id: str) -> list[str]:
    """Deadlock's launch options in one localconfig.vdf. The app's number also heads other lists, so all are read."""
    found = []
    for start in re.finditer(rf'"{app_id}"\s*\{{', text):
        depth, at = 1, start.end()
        for token in re.finditer(r'"((?:\\.|[^"\\])*)"|[{}]', text[at:]):
            if token.group() == "{":
                depth += 1
            elif token.group() == "}":
                depth -= 1
                if not depth:
                    break
            elif depth == 1 and token.group(1).lower() == "launchoptions":
                value = re.match(r'\s*"((?:\\.|[^"\\])*)"', text[at + token.end():])
                if value:
                    found.append(value.group(1))
    return found


def look_at_log() -> tuple[str, str]:
    import live_api
    log = live_api.find_console_log()
    if log is None:
        return NEEDED, "Deadlock was not found on this PC. Install it in Steam, then check again."
    if log.is_file():
        return READY, "He can follow your matches."
    steam = steam_folder()
    for config in steam.glob("userdata/*/config/localconfig.vdf") if steam else ():
        try:
            options = launch_options(config.read_text(encoding="utf-8", errors="ignore"), str(live_api.DEADLOCK_APP_ID))
        except OSError:
            continue
        if any(OPTION in o.split() for o in options):
            return READY, "Set. He can follow your matches once Deadlock has been restarted."
    return NEEDED, (f"Without it he can't see your match. Press the button, then paste {OPTION} into Launch Options. "
                    "It counts here after Deadlock has run once.")


# --- Pictures ---

def look_at_pictures() -> tuple[str, str]:
    import live_api
    try:
        faces = json.loads(live_api.PORTRAITS_INDEX_FILE.read_text(encoding="utf-8"))
        items = live_api._read_saved_item_index()
        if faces and items and live_api._icons_on_disk(items) and all(
                (live_api.PORTRAITS_DIR / str(name)).is_file() for name in faces.values()):
            return READY, "Hero faces and item pictures are here."
    except (OSError, ValueError, AttributeError):
        pass
    return NEEDED, "He knows enemies and items by their pictures. About a minute to download."


def get_pictures(tell):
    import live_api
    tell("Getting hero faces and item pictures...")
    live_api.fetch_pictures()
    if look_at_pictures()[0] != READY:
        raise Trouble("Some pictures did not arrive. Check the internet connection and try again.")


# --- His own words: Ollama and a model ---

def _ask_ollama(path: str, body: dict | None = None, timeout: float = 5):
    import agent
    url = agent.OLLAMA_URL.replace("/api/chat", path)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    return urllib.request.urlopen(urllib.request.Request(url, data, {"Content-Type": "application/json"}), timeout=timeout)


def ollama_models() -> list[dict] | None:
    """The models on this PC, or None when Ollama does not answer."""
    try:
        with _ask_ollama("/api/tags") as reply:
            return json.loads(reply.read().decode("utf-8")).get("models") or []
    except (OSError, ValueError, AttributeError):
        return None


_server = None  # the Ollama this window started, stopped again before he starts his own


def wake_ollama(wait_s: float = 25) -> list[dict] | None:
    """Starts an installed Ollama in the background when it is not running."""
    global _server
    models, program = ollama_models(), broker_mind().find_ollama()
    if models is not None or not program:
        return models
    if _server is None or _server.poll() is not None:
        _server = subprocess.Popen([program, "serve"], creationflags=NO_WINDOW, close_fds=True,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    until = time.monotonic() + wait_s
    while models is None and time.monotonic() < until:
        time.sleep(0.5)
        models = ollama_models()
    return models


def rest_ollama():
    if _server is not None and _server.poll() is None:
        _server.terminate()


def broker_mind():
    import broker_mind as mind
    return mind


def look_at_words() -> tuple[str, str]:
    import agent
    size = agent.MODEL_DOWNLOAD_GB
    if not broker_mind().find_ollama() and ollama_models() is None:
        return OPTIONAL, ("Lets him answer anything between matches. Needs the free program Ollama and a language model, "
                          f"about {SPARE_GB + size:.0f} GB, all on your PC. Without it he keeps to written lines.")
    models = wake_ollama()
    if models is None:
        return OPTIONAL, "Ollama is installed but does not start. Open it from the Start menu, then check again."
    model = agent.choose_model(models)
    if model:
        return READY, f"He answers in his own words, with {model}."
    return OPTIONAL, f"Ollama is here. His language model is missing, a download of about {size:.0f} GB."


def _download(url: str, target: Path, tell, words: str):
    with urllib.request.urlopen(url, timeout=60) as reply, open(target, "wb") as out:
        total, done = int(reply.headers.get("Content-Length") or 0), 0
        while block := reply.read(1 << 20):
            out.write(block)
            done += len(block)
            tell(f"{words}: {done / 1e6:.0f} of {total / 1e6:.0f} MB" if total else f"{words}: {done / 1e6:.0f} MB")
    if total and done != total:
        raise Trouble("The download broke off. Try again.")


def _is_from_ollama(setup: Path) -> bool:
    """Windows itself checks the signature, so a wrong or changed file is never run."""
    check = ("$s = Get-AuthenticodeSignature -LiteralPath $env:BROKER_FILE; "
             "if ($s.Status -eq 'Valid') { $s.SignerCertificate.Subject }")
    # A PSModulePath left by PowerShell 7 would keep Windows PowerShell from loading the command.
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"} | {"BROKER_FILE": str(setup)}
    done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", check], capture_output=True, text=True,
                          env=env, creationflags=NO_WINDOW, timeout=120)
    return "ollama" in done.stdout.lower()


def get_words(tell):
    import agent
    if not broker_mind().find_ollama() and ollama_models() is None:
        folder = Path(tempfile.mkdtemp(prefix="brokerman-"))
        try:
            setup = folder / "OllamaSetup.exe"
            _download(OLLAMA_SETUP, setup, tell, "Downloading Ollama")
            tell("Checking the file...")
            if not _is_from_ollama(setup):
                raise Trouble(f"That file is not signed by Ollama, so it was not opened. Get it yourself from {OLLAMA_PAGE}")
            tell("Follow the Ollama installer, then come back here.")
            subprocess.run([str(setup)])
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        if not broker_mind().find_ollama():
            raise Trouble("Ollama was not installed. He keeps to his written lines until it is.")
    tell("Starting Ollama...")
    models = wake_ollama(60)
    if models is None:
        raise Trouble("Ollama does not start. Open it from the Start menu, then try again.")
    if not agent.choose_model(models):
        pull_model(agent.OLLAMA_MODEL, tell)


def pull_model(model: str, tell):
    import agent
    with _ask_ollama("/api/pull", {"model": model}, timeout=300) as reply:
        for line in reply:
            step = json.loads(line)
            if step.get("error"):
                raise Trouble(f"Ollama says: {step['error']}")
            total, done = step.get("total") or 0, step.get("completed") or 0
            tell(f"Downloading {model}: {done / 1e9:.1f} of {total / 1e9:.1f} GB" if total > 1e8 else "Downloading the model...")
    if not agent.choose_model(ollama_models() or []):
        raise Trouble("The model did not arrive. Try again, it carries on where it stopped.")


# --- Talking to him ---

def _voice_missing() -> list[str]:
    import importlib.util
    import setup_voice
    parts = [name for name in ("sherpa_onnx", "sounddevice") if importlib.util.find_spec(name) is None]
    return parts + [name for name in setup_voice.SHA256 if not (setup_voice.MODEL_DIR / name).is_file()]


def look_at_voice() -> tuple[str, str]:
    import broker_ears
    settings = broker_ears.read_settings()
    if _voice_missing():
        return OPTIONAL, "Hold a key and talk to him. The speech part is missing, a download of about 85 MB."
    if settings["on"]:
        return READY, f"Hold {settings['key']}, talk, let go. Speech becomes text on this PC and is never saved or sent."
    return OPTIONAL, "Hold a key and talk to him. Everything is here, it only needs a quick microphone test."


def get_voice(tell):
    import setup_voice
    if _voice_missing():
        tell("Getting the speech part...")
        done = subprocess.run([_console_python(), "-m", "pip", "install", "--only-binary=:all:", *setup_voice.PACKAGES],
                              capture_output=True, creationflags=NO_WINDOW)
        if done.returncode:
            raise Trouble("The speech part did not install. Check the internet connection and try again.")
        try:
            setup_voice.fetch_model()
        except Exception as e:
            raise Trouble(f"Could not get the speech model: {e}.")


def hear_test(tell) -> str:
    """Listens for four seconds and returns what he heard."""
    import numpy as np
    import broker_ears as ears
    tell("Getting ready...")
    speech = ears.Speech()
    speech.words(np.zeros(ears.RATE, dtype=np.float32))  # the first time is slow
    mic = ears.Microphone(ears.read_settings()["microphone"])
    try:
        mic.open()
    except Exception:
        raise Trouble("No microphone found. Plug one in and try again.")
    tell('Say now: "What do I do against Haze?"')
    time.sleep(4)
    sound = mic.close()
    if not len(sound) or ears.loudness(sound - sound.mean()) < ears.LOUD_ENOUGH:
        raise Trouble("I hear nothing. In Windows Settings, Privacy, Microphone, allow desktop apps, and check it is not muted.")
    return ears.repair(speech.words(ears.level_out(sound)))


def _console_python() -> str:
    beside = Path(sys.executable).with_name("python.exe")
    return str(beside) if beside.is_file() else sys.executable


# --- Starting him ---

def start_overlay(args: list[str]) -> str:
    """Starts overlay.py. Returns what went wrong, or an empty string when he is up."""
    with open(START_LOG, "w", encoding="utf-8") as log:
        him = subprocess.Popen([sys.executable, str(HERE / "overlay.py"), *args], cwd=HERE, close_fds=True,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log)
    try:
        code = him.wait(STARTS_IN_S)
    except subprocess.TimeoutExpired:
        return ""
    if not code:
        return ""
    lines = START_LOG.read_text(encoding="utf-8", errors="replace").strip().splitlines()
    return lines[-1] if lines else f"He stopped at once (code {code})."


def seen() -> bool:
    return SEEN_FILE.is_file()


def needed_is_ready() -> bool:
    return all(look()[0] == READY for look in (look_at_log, look_at_pictures))


# --- The window ---

def open_window(args: list[str], trouble: str = "") -> int:
    from PyQt6.QtCore import QObject, Qt, QTimer, QUrl, pyqtSignal
    from PyQt6.QtGui import QDesktopServices, QFont, QFontMetrics, QPainter
    from PyQt6.QtWidgets import QApplication, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout, QWidget
    import broker_style as style
    import live_api

    app = QApplication.instance() or QApplication(sys.argv)

    class Mail(QObject):
        """From the worker threads to the window."""
        words = pyqtSignal(object, str)
        looked = pyqtSignal(object, str, str)
        failed = pyqtSignal(object, str)
        heard = pyqtSignal(object, str)
        started = pyqtSignal(str)

    mail = Mail()
    colors = {READY: style.LIME, NEEDED: style.DANGER, OPTIONAL: style.SOUL, BUSY: style.CREAM}

    def label(text, size, color=style.CREAM):
        made = QLabel(text)
        made.setStyleSheet(style.text_css(size, color))
        made.setWordWrap(True)
        return made

    class Row(QWidget):
        def __init__(self, title, look, button="", act=None, ask=None):
            super().__init__()
            self.title, self.look, self.act, self.ask, self.state = title, look, act, ask, BUSY
            self.name, self.mark = label(title, 18), label("", 15)
            self.name.setWordWrap(False)
            self.mark.setWordWrap(False)
            self.detail = label("", 14, style.FADED)
            self.detail.setFixedWidth(425)
            font = QFont(style.body_family())
            font.setPixelSize(14)
            self.detail.setFont(font)
            self.detail.setStyleSheet(f"color: {style.FADED}; border: none; background: transparent;")
            self.button = style.PaperButton(button, size=15)
            self.button.clicked.connect(self.go)
            top, side, all_ = QHBoxLayout(), QVBoxLayout(), QHBoxLayout(self)
            top.addWidget(self.name)
            top.addWidget(self.mark)
            top.addStretch()
            side.addLayout(top)
            side.addWidget(self.detail)
            all_.setContentsMargins(0, 4, 0, 4)
            all_.addLayout(side, 1)
            all_.addWidget(self.button, 0, Qt.AlignmentFlag.AlignVCenter)
            self.button.hide()

        def show_state(self, state, detail):
            self.state = state
            self.mark.setText(state)
            self.mark.setStyleSheet(style.text_css(15, colors[state]))
            self.detail.setText(detail)
            self.button.setVisible(state in (NEEDED, OPTIONAL) and bool(self.button.text()))
            window.refresh()

        def check(self):
            self.show_state(BUSY, "Looking...")
            self.work(lambda: None)

        def go(self):
            if self.ask and not self.ask():
                return
            self.show_state(BUSY, "One moment...")
            self.work(lambda: self.act(lambda words: mail.words.emit(self, words)))

        def work(self, job):
            def _run():
                try:
                    job()
                    mail.looked.emit(self, *self.look())
                except Trouble as e:
                    mail.failed.emit(self, str(e))
                except urllib.error.URLError:
                    mail.failed.emit(self, "No connection to the download. Check the internet and try again.")
                except Exception as e:
                    mail.failed.emit(self, f"That did not work: {e!r}")

            threading.Thread(target=_run, daemon=True).start()

    tried = []

    def on_looked(row, state, detail):
        row.show_state(state, detail)
        if row is pictures_row and state == NEEDED and not tried:  # small and always needed, so no click for it
            tried.append(row)
            row.go()

    def on_failed(row, words):
        row.show_state(NEEDED if row in (log_row, pictures_row) else OPTIONAL, words)

    def yes(title, text) -> bool:
        return QMessageBox.question(window, title, text) == QMessageBox.StandardButton.Yes

    def ask_words() -> bool:
        import agent
        has_ollama = bool(broker_mind().find_ollama())
        size = agent.MODEL_DOWNLOAD_GB
        need = size + (0 if has_ollama else SPARE_GB)
        free = shutil.disk_usage(Path.home()).free / 1e9
        if free < need + 2:
            QMessageBox.information(window, "Not enough room", f"This needs about {need:.0f} GB and your drive has {free:.0f} GB free.")
            return False
        parts = [] if has_ollama else ["the free program Ollama, from ollama.com"]
        parts.append(f"the language model {agent.OLLAMA_MODEL}, about {size:.0f} GB")
        return yes("His own words", f"Download and install {' and '.join(parts)}?\n\nIt runs on your PC and can be removed in Windows Settings, Apps.")

    def open_steam(_tell):
        page = "gameproperties" if live_api.find_console_log() else "store"
        QDesktopServices.openUrl(QUrl(f"steam://{page}/{live_api.DEADLOCK_APP_ID}"))

    def copy_option() -> bool:
        QApplication.clipboard().setText(OPTION)
        return True

    def test_voice(tell):
        get_voice(tell)
        mail.heard.emit(voice_row, hear_test(tell))

    def on_heard(row, words):
        import setup_voice
        if yes("Talking to him", f"He heard:\n\n\u201c{words}\u201d\n\nGood enough to switch it on?"):
            setup_voice.turn_on()
        row.check()

    class Window(QWidget):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("Deadlock Brokerman")
            self.setFixedWidth(640)
            self.rows, self.box = [], QVBoxLayout(self)
            self.box.setContentsMargins(34, 26, 34, 28)
            self.box.setSpacing(8)

        def paintEvent(self, _event):
            painter = QPainter(self)
            painter.fillRect(self.rect(), style.QColor("#1A1D15"))
            style.draw_paper(self, painter, seed=4)
            painter.end()

        def refresh(self):
            missing = any(row.state != READY for row in self.rows[:2])
            start.setText("Start without the rest" if missing else "Start the Brokerman")
            QTimer.singleShot(0, self.settle)

        def settle(self):
            """Qt cuts wrapped text off in nested layouts, so each text gets its height by hand."""
            for row in self.rows:
                metrics = QFontMetrics(row.detail.font())
                words = metrics.boundingRect(0, 0, 425, 999, Qt.TextFlag.TextWordWrap, row.detail.text())
                row.detail.setFixedHeight(words.height() + 4)
            self.adjustSize()

        def closeEvent(self, event):
            event.accept()
            app.quit()

    log_row = Row("Deadlock's game log", look_at_log, "Open in Steam", open_steam, copy_option)
    pictures_row = Row("Hero and item pictures", look_at_pictures, "Download", get_pictures)
    words_row = Row("His own words", look_at_words, "Set up", get_words, ask_words)
    voice_row = Row("Talking to him", look_at_voice, "Test my microphone", test_voice)
    window = Window()
    start = style.PaperButton("Start the Brokerman", fill=style.PURPLE, size=19)
    again = style.PaperButton("Check again", size=15)
    message = label(trouble and f"He did not start: {trouble}", 14, style.DANGER)
    message.setVisible(bool(trouble))
    window.box.addWidget(style.Poster("Before we do business", 30))
    window.box.addWidget(label("Two he needs, two are up to you. Nothing is installed without your yes.", 15, style.FADED))
    window.rows = [log_row, pictures_row, words_row, voice_row]
    for row in window.rows:
        window.box.addWidget(row)
    window.box.addWidget(label("In Deadlock's video settings, use borderless windowed, or he stays hidden.", 14, style.FADED))
    window.box.addWidget(message)
    foot = QHBoxLayout()
    foot.addWidget(again)
    foot.addStretch()
    foot.addWidget(start)
    window.box.addLayout(foot)

    def check_all(first=False):
        for row in window.rows:
            if first or row.state != BUSY:
                row.check()

    def go():
        busy = [row.title for row in window.rows[2:] if row.state == BUSY and "ownload" in row.detail.text()]
        if busy and not yes("Still downloading", "Starting him now stops the download. Start anyway?"):
            return
        SEEN_FILE.write_text(json.dumps({"seen": True}), encoding="utf-8")
        start.setEnabled(False)
        start.setText("Starting...")
        rest_ollama()
        threading.Thread(target=lambda: mail.started.emit(start_overlay(args)), daemon=True).start()

    def on_started(wrong):
        if not wrong:
            window.close()
            return
        start.setEnabled(True)
        message.setText(f"He did not start: {wrong}\nThe details are in {START_LOG}")
        message.show()
        window.refresh()

    mail.words.connect(lambda row, words: row.show_state(BUSY, words))
    mail.looked.connect(on_looked)
    mail.failed.connect(on_failed)
    mail.heard.connect(on_heard)
    mail.started.connect(on_started)
    again.clicked.connect(lambda: check_all())
    start.clicked.connect(go)
    check_all(first=True)
    window.show()
    code = app.exec()
    rest_ollama()
    return code


def main() -> int:
    args = [a for a in sys.argv[1:] if a in OVERLAY_ARGS]
    trouble = ""
    try:
        import PyQt6.QtWidgets, live_api  # noqa: E401,F401
    except ImportError as e:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, f"A part of him is missing: {e}\n\nRun setup.bat once, or extract the whole zip again.", "Deadlock Brokerman", 0x10)
        return 1
    if "--setup" not in sys.argv:
        ready = look_at_pictures()[0] == READY if "--demo" in args else seen() and needed_is_ready()
        if ready:
            trouble = start_overlay(args)
            if not trouble:
                return 0
    return open_window(args, trouble)


if __name__ == "__main__":
    sys.exit(main())
