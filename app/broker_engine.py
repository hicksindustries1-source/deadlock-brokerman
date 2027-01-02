"""
Runs the language model behind his own replies, on this PC. Nothing has to be installed.

engine/  llama.cpp's own server (MIT license). One build for graphics cards of any maker, and for none at all.
model/   Llama 3.2 3B Instruct as one .gguf file. Any other single .gguf there is used instead when it is missing,
         and so is the copy that Ollama keeps when it is installed.

He starts the server without a window when he needs it and stops it after a while without talk and when the
overlay closes, also when a match begins if he may not use his own words there. It only listens on this PC, behind a key that is new every time.
No Qt in here: the launcher uses it too.
"""
import atexit
import ctypes
import http.client
import json
import os
import secrets
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE_DIR = HERE / "engine"
MODEL_DIR = HERE / "model"
PROGRAM = "llama-server.exe" if os.name == "nt" else "llama-server"
MODEL_NAME = "Llama-3.2-3B-Instruct-Q4_K_M.gguf"

# What the launcher downloads. The checksums are of the files this was tested with.
ENGINE_BUILD = "b12939"
ENGINE_URL = f"https://github.com/ggml-org/llama.cpp/releases/download/{ENGINE_BUILD}/llama-{ENGINE_BUILD}-bin-win-vulkan-x64.zip"
ENGINE_BYTES = 38115951
ENGINE_SHA256 = "c12b1deb323c3ec7158d6c16184fcd701b7da2ec5ad1c7d929c50931d3c14edf"
ENGINE_FILES = ("llama-server.exe", "llama-server-impl.dll", "llama-common.dll", "llama.dll", "mtmd.dll", "ggml.dll", "libomp.dll", "LICENSE-LLVM-OpenMP")
ENGINE_FILES_START = ("ggml-base", "ggml-cpu-", "ggml-vulkan")
MODEL_BYTES = 2019377440
MODEL_SHA256 = "91651317fc958f8e6b4f1414cd71e2529ad335b4a6af9c3add2f5f09c822fba0"

# Deadlock fills most of a graphics card by itself (it asks for 11 GB of a 12 GB card), and a game that runs out of
# that memory loses frames for good. So he thinks on the processor, and the card stays with the game.
USE_CARD = False
MOST_THREADS = 6        # more hardly helps, the memory is the slow part
# In a match: with every core taken, a recorded match fell from 190 to 98 frames while he thought. A core the game waits
# for holds up the whole picture, and a low priority does not change that. Two threads answered just as fast on a test PC.
MATCH_THREADS = 2
FREE_NEEDED = 3 * 2**30 # with less memory free than this he keeps to his written lines: the game would be pushed out to disk
CONTEXT = 3072          # tokens: who he is, about forty lines of your talk, his notes and his answer (broker_mind.HISTORY)
KEEP_PROMPTS_MB = 256   # what he has read before, so the next answer starts sooner. The server's own limit is 8 GB
START_S = 60            # a slow disk needs a while for 2 GB
IDLE_S = 10 * 60        # nobody talked for this long: the memory goes back
_LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never through a proxy


def engine_file() -> Path | None:
    program = ENGINE_DIR / PROGRAM
    return program if program.is_file() else None


def _ollama_copy() -> Path | None:
    """The same model as Ollama keeps it, so nobody downloads it twice."""
    root = Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")
    try:
        layers = json.loads((root / "manifests/registry.ollama.ai/library/llama3.2/3b").read_text(encoding="utf-8"))["layers"]
        layer = next(x for x in layers if x["mediaType"] == "application/vnd.ollama.image.model")
        blob = root / "blobs" / layer["digest"].replace(":", "-")
        return blob if blob.is_file() and blob.stat().st_size == layer["size"] else None
    except (OSError, ValueError, KeyError, TypeError, StopIteration, AttributeError, RuntimeError):
        return None


def model_file() -> Path | None:
    try:
        wanted = MODEL_DIR / MODEL_NAME
        if wanted.is_file() and wanted.stat().st_size == MODEL_BYTES:
            return wanted
        others = [f for f in MODEL_DIR.glob("*.gguf") if f != wanted and "mmproj" not in f.name.lower() and f.stat().st_size > 5e8]
        if others:
            return min(others, key=lambda f: f.name)
    except OSError:
        pass
    return _ollama_copy()


