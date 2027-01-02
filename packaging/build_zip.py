"""
Builds the download: python build_zip.py SOURCE_FOLDER OUTPUT_FOLDER

Takes only the files named below from SOURCE_FOLDER, adds the official Python for Windows and
the pinned packages, and writes one zip that needs no install. Personal files (Steam ID, notes,
screenshots, logs) and Valve's pictures are never copied, because nothing is copied by default.
"""
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PYTHON_URL = "https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg"
PYTHON_SHA256 = "0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8"
CODE = """overlay.py live_api.py agent.py fight_calls.py broker_deals.py broker_auto.py broker_style.py
broker_lore.py broker_manners.py broker_ears.py broker_mind.py
broker_switches.py broker_habits.py broker_live.py setup_voice.py launcher.py broker_engine.py broker_mark.py broker_season.py
broker_sound.py broker_meep.py broker_ranked.py broker_goods.py broker_curses.py broker_skins.py broker_talks.py""".split()
DATA = """broker_lore.json broker_odds.json broker_ties.json broker_manners.json broker_items.json broker_counters.json fight_calls.json deadlock_data.json counter_matrix.json
deadlock_heroes_cache.json demo_match.json voice_pieces.txt tessdata/eng.traineddata assets/logo/brokerman.ico""".split()
FONTS = ["Laila-OFL.txt", "Laila-SemiBold.ttf", "Piedra-OFL.txt", "Piedra-Regular.ttf"]

# The overlay draws plain windows and uses a local socket. Everything else in Qt is dead weight.
QT_DLLS = ("Qt6Core", "Qt6Gui", "Qt6Widgets", "Qt6Network", "Qt6Svg", "msvcp140", "vcruntime140", "concrt140")
QT_BINDINGS = ("QtCore", "QtGui", "QtWidgets", "QtNetwork", "sip")
QT_PLUGINS = ("platforms", "styles", "imageformats", "iconengines")


def fetch_python() -> bytes:
    cached = HERE / ".cache" / "python.nupkg"
    if not cached.exists():
        cached.parent.mkdir(exist_ok=True)
        with urllib.request.urlopen(PYTHON_URL, timeout=120) as r:
            cached.write_bytes(r.read())
    raw = cached.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PYTHON_SHA256:
        raise SystemExit("The Python download does not match its known checksum.")
    return raw


def unpack_python(target: Path):
    skip = ("include/", "libs/", "Lib/test/", "Lib/idlelib/", "Lib/tkinter/", "Lib/lib2to3/", "Lib/turtledemo/", "Lib/ensurepip/")
    with zipfile.ZipFile(io.BytesIO(fetch_python())) as z:
        for info in z.infolist():
            name = info.filename
            if info.is_dir() or not name.startswith("tools/") or name[6:].startswith(skip):
                continue
            out = target / name[6:]
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(z.read(info))


def install_packages(site: Path):
    subprocess.check_call([
        sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--no-compile", "--only-binary=:all:",
        "--platform", "win_amd64", "--python-version", "3.12", "--target", str(site), "--upgrade",
        "-r", str(HERE / "pinned.txt"),
    ])
    qt = site / "PyQt6" / "Qt6"
    for f in list((qt / "bin").iterdir()):
        if not f.name.startswith(QT_DLLS):
            f.unlink()
        elif f.stem.startswith("Qt6") and f.stem not in QT_DLLS:
            f.unlink()  # Qt6SvgWidgets and the like
    for d in list((qt / "plugins").iterdir()):
        if d.name not in QT_PLUGINS:
            shutil.rmtree(d)
    for d in list(qt.iterdir()):
        if d.is_dir() and d.name not in ("bin", "plugins"):
            shutil.rmtree(d)
    for f in list((site / "PyQt6").iterdir()):
        if f.suffix == ".pyi" or (f.suffix == ".pyd" and f.name.split(".")[0] not in QT_BINDINGS):
            f.unlink()
        elif f.name in ("bindings", "uic", "lupdate"):
            shutil.rmtree(f)
    for f in (site / "cv2").glob("opencv_videoio_ffmpeg*.dll"):
        f.unlink()  # video files only, never used here
    for d in list((site / "numpy").rglob("tests")):
        shutil.rmtree(d)
    shutil.rmtree(site / "bin", ignore_errors=True)


