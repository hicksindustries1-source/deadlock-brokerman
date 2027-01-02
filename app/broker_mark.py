"""
His logo in Windows: the taskbar button, the setup window and the shortcut.

Windows shows Python's own icon for a Python script until the program names itself. claim() does that,
before the first window. Everything here is an extra: when Windows refuses, he runs without it.
"""
import ctypes
import importlib
import subprocess
import sys
from pathlib import Path

_QT = next(name for name in ("PyQt6", "PySide6", "PyQt5") if f"{name}.QtWidgets" in sys.modules)
_core, _gui, _widgets = (importlib.import_module(f"{_QT}.{part}") for part in ("QtCore", "QtGui", "QtWidgets"))
Qt = _core.Qt

HERE = Path(__file__).resolve().parent
APP_NAME = "Deadlock Brokerman"
APP_ID = "DeadlockBrokerman.Overlay"  # what Windows groups his windows and his pinned icon by
ICON_FILE = HERE / "assets" / "logo" / "brokerman.ico"
PROGRAM = HERE.parent / f"{APP_NAME}.exe"  # in the download. It starts the launcher, see packaging/brokerman.c
ON_WINDOWS = sys.platform == "win32"


def claim():
    """Call before QApplication: this process is the Brokerman, not Python."""
    if ON_WINDOWS:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(APP_ID))


def icon():
    return _gui.QIcon(str(ICON_FILE))


# --- Windows' own shortcut and window settings, without another package ---

class _Guid(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]

    def __init__(self, text: str):
        import uuid
        super().__init__((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))


class _Key(ctypes.Structure):
    _fields_ = [("group", _Guid), ("number", ctypes.c_uint32)]


class _Value(ctypes.Structure):  # a PROPVARIANT that holds text
    _fields_ = [("kind", ctypes.c_ushort), ("_pad", ctypes.c_ushort * 3), ("text", ctypes.c_wchar_p), ("_rest", ctypes.c_void_p)]


_APP_GROUP = "9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"
_ID, _COMMAND, _ICON, _NAME = 5, 2, 3, 4
_STORE = "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"
_TEXT = 31


def _call(thing, slot: int, *args):
    """Calls one function of a Windows object by its place in the object's table."""
    table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    kinds = [ctypes.c_void_p if not isinstance(a, (ctypes.c_wchar_p, ctypes.c_int)) else type(a) for a in args]
    code = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *kinds)(table[slot])(thing, *args)
    if code < 0:
        raise OSError(f"Windows said {code & 0xFFFFFFFF:#x}")


def _as(thing, face: str):
    """The same object, seen as something else (QueryInterface)."""
    guid, out = _Guid(face), ctypes.c_void_p()
    _call(thing, 0, ctypes.addressof(guid), ctypes.addressof(out))
    return out


def _release(*things):
    for thing in things:
        if thing:
            table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(thing)


def _set(store, texts: dict):
    for number, text in texts.items():
        key, value = _Key(_Guid(_APP_GROUP), number), _Value(_TEXT)
        value.text = text
        _call(store, 6, ctypes.addressof(key), ctypes.addressof(value))


def _starter() -> tuple[str, str]:
    """What starts him: his program, or from the source this Python without its console, and the launcher."""
    if PROGRAM.is_file():
        return str(PROGRAM), ""
    beside = Path(sys.executable).with_name("pythonw.exe")
    return str(beside if beside.is_file() else sys.executable), subprocess.list2cmdline([*subprocess._args_from_interpreter_flags(), str(HERE / "launcher.py")])