def missing() -> list[str]:
    """What the launcher still has to fetch: "engine", "model", both or nothing."""
    return [name for name, found in (("engine", engine_file()), ("model", model_file())) if not found]


def threads() -> int:
    """Fewer than the processor's real cores, the game needs the rest."""
    return max(2, min(MOST_THREADS, (os.cpu_count() or 4) // 2 - 1))


def enough_memory() -> bool:
    if os.name != "nt":
        return True
    try:
        class Memory(ctypes.Structure):
            _fields_ = [("size", ctypes.c_uint32), ("load", ctypes.c_uint32), ("total", ctypes.c_uint64), ("free", ctypes.c_uint64),
                        *((name, ctypes.c_uint64) for name in "abcde")]

        now = Memory(size=ctypes.sizeof(Memory))
        if not ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(now)):
            return True
        return now.free >= FREE_NEEDED
    except Exception:  # only a precaution
        return True


def _end_with_us(process: subprocess.Popen):
    """Windows closes it with the overlay, also when that crashes or is ended in the Task Manager."""
    if os.name != "nt":
        return None
    try:
        class Basic(ctypes.Structure):
            _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", ctypes.c_uint32), ("c", ctypes.c_size_t),
                        ("d", ctypes.c_size_t), ("e", ctypes.c_uint32), ("f", ctypes.c_size_t), ("g", ctypes.c_uint32), ("h", ctypes.c_uint32)]

        class Extended(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("m", ctypes.c_size_t * 4)]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.argtypes, kernel.CreateJobObjectW.restype = [ctypes.c_void_p, ctypes.c_wchar_p], ctypes.c_void_p
        kernel.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        kernel.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        job, info = kernel.CreateJobObjectW(None, None), Extended()
        info.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if job and kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            kernel.AssignProcessToJobObject(job, int(process._handle))
        return job  # open until we end, and then it closes the server
    except Exception as e:
        print(f"[engine] Could not tie the server to the overlay: {e!r}", flush=True)
        return None


