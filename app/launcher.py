"""
Start here: python launcher.py [--setup] [--demo] [--lore]

Opens a window with Start in the middle. It looks for every piece the Brokerman uses, and says so when
something he needs is missing. "Change settings" shows each piece and gets the rest after a click.
--setup opens the settings. --demo starts the saved match at once. Nothing is installed without a yes.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
START_LOG = HERE / "overlay_start.log"
OPTION = "-condebug"
MODEL_URL = "https://registry-1.docker.io/v2/ai/llama3.2/blobs/sha256:"  # plus its checksum, see broker_engine.py
MODEL_TOKEN_URL = "https://auth.docker.io/token?service=registry.docker.io&scope=repository:ai/llama3.2:pull"
RUNTIME_URL = ("https://files.pythonhosted.org/packages/98/33/be9ef68901200813fc174a06758b4ae48ca4eb58fa783280dd879d5fd048/"
               "msvc_runtime-14.51.36231-cp312-cp312-win_amd64.whl")
RUNTIME_BYTES = 2052033
RUNTIME_SHA256 = "89f70d1a37bb64164cdb09d02dd82d6b1400e1310be2995b4ed5a9f23efe2222"
RUNTIME_FILES = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")
STARTS_IN_S = 40     # the first start on a slow disk, with a virus scanner reading along, takes a while
IS_UP = "He is up."  # what overlay.py writes to the start log then
ERROR_LOG = HERE / "overlay_errors.log"
LOCKED = "Windows does not let him write in this folder. Move his whole folder to Documents or the desktop and start him there."
OVERLAY_ARGS = ("--demo", "--lore")
# The download starts him with -E -s, so another Python's settings and packages on this PC stay out. Passed on.
PYTHON_FLAGS = [flag for flag, is_on in (("-E", sys.flags.ignore_environment), ("-s", sys.flags.no_user_site)) if is_on]
# Other programs set these for everybody, and then Qt looks for its Windows part in their folders and gives up.
FOREIGN_QT = ("QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "QT_QPA_PLATFORM")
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


# --- His own words: broker_engine.py's server and model ---

def look_at_words() -> tuple[str, str]:
    import broker_engine
    lacking = broker_engine.missing()
    if not lacking:
        return READY, "He answers in his own words. It all runs on your PC."
    size = "about 2 GB" if "model" in lacking else "about 40 MB"
    return OPTIONAL, (f"Lets him answer anything. One download of {size}, and it all runs on your PC, in about 2.3 GB of memory. "
                      "Without it he keeps to written lines.")


def _download(url: str, target: Path, size: int, sha256: str, tell, words: str, token=lambda: ""):
    """Carries on where it stopped, also after a restart. Only a file with the right checksum gets its name."""
    part = target.with_name(target.name + ".part")
    target.parent.mkdir(parents=True, exist_ok=True)
    tries = 0
    while (done := part.stat().st_size if part.is_file() else 0) < size:
        request = urllib.request.Request(url, headers={"Range": f"bytes={done}-"} if done else {})
        if key := token():
            request.add_unredirected_header("Authorization", f"Bearer {key}")  # never sent on to the storage host
        try:
            with urllib.request.urlopen(request, timeout=60) as reply, open(part, "ab" if reply.status == 206 else "wb") as out:
                done = out.tell()
                while block := reply.read(1 << 20):
                    out.write(block)
                    done += len(block)
                    tries = 0
                    tell(f"{words}: {done / 1e6:.0f} of {size / 1e6:.0f} MB")
        except OSError:
            tries += 1
            if tries == 4:
                raise Trouble("The connection broke off. Try again, it carries on where it stopped.")
            tell(f"{words}: the connection broke off, trying again...")
            time.sleep(3 * tries)
        else:
            tries += part.stat().st_size < size
            if tries == 4:
                raise Trouble("The download keeps breaking off. Try again later, it carries on where it stopped.")
    tell("Checking the file...")
    with open(part, "rb") as file:
        good = hashlib.file_digest(file, "sha256").hexdigest() == sha256
    if not good:
        part.unlink()
        raise Trouble("The file that arrived is not the one he was tested with, so it was not used. Try again.")
    part.replace(target)


def get_engine(folder: Path, tell):
    """llama.cpp's server and the Visual C++ files it needs. packaging/build_zip.py uses this too."""
    import broker_engine as e
    work = folder.with_name(folder.name + ".new")
    shutil.rmtree(work, ignore_errors=True)
    server, runtime = work / "server.zip", work / "runtime.zip"
    _download(e.ENGINE_URL, server, e.ENGINE_BYTES, e.ENGINE_SHA256, tell, "Getting his engine")
    _download(RUNTIME_URL, runtime, RUNTIME_BYTES, RUNTIME_SHA256, tell, "Getting his engine")
    wanted = (lambda name: name in e.ENGINE_FILES or name.startswith(e.ENGINE_FILES_START) and name.endswith(".dll"),
              lambda name: name in RUNTIME_FILES)
    for packed, is_wanted in zip((server, runtime), wanted):
        with zipfile.ZipFile(packed) as z:
            for member in z.namelist():
                name = member.rsplit("/", 1)[-1]
                if name and is_wanted(name):  # by name only, and only into this folder
                    (work / name).write_bytes(z.read(member))
        packed.unlink()
    lacking = [name for name in (*e.ENGINE_FILES, *RUNTIME_FILES) if not (work / name).is_file()]
    if lacking:
        raise Trouble(f"His engine is not complete: {', '.join(lacking)}")
    shutil.rmtree(folder, ignore_errors=True)
    work.replace(folder)