def make_program(target: Path, icon: Path):
    """"Deadlock Brokerman.exe" from packaging/program, with his logo. Needs MinGW's gcc, on Windows or Linux."""
    tools = [shutil.which(f"x86_64-w64-mingw32-{name}") or os.name == "nt" and shutil.which(name) for name in ("gcc", "windres")]
    if not all(tools):
        raise SystemExit("MinGW's gcc and windres are missing. On Ubuntu: apt install gcc-mingw-w64-x86-64")
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        for f in (HERE / "program").iterdir():
            shutil.copyfile(f, work / f.name)
        shutil.copyfile(icon, work / "brokerman.ico")
        rc = work / "brokerman.rc"
        rc.write_text(rc.read_text().replace("VERSION_NUMBERS", ",".join(version().split(".")) + ",0"))
        subprocess.check_call([tools[1], "brokerman.rc", "-O", "coff", "-o", "logo.o"], cwd=work)
        subprocess.check_call([tools[0], "-O2", "-s", "-static", "-municode", "-mwindows", "-Wall", "brokerman.c", "logo.o", "-o", "him.exe"], cwd=work)
        shutil.copyfile(work / "him.exe", target)


def version() -> str:
    """From the tag he is built for, v1.2.3."""
    tag = re.fullmatch(r"v(\d+\.\d+\.\d+)", os.environ.get("GITHUB_REF_NAME", ""))
    return tag.group(1) if tag else "0.0.0"


def add_speech_model(target: Path, setup_voice: str):
    """The four tested files, so voice works without a download. Checked against setup_voice.py's own checksums."""
    wanted = dict(re.findall(r'"([\w.-]+\.(?:onnx|txt))": "([0-9a-f]{64})"', setup_voice))
    if len(wanted) != 4:
        raise SystemExit("setup_voice.py no longer lists four model files.")
    packed = HERE / ".cache" / "model" / "brokerman-speech-model.tar.bz2"  # the speech-model branch, checked out here
    if not packed.is_file():
        packed.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen("".join(re.search(r'MODEL_URL = \(\s*"(.+)"\s*"(.+)"', setup_voice).groups()), timeout=120) as r:
            packed.write_bytes(r.read())
    target.mkdir()
    with tarfile.open(packed) as archive:
        for member in archive:
            name = Path(member.name).name
            if member.isfile() and name in wanted:
                data = archive.extractfile(member).read()
                if hashlib.sha256(data).hexdigest() != wanted.pop(name):
                    raise SystemExit(f"{name} is not the speech model he was tested with.")
                (target / name).write_bytes(data)
    if wanted:
        raise SystemExit(f"The speech model is not complete: {', '.join(wanted)}")


def main():
    source, out = Path(sys.argv[1]) / "app", Path(sys.argv[2])
    names = CODE + DATA + [f"assets/fonts/{n}" for n in FONTS]
    missing = [n for n in names if not (source / n).is_file()]
    if missing:
        raise SystemExit(f"Missing from the source folder: {', '.join(missing)}")
    for n in CODE:  # a new app file that nobody added to the list above would break the download
        used = re.findall(r"^\s*(?:from|import) (\w+)", (source / n).read_text(encoding="utf-8"), re.M)
        forgotten = [m for m in used if (source / f"{m}.py").is_file() and f"{m}.py" not in CODE]
        if forgotten:
            raise SystemExit(f"{n} needs {', '.join(forgotten)}.py. Add it to CODE.")
    sys.path.insert(0, str(source))
    import broker_engine
    import launcher
    root = out / "Deadlock-Brokerman"
    if root.exists():
        shutil.rmtree(root)
    app = root / "app"
    app.mkdir(parents=True)
    unpack_python(root / "python")
    install_packages(root / "python" / "Lib" / "site-packages")
    for name in names:
        (app / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, app / name)
    add_speech_model(app / "voice", (source / "setup_voice.py").read_text(encoding="utf-8"))
    engine = HERE / ".cache" / f"engine-{launcher.RUNTIME_SHA256[:8]}-{broker_engine.ENGINE_SHA256[:8]}"
    if not engine.is_dir():
        launcher.get_engine(engine, lambda words: None)
    shutil.copytree(engine, app / "engine")
    shutil.copytree(HERE / "licenses", root / "licenses")
    make_program(root / "Deadlock Brokerman.exe", source / "assets/logo/brokerman.ico")
    for f in (HERE / "files").iterdir():  # first steps, licences, and a way in when a virus scanner takes the program away
        text = f.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\n", "\r\n")
        (root / f.name).write_bytes(text.encode("utf-8"))
    zip_path = out / "Deadlock-Brokerman-Windows.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(root.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(out).as_posix())
    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    (out / "SHA256.txt").write_text(f"{digest}  {zip_path.name}\n")
    print(f"{zip_path}  {zip_path.stat().st_size / 1e6:.1f} MB  {digest}")


if __name__ == "__main__":
    main()