def make_shortcut(folder: Path) -> Path:
    """Writes "Deadlock Brokerman" with his logo into folder. Replaces an older one."""
    target, where = _starter(), Path(folder) / f"{APP_NAME}.lnk"
    ole = ctypes.windll.ole32
    began = ole.CoInitialize(None) >= 0  # fine when Qt has done it already
    link = store = file = None
    try:
        link = ctypes.c_void_p()
        kind, face = _Guid("00021401-0000-0000-C000-000000000046"), _Guid("000214F9-0000-0000-C000-000000000046")
        if ole.CoCreateInstance(ctypes.byref(kind), None, 1, ctypes.byref(face), ctypes.byref(link)) < 0:
            raise OSError("no shortcut maker")
        _call(link, 20, ctypes.c_wchar_p(target[0]))
        _call(link, 11, ctypes.c_wchar_p(target[1]))
        _call(link, 9, ctypes.c_wchar_p(str(HERE.parent)))
        _call(link, 7, ctypes.c_wchar_p("The Broker, in your corner"))
        _call(link, 17, ctypes.c_wchar_p(str(ICON_FILE)), ctypes.c_int(0))
        store = _as(link, _STORE)
        _set(store, {_ID: APP_ID})
        _call(store, 7)
        file = _as(link, "0000010B-0000-0000-C000-000000000046")
        _call(file, 6, ctypes.c_wchar_p(str(where)), ctypes.c_int(1))
    finally:
        _release(file, store, link)
        if began:
            ole.CoUninitialize()
    return where


def desktop() -> Path:
    """Also right when OneDrive has moved it."""
    places = _core.QStandardPaths
    return Path(places.writableLocation(getattr(places, "StandardLocation", places).DesktopLocation))


def dress(window):
    """His name and logo on a window, and what "Pin to taskbar" on its button starts later."""
    window.setWindowTitle(APP_NAME)
    window.setWindowIcon(icon())
    if not ON_WINDOWS:
        return
    store, face = ctypes.c_void_p(), _Guid(_STORE)
    find = ctypes.windll.shell32.SHGetPropertyStoreForWindow
    find.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    if find(int(window.winId()), ctypes.addressof(face), ctypes.addressof(store)) < 0:
        return
    program, script = _starter()
    try:
        # The name of the app goes last: Windows reads the others when it is set.
        _set(store, {_COMMAND: f'"{program}" {script}'.strip(), _NAME: APP_NAME, _ICON: f"{ICON_FILE},0", _ID: APP_ID})
    finally:
        _release(store)


class TaskbarButton(_widgets.QWidget):
    """
    His button on the taskbar. The cards stay out of it, because a card that asks for attention there
    would bring the taskbar up over the game. This window has nothing to show and always stays
    minimized: a click on the button opens or closes his shop, Close window closes him.
    """
    pressed = getattr(_core, "pyqtSignal", None) or _core.Signal
    pressed = pressed()

    def __init__(self):
        super().__init__()
        kinds = getattr(Qt, "WindowType", Qt)
        self.setWindowFlags(kinds.Window | kinds.FramelessWindowHint | kinds.WindowSystemMenuHint | kinds.WindowMinimizeButtonHint)
        self.setAttribute(getattr(Qt, "WidgetAttribute", Qt).WA_ShowWithoutActivating)  # never takes the game's keyboard
        self.setWindowOpacity(0.0)
        self.resize(1, 1)
        self._answering = False
        dress(self)
        self.show()
        self._shrink(7)

    def _shrink(self, how: int = 6):
        """
        Minimized: 7 leaves the keyboard where it is, 6 hands it back to the window before, such as the game.
        Qt's own showMinimized leaves a window like this one open.
        """
        if ON_WINDOWS:
            ctypes.windll.user32.ShowWindow(ctypes.c_void_p(int(self.winId())), how)
        else:
            self.showMinimized()

    def changeEvent(self, event):
        super().changeEvent(event)
        kinds = getattr(_core.QEvent, "Type", _core.QEvent)
        if event.type() == kinds.WindowStateChange and self.isVisible() and not self.isMinimized() and not self._answering:
            self._answering = True  # one click can report itself twice, and twice would shut the shop again
            _core.QTimer.singleShot(0, self._was_pressed)

    def _was_pressed(self):
        self._shrink()
        _core.QTimer.singleShot(250, self._ready_again)
        self.pressed.emit()

    def _ready_again(self):
        self._answering = False
        if not self.isMinimized():
            self._shrink()

    def closeEvent(self, event):
        event.accept()
        _widgets.QApplication.quit()