def _model_token() -> str:
    """Docker Hub gives one to anybody, for ten minutes or so, without an account."""
    with urllib.request.urlopen(MODEL_TOKEN_URL, timeout=30) as reply:
        return json.loads(reply.read().decode("utf-8"))["token"]


def get_words(tell):
    import broker_engine as e
    lacking = e.missing()
    if "engine" in lacking:
        get_engine(e.ENGINE_DIR, tell)
    if "model" in lacking:
        _download(MODEL_URL + e.MODEL_SHA256, e.MODEL_DIR / e.MODEL_NAME, e.MODEL_BYTES, e.MODEL_SHA256, tell,
                  "Getting his language model", _model_token)
    tell("Trying him out...")
    try:
        answer = e.ENGINE.chat([{"role": "user", "content": "Say hello in one word."}], 120, max_tokens=8)
    except OSError:
        answer = ""
    finally:
        e.ENGINE.close()
    if not answer.strip() and not e.enough_memory():
        raise Trouble("Everything is here, but this PC has too little free memory right now. He keeps to his written lines until there is more.")
    if not answer.strip():
        raise Trouble("Everything is here, but the language model does not run on this PC. He keeps to his written lines.")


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
        done = subprocess.run([_console_python(), *PYTHON_FLAGS, "-m", "pip", "install", "--only-binary=:all:", *setup_voice.PACKAGES],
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

def can_write() -> bool:
    """No in Program Files, for one, or where Windows protects a folder."""
    test = HERE / "broker_setup.test"
    try:
        test.write_text("", encoding="utf-8")
        test.unlink()
        return True
    except OSError:
        return False


def _read(log: Path, since: float = 0.0) -> str:
    try:
        return log.read_text(encoding="utf-8", errors="replace").strip() if log.stat().st_mtime >= since else ""
    except OSError:
        return ""


def start_overlay(args: list[str]) -> str:
    """Starts overlay.py. Returns what went wrong, or an empty string when he is up."""
    began = time.time()
    try:
        log = open(START_LOG, "w", encoding="utf-8")
    except OSError:
        return LOCKED
    with log:
        him = subprocess.Popen([sys.executable, *PYTHON_FLAGS, str(HERE / "overlay.py"), *args], cwd=HERE, close_fds=True,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log)
    while time.time() - began < STARTS_IN_S:
        try:
            code = him.wait(0.25)
            break
        except subprocess.TimeoutExpired:
            if IS_UP in _read(START_LOG):
                return ""
    else:
        return ""
    if not code:
        return ""
    # A Python error is in his own error log, a crash below Python only in the start log.
    said = _read(ERROR_LOG, began - 2) or _read(START_LOG)
    return said.splitlines()[-1].strip() if said else f"He stopped at once (code {code})."


def is_running() -> bool:
    """His button on the taskbar is a window that always stays minimized."""
    if sys.platform != "win32":
        return False
    import ctypes
    user = ctypes.windll.user32
    user.FindWindowW.restype = ctypes.c_void_p
    window = user.FindWindowW(None, "Deadlock Brokerman")
    return bool(window and user.IsIconic(ctypes.c_void_p(window)))


# --- The window ---

def _log_error(kind, value, tb):
    """Without this hook Qt closes the window on the spot, and pythonw has no console to say why."""
    try:
        with open(ERROR_LOG, "a", encoding="utf-8") as log:
            log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} launcher\n{''.join(traceback.format_exception(kind, value, tb))}\n")
    except OSError:
        pass