class Engine:
    def __init__(self):
        self._server: subprocess.Popen | None = None
        self._port, self._key, self._job = 0, "", None
        self._starting = threading.Lock()   # one start at a time
        self._talking = threading.Lock()    # and one answer
        self._line: http.client.HTTPConnection | None = None  # the question he is working on
        self._drops = 0                     # counts drop(): older questions are not wanted any more
        self._stops = 0                     # counts stop(): a start that was called off gives up
        self._used = 0.0
        self._match = False                 # a match is on, so he takes less of the processor
        self._no_card = False               # the graphics card let it down once
        self._watch: threading.Timer | None = None

    def running(self) -> bool:
        return self._server is not None and self._server.poll() is None and bool(self._port)

    def make_room(self, match: bool) -> bool:
        """
        A match begins or ends. The server cannot change its threads while it runs, so it stops here and the next
        start takes the right number. True when it was running and did stop.
        """
        changed, self._match = match != self._match, match
        if not changed or threads() == MATCH_THREADS or not self.running():
            return False
        self.stop()
        return True

    def start(self, wait: float = START_S) -> bool:
        """Blocks until it can answer. False when a piece is missing, it does not start, or stop() was called meanwhile."""
        stops = self._stops
        with self._starting:
            if self.running():
                return True
            program, model = engine_file(), model_file()
            if not program or not model or stops != self._stops:
                return False
            if not enough_memory():
                print("[engine] Too little memory is free for the model, so it stays off for now.", flush=True)
                return False
            ends = time.monotonic() + wait
            for no_card in ((False, True) if USE_CARD and not self._no_card else (True,)):
                if self._launch(program, model, no_card, ends, stops):
                    self._no_card = no_card
                    self._used = time.monotonic()
                    self._look_after()
                    return True
                if stops != self._stops or time.monotonic() > ends:
                    return False
            return False

    def _launch(self, program: Path, model: Path, no_card: bool, ends: float, stops: int) -> bool:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self._key = secrets.token_hex(16)
        # live_api holds Tesseract to one processor core with OMP_THREAD_LIMIT. The model would inherit that and crawl.
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("LLAMA_ARG_", "OMP_", "KMP_"))}
        try:
            server = subprocess.Popen(
                [str(program), "-m", str(model), "--host", "127.0.0.1", "--port", str(port), "-c", str(CONTEXT), "-np", "1",
                 "-t", str(MATCH_THREADS if self._match else threads()), "-tb", str(MATCH_THREADS if self._match else threads()), "--cache-ram", str(KEEP_PROMPTS_MB),
                 # When he forgets the oldest lines, the rest moves up instead of being read again: 3 s and not 12 on a test PC.
                 "--cache-reuse", "32",
                 # Read into memory once. Mapped, the file stays there next to the rearranged copy the processor works with.
                 "--load-mode", "none",
                 "--no-webui", "--reasoning", "off", "--log-disable", *(("--device", "none") if no_card else ())],
                env={**env, "LLAMA_API_KEY": self._key}, cwd=str(program.parent),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                # Below normal: when both want the processor, the game goes first.
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0),
            )
        except OSError as e:
            print(f"[engine] The model server did not start: {e!r}", flush=True)
            return False
        self._job = _end_with_us(server)
        while time.monotonic() < ends and stops == self._stops and server.poll() is None:
            try:
                with _LOCAL.open(f"http://127.0.0.1:{port}/health", timeout=2) as reply:
                    if reply.status == 200:
                        self._port, self._server = port, server
                        if stops == self._stops:
                            return True
                        break
            except OSError:
                pass  # still loading
            time.sleep(0.1)
        if server.poll() is not None:
            print(f"[engine] The model server ended at once ({server.returncode}){'' if no_card else ', trying without the graphics card'}.", flush=True)
        self._server, self._port = None, 0
        self._kill(server)
        return False

    @staticmethod
    def _kill(server: subprocess.Popen):
        try:
            server.kill()
            server.wait(3)
        except (OSError, subprocess.TimeoutExpired):
            pass

    def chat(self, messages: list[dict], timeout: float, temperature: float = 0.8, max_tokens: int = 80, ahead: bool = False) -> str:
        """
        Blocks. Starts the server when it is not running. Raises when there is no answer in time.
        ahead: reading ahead, which drop() leaves alone, because the next question needs the same reading.
        """
        ends, drops = time.monotonic() + timeout, self._drops
        if not self.running() and not self.start(timeout):
            raise OSError("the model server is not running")
        with self._talking:
            if drops != self._drops and not ahead:
                raise OSError("not wanted any more")
            self._used = time.monotonic()
            line = http.client.HTTPConnection("127.0.0.1", self._port, timeout=max(1.0, ends - time.monotonic()))
            try:
                line.connect()
                self._line = None if ahead else line
                if drops != self._drops and not ahead:
                    raise OSError("not wanted any more")
                line.request(
                    "POST", "/v1/chat/completions",
                    json.dumps({"messages": messages, "temperature": temperature, "max_tokens": max_tokens}).encode("utf-8"),
                    {"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"},
                )
                reply = line.getresponse()
                if reply.status != 200:
                    raise OSError(f"the model server said {reply.status}")
                said = json.loads(reply.read().decode("utf-8"))["choices"][0]["message"]["content"]
            except http.client.HTTPException as e:
                raise OSError(f"the model server hung up: {e!r}") from e
            finally:
                self._line = None
                line.close()
            self._used = time.monotonic()
        return said if isinstance(said, str) else ""

    def drop(self):
        """You moved on: hangs up on the answer he is working on, and the server stops at once instead of finishing it."""
        self._drops += 1
        line = self._line
        try:
            if line is not None and line.sock is not None:
                line.sock.shutdown(socket.SHUT_RDWR)
        except (OSError, AttributeError):
            pass  # it was just done

    def stop(self):
        """Gives all its memory back. Safe from any thread and at any time."""
        self._stops += 1
        server, self._server, self._port = self._server, None, 0
        if server is not None:
            threading.Thread(target=self._kill, args=(server,), daemon=True).start()

    def close(self):
        """The overlay closes."""
        self._stops += 1
        server, self._server, self._port = self._server, None, 0
        if server is not None:
            self._kill(server)

    def _look_after(self):
        def _look():
            if not self.running():
                return
            if time.monotonic() - self._used > IDLE_S and not self._talking.locked():
                self.stop()
            else:
                self._look_after()

        self._watch = threading.Timer(min(30.0, IDLE_S), _look)
        self._watch.daemon = True
        self._watch.start()


ENGINE = Engine()  # one for the whole program
atexit.register(ENGINE.close)