def open_window(args: list[str], trouble: str = "", settings: bool = False) -> int:
    from PyQt6.QtCore import QEvent, QObject, Qt, QTimer, QUrl, pyqtSignal
    from PyQt6.QtGui import QDesktopServices, QFont, QFontMetrics, QPainter
    from PyQt6.QtWidgets import QApplication, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout, QWidget
    import broker_mark
    import broker_style as style
    import live_api

    app = QApplication.instance() or QApplication(sys.argv)
    was_running, is_locked = is_running(), not can_write()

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
        if row is pictures_row and state == NEEDED and not tried and not is_locked:  # small and always needed, so no click for it
            tried.append(row)
            row.go()

    def on_failed(row, words):
        row.show_state(NEEDED if row in (log_row, pictures_row) else OPTIONAL, words)

    def yes(title, text) -> bool:
        return QMessageBox.question(window, title, text) == QMessageBox.StandardButton.Yes

    def ask_words() -> bool:
        import broker_engine
        need = 2.1 if "model" in broker_engine.missing() else 0.2
        free = shutil.disk_usage(HERE).free / 1e9
        if free < need + 1:
            QMessageBox.information(window, "Not enough room", f"This needs about {need:.1f} GB and the drive has {free:.1f} GB free.")
            return False
        return yes("His own words", f"Download his language model, Llama 3.2, about {need:.1f} GB?\n\n"
                   "It goes into his own folder, runs on your PC and is gone when you delete him. Built with Llama.")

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
            broker_mark.dress(self)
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
            """What the first page says: the one thing that is still in the way, or nothing."""
            log, pictures = self.rows[:2]
            is_getting = pictures.state == BUSY
            start.setEnabled(not is_getting and not starting)
            demo.setEnabled(not is_getting and not starting)
            start.setText("Starting..." if starting else "Start again" if was_running else "Start")
            hint.setText("In Deadlock's video settings, use borderless windowed, or he stays hidden.")
            first = pictures if pictures.state != READY else log if log.state == NEEDED else None
            if first:
                hint.setText(first.detail.text().replace("Without it he can't see your match.", "He can't see your match yet.")
                             .replace(OPTION, OPTION[0] + "\u2060" + OPTION[1:]))  # never broken after the dash
            elif was_running:
                hint.setText("He is already running. Click his button on the taskbar for his shop.")
            fix.setVisible(bool(first) and first.state == NEEDED)
            if first:
                fix.setText(first.button.text())
            QTimer.singleShot(0, self.settle)

        def turn_to(self, page):
            for other in (home, *parts):
                other.setVisible((other is home) == (page is home))
            self.refresh()

        def keyPressEvent(self, event):
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and start.isVisible():
                start.click()

        def changeEvent(self, event):
            """Back from Steam: look again, without a click."""
            super().changeEvent(event)
            if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow() and self.rows and self.rows[0].state == NEEDED:
                self.rows[0].check()

        def settle(self):
            """Qt cuts wrapped text off in nested layouts, so each text gets its height by hand."""
            for row in self.rows:
                metrics = QFontMetrics(row.detail.font())
                words = metrics.boundingRect(0, 0, 425, 999, Qt.TextFlag.TextWordWrap, row.detail.text())
                row.detail.setFixedHeight(words.height() + 4)
            words = QFontMetrics(hint.font()).boundingRect(0, 0, 460, 999, Qt.TextFlag.TextWordWrap, hint.text())
            hint.setFixedHeight(words.height() + 6)
            page.invalidate()
            page.activate()
            home.setFixedHeight(page.sizeHint().height())
            # Not adjustSize: it stops at two thirds of the screen, and on a small laptop the words were cut.
            screen = self.screen().availableGeometry()
            room = screen.height() - 40  # his title bar
            for edge, gap in ((26, 8), (16, 3), (10, 0)):
                self.box.setContentsMargins(34, edge, 34, edge + 2)
                self.box.setSpacing(gap)
                self.box.activate()
                tall = max(self.box.totalHeightForWidth(self.width()), self.box.sizeHint().height())
                if tall <= room:
                    break
            self.setFixedHeight(tall)
            below = self.frameGeometry().bottom() - screen.bottom()
            if below > 0:
                self.move(self.x(), max(screen.top(), self.y() - below))

        def closeEvent(self, event):
            event.accept()
            app.quit()

    log_row = Row("Deadlock's game log", look_at_log, "Open in Steam", open_steam, copy_option)
    pictures_row = Row("Hero and item pictures", look_at_pictures, "Download", get_pictures)
    words_row = Row("His own words", look_at_words, "Set up", get_words, ask_words)
    voice_row = Row("Talking to him", look_at_voice, "Test my microphone", test_voice)
    window = Window()
    starting = []  # holds something while he is being started

    # The first page: him, Start, and the one thing that is in the way.
    home = QWidget()
    page = QVBoxLayout(home)
    page.setContentsMargins(0, 0, 0, 0)
    page.setSpacing(12)
    start = style.PaperButton("Start", fill=style.PURPLE, size=34, seed=8)
    start.setMinimumWidth(300)
    hint = label("", 15, style.FADED)
    hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
    hint.setFixedWidth(460)
    font = QFont(style.body_family())
    font.setPixelSize(15)
    hint.setFont(font)
    hint.setStyleSheet(f"color: {style.FADED}; border: none; background: transparent;")
    fix = style.PaperButton("", fill=style.LIME, ink=style.INK, size=17, seed=5)
    demo = style.PaperButton("Try the demo", size=15, seed=6)
    change = style.PaperButton("Change settings", size=15, seed=7)
    for part in (style.Portrait(170), style.Poster("Deadlock Brokerman", 34), start, hint, fix):
        page.addWidget(part, 0, Qt.AlignmentFlag.AlignHCenter)
    foot = QHBoxLayout()
    foot.addWidget(demo)
    foot.addStretch()
    foot.addWidget(change)
    page.addSpacing(6)
    page.addLayout(foot)

    # The second page: every piece, and what to do about it.
    back = style.PaperButton("Done", fill=style.PURPLE, size=19)
    again = style.PaperButton("Check again", size=15)
    shortcut = style.PaperButton("Desktop icon", size=15)
    window.rows = [log_row, pictures_row, words_row, voice_row]
    buttons = QWidget()
    foot = QHBoxLayout(buttons)
    foot.setContentsMargins(0, 0, 0, 0)
    foot.addWidget(again)
    foot.addWidget(shortcut)
    foot.addStretch()
    foot.addWidget(back)
    parts = [
        style.Poster("Before we do business", 30),
        label("Two he needs, two are up to you. Nothing is installed without your yes.", 15, style.FADED),
        *window.rows,
        label("In Deadlock's video settings, use borderless windowed, or he stays hidden.", 14, style.FADED),
    ]
    message = label(trouble and f"He did not start: {trouble}", 14, style.DANGER)
    if not trouble and is_locked:
        trouble = LOCKED
        message.setText(LOCKED)
    message.setVisible(bool(trouble))
    for part in (home, *parts, message, buttons):
        window.box.addWidget(part)
    parts.append(buttons)

    def check_all(first=False):
        for row in window.rows:
            if first or row.state != BUSY:
                row.check()

    def go(how):
        if starting:
            return
        busy = [row.title for row in window.rows[2:] if row.state == BUSY and "ownload" in row.detail.text()]
        if busy and not yes("Still downloading", "Starting him now stops the download. Start anyway?"):
            return
        starting.append(how)
        window.refresh()
        threading.Thread(target=lambda: mail.started.emit(start_overlay(how)), daemon=True).start()

    def put_on_desktop():
        try:
            broker_mark.make_shortcut(broker_mark.desktop())
            shortcut.setText("On your desktop")
        except Exception as e:
            message.setText(f"Windows did not make the icon: {e}")
            message.show()
        window.refresh()

    def on_started(wrong):
        if not wrong:
            window.close()
            return
        starting.clear()
        message.setText(f"He did not start: {wrong}\nThe details are in {START_LOG}")
        message.show()
        window.refresh()

    mail.words.connect(lambda row, words: row.show_state(BUSY, words))
    mail.looked.connect(on_looked)
    mail.failed.connect(on_failed)
    mail.heard.connect(on_heard)
    mail.started.connect(on_started)
    again.clicked.connect(lambda: check_all())
    start.clicked.connect(lambda: go(args))
    demo.clicked.connect(lambda: go([*args, "--demo"] if "--demo" not in args else args))
    fix.clicked.connect(lambda: (pictures_row if pictures_row.state == NEEDED else log_row).go())
    change.clicked.connect(lambda: window.turn_to(parts))
    back.clicked.connect(lambda: window.turn_to(home))
    shortcut.clicked.connect(put_on_desktop)
    window.turn_to(parts if settings else home)
    check_all(first=True)
    window.show()
    return app.exec()


def main() -> int:
    sys.excepthook = _log_error
    if sys.platform == "win32":
        for name in FOREIGN_QT:  # before the first import of Qt, and overlay.py inherits it
            os.environ.pop(name, None)
    args = [a for a in sys.argv[1:] if a in OVERLAY_ARGS]
    trouble = ""
    try:
        import PyQt6.QtWidgets, live_api  # noqa: E401,F401
    except ImportError as e:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, f"A part of him is missing: {e}\n\nInstall him again, or extract the whole zip again.", "Deadlock Brokerman", 0x10)
        return 1
    try:  # his own name and logo, and from the source a start button with it, which the download has already
        import broker_mark
        broker_mark.claim()
        if not broker_mark.PROGRAM.is_file():
            broker_mark.make_shortcut(HERE.parent)
    except Exception:  # a folder Windows does not let him write to, for one
        pass
    if "--demo" in args and "--setup" not in sys.argv and look_at_pictures()[0] == READY:
        trouble = start_overlay(args)
        if not trouble:
            return 0
    return open_window(args, trouble, "--setup" in sys.argv)


if __name__ == "__main__":
    sys.exit(main())
