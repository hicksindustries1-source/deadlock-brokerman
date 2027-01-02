import ctypes
import http.client
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
import winreg
from ctypes import wintypes
from email.utils import formatdate
from pathlib import Path, PureWindowsPath
from typing import Optional

# One core for the picture work. By default these libraries wake every core for a moment, which
# takes no less time here and could make the game stutter. Has to be set before they load.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_THREAD_LIMIT", "1")  # for Tesseract, which inherits it

import cv2
import mss
import numpy as np
import pytesseract
from PIL import Image, ImageOps

cv2.setNumThreads(1)

# Point to Tesseract's default Windows install path
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

STEAM64_OFFSET = 76561197960265728
BASE_DIR = Path(__file__).resolve().parent
ASSETS_CACHE = BASE_DIR / "deadlock_heroes_cache.json"
ITEMS_CACHE_DIR = BASE_DIR / "assets" / "items"
ITEMS_INDEX_FILE = BASE_DIR / "deadlock_items_cache.json"
SHOP_FILE = BASE_DIR / "deadlock_shop_cache.json"  # what the shop sells and for how much, read by broker_live
ITEMS_KEPT_S = 2 * 86400  # a patch changes the shop, so the list is asked for again after this
PICTURES_KEPT_S = 7 * 86400  # and whether a picture on disk is still the newest one after this
DEMO_MATCH_FILE = BASE_DIR / "demo_match.json"
PORTRAITS_DIR = BASE_DIR / "assets" / "heroes"
PORTRAITS_INDEX_FILE = BASE_DIR / "deadlock_portraits_cache.json"

API_BASE = "https://api.deadlock-api.com/v1"
ASSETS_URL = f"{API_BASE}/assets/heroes"
ITEMS_URL = f"{API_BASE}/assets/items"

REF_W, REF_H = 1920, 1080

# 2x6 bottom-left HUD item grid reference coordinates (1920x1080)
ITEM_GRID_X = 26
ITEM_GRID_Y = 946
ITEM_GRID_DX = 61
ITEM_GRID_DY = 62
ITEM_ICON_BOX = 56
# A filled slot has a coloured corner: (kind, hue from, hue to, least saturation). Measured on real
# screenshots with 16 items. Empty and locked slots have none, and used to be read as Metal Skin or Headhunter.
ITEM_CORNERS = (("weapon", 10, 25, 150), ("vitality", 35, 50, 150), ("spirit", 130, 145, 70))
# The picture is a little smaller than its box and drifts by a pixel: (right, down, trim) tried per slot.
ITEM_LOOKS = tuple((dx, dy, trim) for trim in (1, 2) for dy in (-1, 0) for dx in (-1, 0, 1))
ITEM_SURE = 0.55  # right items score 0.65 and up this way
ITEM_LEAD = 0.05  # ahead of the next item of the same kind

ITEM_NAME_ALIASES: dict[str, str] = {
    "Bullet Armor": "Bullet Resilience",
    "Spirit Armor": "Spirit Resilience",
}

# Hero portraits across the top of the match HUD, reference coordinates (1920x1080).
# Six per team, mirrored around the centre of the screen.
TOPBAR_LEFT_X = 374.5
TOPBAR_DX = 87.7
TOPBAR_TEAM_SIZE = 6
PORTRAIT_W, PORTRAIT_H = 70, 95
# The part of a portrait clear of the health bar beside it and the circle's edge below it.
PORTRAIT_CROP = (12, 6, 46, 66)  # x, y, width, height
PORTRAIT_SEARCH = 3
# Real portraits score 0.93 or more, and the next best hero under 0.60.
PORTRAIT_MIN_SCORE = 0.90
PORTRAIT_MIN_LEAD = 0.15
# Seven's moving halo gave 0.89 in a real match, with nobody else above 0.25. So a slightly weaker
# match counts when it stands that far clear of the rest.
PORTRAIT_CLEAR_SCORE, PORTRAIT_CLEAR_LEAD = 0.80, 0.35
# A skin changes the portrait: Apollo in his festive one scored 0.51 in a real match, still ahead of
# everyone. Far too weak for an enemy, but enough to find yourself, because the log names your hero.
OWN_SKIN_SCORE, OWN_SKIN_LEAD = 0.40, 0.10
# Fewer readable portraits than this means the bar is not on screen, so nothing is trusted.
PORTRAIT_MIN_COUNT = 4

# Souls in the same bar: (x, y, width, height) of the text, reference coordinates.
TOPBAR_H = 150
TEAM_SOULS_BOXES = ((862, 48, 60, 28), (994, 48, 60, 28))  # left and right team
CLOCK_BOX = (-42, 10, 84, 26)  # the match clock, x counts from the middle of the screen
CLOCK_CELL, CLOCK_PLACES = (35, 38), (-79, -42.5, 9, 45.5)  # one digit, and its left edge from the dots, at SOULS_ZOOM
PLAYER_SOULS_BOX = (-19, 97, 38, 16)  # x counts from the middle of the portrait
RESPAWN_BOX = (-26, 38, 52, 40)  # the red countdown on a dead player's portrait
TEAM_DIGIT_H, PLAYER_DIGIT_H, RESPAWN_DIGIT_H = 14.2, 9.2, 22.0
# How far a colour may be off (BGR) for a plate to count as a living player's.
PLATE_COLORS = ((196, 119, 84), (14, 134, 210), (227, 255, 144))  # blue, amber, kill streak
PLATE_MAX_OFF = 22
# Right digits score 0.87 or more, and any wrong one 0.71 or less.
DIGIT_MIN_SCORE = 0.85
DIGIT_MIN_LEAD = 0.12
SOULS_ZOOM = 4  # small digits are read at four times reference size
DIGIT_W, DIGIT_H = 12, 18
# 0 to 9 as the game draws them in the bar, 12x18 brightness values from 0 to f.
DIGIT_SHAPES = (
    "0368aa98531037bdeeeec8526adddcdffda58cec979cffc89dea6349dfd89dd94126cec78cda4126cfc78cda5126cec79cd94126bdb68cda5226bdb78cda5226bec88ceb5226bec89dfb5115bec88dfd8558cfd87beecaabeec747bdeeeedb84136adeeda631002589974200",
    "001123579ba41247aceeeda57acdefffeeb5acdeeffeedb58bbbbdeeeda5343238cdeda5000126cddda5000117cdeda4000127ceeda4000127deeda5000127ceeda5000127cdeda4000127cdeda4100127cddda4210127deeda5310129deeeb531113adefec8210128abbba7",
    "6aba975432108deeedcb97418deefffeed927accddeeeea33455679dfea40111114cfea40000003bfea30000016ceea3000014aeed92000149eeeb5100139dfeb6200138deeb6200038ceeb5100027ceeb6211116beeec9888979deeeedeeeebbeffffffffecacddddddddc9",
    "139ba976432114bdeeedc96315bdeeffedb61479aacdeed801233358ded800000125cdc70001247adca400016adeec6200027ceffd84000148cdeec800001247ceeb132100139efc488410129efc8cca6324aefbaeeec978ced96adeeddddc94236bdefec731012579b96310",
    "000159aba74100038deeda520015aeffea520038cededa52015addccda52027cdb9bda6214adb88bda6237cc967bda6259cb646bda627bc9547bdb638cc9669cec959ddb9abdedb8aefeeeefffda9cddeeefffd957888aceeda6223335adec73011114aefc720000038bca62",
    "6abbbbbbbcb87deeddddeeda8eedcbbccdc98dec866678868dea421222328dea411111108dec988764319deeddeedb83aefeddeffeb79cca98bdffd956533359dfe933210015cfd857620015cfd98cb84227dfd8beecb88aefd88bdeeedeeda5248beffec84201368bba7310",
    "000012347b930017acdeefc3017dffffffc218effedcbb716dfea6433310bffc40000000cffc53530000cffebaba7410dffffffffda5dffecaadffeacffd6126dffcbffc3003bffb8efd3002bffa4dfe7003cffb19efd969eff905bfffeefeb5005befffc83000047aba6100",
    "6abbbbbbaa969ceeeeeeeed98aabbbbbcee9455555569dd8112111259cb600000027bb8300000149ca520000137cd931000026bed710000039dfb51000015bed930000138dec72000015addb51000027dfd831000039efd72000014bffd61000016cffd610000259bb951000",
    "1249bca6311026bdeeedb9526ceeccdefeb59eec647ceed79eeb4236ded87dfd8325ded64ceec869dc7338deeeddc631249efffed731149eeeeeec8349cc87ceeec8aed9335aeeebced72025ceebced93115ceeb9eed9669deea5beeedddeeb635aefffed9521258bcca7420",
    "0026acb9510003beffffe9103dfffefffe919ffec8beffd4cffc4128efe8dff92003bffbdff920018ffcbffc42129ffd9fffca9beffd4dffffeeeffd139ceec6bffb00123333bffa00000018dfe80122469defb618cddefffc633affffffc7304bfffeea631039cb95432100",
)

# The clock has its own shapes. Measured on 24 minutes of a recorded match.
CLOCK_SHAPES = (
    "003799974100027bdedb841017ceefeec8302aefdbcefd505cfea57dfe817dfc513aefa2aefa2028efb5bef91016dfc7cefa1005dfd8cefa1006dfd8befa1017dfd7befa2028efc68efc524aefb45dfda79cef912aeeecdeec5016cfffffe820027ccddca400002578753100",
    "00014786100000148bc92000026aceea200015beeffb200119efeeeb20012beeeeeb200119bcdeea20011568ceea20010114cefa20010003cefa20010003cefa20010003ceea20010114cefb31120579deec975419defffeed821bffffffff9119ccccbccc81034444444430",
    "001589996200025aceedb61016bdeffedc6029eecbceef912bfc858cefa33bc7315befb43972005befa32420027cef91010015beed7100026beed8300127ceec9300048beeb7300028ceed9411107cefeeb98863befeeeeeeeb5cfffffffffc5accccccccc94344444444431",
    "001479a962000149ceeda610039dfffeec5016dfcaceff8019ec637dff9118a7416def911333559dee8100028bceeb500003ceeee9200003befeeb5011138aceee925763336befb59db62149efc79eea768befc66dfedcdefea439effffffd72159cddddc940013579875310",
    "000014798520000038bdc94100016beeeb5000039efffc500016cffffc50004aedefec50017eeabfec5004bfb58fec5029ee927ffc505cfea69fed959efeccdeeedaafffefffeefc9deeddeffeeb578888cfedb71233339ffc730011018ffd610000006cca40000000244310",
    "15788888763028bcccccca502beeeeeeee702cfeddddde702cfdbaabaa503cfc999985204dfc99aa73006dfdcddca6106dfeeeeeeb505bdc98befe8149c9315cefa25ac7102aefb46cd71139efb44ceb769cef922bfedddefe7018effffffb40049cddddb610013578864200",
    "0014999972000249ddddc71016adeefeec6029efecbcefa24bffc868cec57dfe9657ab859dfc88899842befdabdcba62ceeeeeeeeea5ceeeda8adfd8befeb414befbaefd81018dfc9dfd72028dfc5cfea756aefb29efecbceec815cffeeefe93027cddddca51002467875410",
    "5788888886308bdcddcdcb60beeeeeeeee80befeeeffff809cccccdffe70566679cee930111127ced500023459dec50017abceffd72029dfffffea4029defffeda40158cefdca6200149efc85200003aefb52000015bffb40000016dffb30000016bdc820000002344210000",
    "003799986100137bdedcb41028ceffeeda404cfebaadee807dfc635aef928efc6349ef927dfda89cee715beeeccdec4029deeeeee9302aefffffeb615ceedddeeea49dea669cefc6cee8214aefd7deea646befc7beedbabdeea57cffeeeffd7229cdddddc930035789865310",
    "003899996100148ceeedb5103adeffffec507efda9bdff92befa324aefc7dfe80016efeadee81015dffbceea5459dffcaefdbbcdeefb5adfffeeeefb27ceddcceefb28ca6569dffa3bd82127dfe93ceb767befb52beeeddefe8317dffffffb51039cddddb720012578865210",
)

# Shop icons prepared for matching, built once per icon size and reused by every scan.
_ITEM_BANKS: dict[int, dict] = {}
_ITEM_BANKS_LOCK = threading.Lock()

FALLBACK_HERO_NAMES: dict[int, str] = {
    1: "Infernus",
    2: "Seven",
    3: "Vindicta",
    4: "Lady Geist",
    6: "Abrams",
    7: "Wraith",
    8: "McGinnis",
    10: "Paradox",
    11: "Dynamo",
    12: "Kelvin",
    13: "Haze",
    14: "Holliday",
    15: "Bebop",
    16: "Calico",
    17: "Grey Talon",
    18: "Mo & Krill",
    19: "Shiv",
    20: "Ivy",
    25: "Warden",
    27: "Yamato",
    31: "Lash",
    35: "Viscous",
    50: "Pocket",
    52: "Mirage",
    58: "Vyper",
    60: "Sinclair",
}


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


# Windows that may carry the same title: an Explorer window on the game's folder, a browser.
NOT_GAME_WINDOWS = ("CabinetWClass", "ExploreWClass", "Chrome_WidgetWin_1", "MozillaWindowClass")


def find_deadlock_window() -> int:
    """Handle of the game's window, 0 when there is none."""
    user32 = ctypes.windll.user32
    class_name = ctypes.create_unicode_buffer(128)
    hwnd = 0
    while True:
        hwnd = user32.FindWindowExW(None, hwnd or None, None, "Deadlock")
        if not hwnd:
            return 0
        user32.GetClassNameW(hwnd, class_name, len(class_name))
        if class_name.value not in NOT_GAME_WINDOWS:
            return hwnd


def write_json(path: Path, data):
    """Replaces the file in one step, so a crash or a full disk never leaves half a file."""
    text = json.dumps(data, indent=2)
    temp = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
    try:
        temp.write_text(text, encoding="utf-8")
        for attempt in range(5):
            try:
                os.replace(temp, path)
                return
            except PermissionError:  # an editor or virus scanner has it open for a moment
                time.sleep(0.05 * (attempt + 1))
        path.write_text(text, encoding="utf-8")
    finally:
        temp.unlink(missing_ok=True)


def grab_deadlock_frame() -> Optional[np.ndarray]:
    """
    Captures the Deadlock window directly via Win32 PrintWindow (ignores browser/taskbar overlap).
    Returns a contiguous BGR numpy array of the window client area, or None if not found/minimized.
    """
    PW_RENDERFULLCONTENT = 2
    SRCCOPY = 0x00CC0020
    BI_RGB = 0
    DIB_RGB_COLORS = 0

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32

    hwnd = find_deadlock_window()
    if not hwnd or user32.IsIconic(hwnd):
        return None

    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None

    w = rect.right - rect.left
    h = rect.bottom - rect.top
    if w <= 0 or h <= 0:
        return None

    hwnd_dc = user32.GetDC(hwnd)
    mem_dc = gdi32.CreateCompatibleDC(hwnd_dc)
    bmp = gdi32.CreateCompatibleBitmap(hwnd_dc, w, h)
    old_bmp = gdi32.SelectObject(mem_dc, bmp)

    ok = user32.PrintWindow(hwnd, mem_dc, PW_RENDERFULLCONTENT)
    if not ok:
        ok = gdi32.BitBlt(mem_dc, 0, 0, w, h, hwnd_dc, 0, 0, SRCCOPY)

    bmi = BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = w
    bmi.bmiHeader.biHeight = -h
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bmi.bmiHeader.biCompression = BI_RGB

    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mem_dc, bmp, 0, h, buf, ctypes.byref(bmi), DIB_RGB_COLORS)

    gdi32.SelectObject(mem_dc, old_bmp)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem_dc)
    user32.ReleaseDC(hwnd, hwnd_dc)

    if ok:
        img = np.frombuffer(buf, dtype=np.uint8).reshape((h, w, 4))
        if img[::40, ::40, :3].any():
            return np.ascontiguousarray(img[:, :, :3])

    # Some drivers and fullscreen modes hand back a black picture. Take it off the screen then,
    # but only while the game is in front, or another window would be read as the game.
    if user32.GetForegroundWindow() != hwnd:
        return None
    area = get_deadlock_window_rect()
    if not area:
        return None
    try:
        with _open_screen() as sct:
            return np.ascontiguousarray(np.asarray(sct.grab(area))[:, :, :3])
    except Exception as e:  # mss raises its own error type when the screen cannot be read
        print(f"[live_api] Screen capture failed: {e!r}", flush=True)
        return None


def get_deadlock_window_rect() -> Optional[dict]:
    user32 = ctypes.windll.user32
    hwnd = find_deadlock_window()
    if not hwnd or user32.IsIconic(hwnd):
        return None

    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None

    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))

    w = rect.right - rect.left
    h = rect.bottom - rect.top
    if w <= 0 or h <= 0:
        return None

    return {"left": pt.x, "top": pt.y, "width": w, "height": h}


def normalize_steam32_id(raw_id: str | int) -> str:
    digits = "".join(ch for ch in str(raw_id or "") if ch.isdigit())
    if not digits:
        return ""
    val = int(digits)
    if val > STEAM64_OFFSET:
        return str(val - STEAM64_OFFSET)
    return str(val)


def detect_logged_in_steam32_id() -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam\ActiveProcess") as key:
            active_user, _ = winreg.QueryValueEx(key, "ActiveUser")
            if active_user and int(active_user) > 0:
                return str(int(active_user))
    except OSError:
        pass

    vdf_candidates = [
        Path(r"C:\Program Files (x86)\Steam\config\loginusers.vdf"),
        Path(r"D:\Steam\config\loginusers.vdf"),
    ]
    for vdf_path in vdf_candidates:
        if vdf_path.exists():
            try:
                text = vdf_path.read_text(encoding="utf-8", errors="ignore")
                blocks = re.findall(r'"(7656119\d{10})"\s*\{([^}]*)\}', text)
                for steam64, body in blocks:
                    if re.search(r'"[Mm]ost[Rr]ecent"\s+"1"', body):
                        return normalize_steam32_id(steam64)
                if blocks:
                    return normalize_steam32_id(blocks[0][0])
            except Exception:
                pass

    return ""


# Result of the most recent API request: "ok", "limited" (HTTP 429) or "down".
_api_state = "ok"


def get_api_status() -> str:
    return _api_state


def _get_json(url: str, timeout: int = 10) -> Optional[dict | list]:
    global _api_state
    req = urllib.request.Request(url, headers={"User-Agent": "DeadlockBrokerman/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        _api_state = "ok"
        return data
    except urllib.error.HTTPError as e:
        # A 404 is normal (a live match has no metadata yet): the API itself is up.
        _api_state = "limited" if e.code == 429 else "down" if e.code >= 500 else "ok"
        print(f"[live_api] Request failed for {url}: {e}", flush=True)
        return None
    except (OSError, http.client.HTTPException, ValueError) as e:
        # Includes connections dropped mid-response, which urllib does not wrap in URLError.
        _api_state = "down"
        print(f"[live_api] Request failed for {url}: {e}", flush=True)
        return None


PICTURES_AT_ONCE = 6
GIVE_UP_AFTER = 24  # pictures failing in a row: the server is down, so do not wait for 200 more
LIST_RETRY_S = 20  # the hero and item lists are not asked for again sooner than this after a failure
_list_failed_at: dict[str, float] = {}


def _get_list(url: str, timeout: int = 15) -> list:
    """One of the public lists, or [] while it cannot be had."""
    if time.monotonic() - _list_failed_at.get(url, -LIST_RETRY_S) < LIST_RETRY_S:
        return []
    data = _get_json(url, timeout=timeout)
    data = [entry for entry in data if isinstance(entry, dict)] if isinstance(data, list) else []
    if data:
        _list_failed_at.pop(url, None)
        return data
    _list_failed_at[url] = time.monotonic()
    return []


def _save_picture(url: str, path: Path) -> bool:
    """Downloads one picture, when there is none yet or a newer one. Anything that is no picture, or only half of one, is not kept."""
    temp = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "DeadlockBrokerman/1.0"})
        if path.exists():
            req.add_header("If-Modified-Since", formatdate(path.stat().st_mtime, usegmt=True))
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read()
        if cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_UNCHANGED) is None:
            return False
        temp.write_bytes(raw)
        os.replace(temp, path)
        return True
    except urllib.error.HTTPError as e:
        if e.code == 304:  # still the newest
            os.utime(path)
        return e.code == 304
    except (OSError, http.client.HTTPException, ValueError, cv2.error):
        return False
    finally:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass


def _save_pictures(wanted: list[tuple[str, Path]]) -> set[Path]:
    """Downloads what is not on disk yet or has not been looked at for a week, a few at a time. Returns the ones that are there afterwards."""
    def _is_old(path: Path) -> bool:
        return not path.exists() or abs(time.time() - path.stat().st_mtime) > PICTURES_KEPT_S

    todo = iter([(url, path) for url, path in wanted if _is_old(path)])
    turn, failed = threading.Lock(), [0]

    def _work():
        while True:
            with turn:
                url, path = next(todo, ("", None))
            if path is None or failed[0] >= GIVE_UP_AFTER:
                return
            failed[0] = 0 if _save_picture(url, path) else failed[0] + 1

    # Daemons: closing the setup window half way does not wait for the rest.
    workers = [threading.Thread(target=_work, daemon=True) for _ in range(PICTURES_AT_ONCE)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    return {path for _, path in wanted if path.exists()}


def _read_picture(path: Path) -> Optional[np.ndarray]:
    """cv2.imread cannot open a file on Windows when its folder has letters such as \u0142 or \u00e9 in it. This can."""
    try:
        return cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    except (OSError, cv2.error):
        return None


def plain_path(path: Path) -> str:
    """
    For Tesseract and the speech part, which cannot open a path with letters such as \u0142 or \u00e9 on Windows, and the
    second one even ends the whole program over it. From inside his own folder the rest of the path is plain.
    """
    if str(path).isascii():
        return str(path)
    os.chdir(BASE_DIR)
    return os.path.relpath(path, BASE_DIR)


def write_picture(path: Path, picture: np.ndarray):
    """The same for writing."""
    done, raw = cv2.imencode(Path(path).suffix, picture)
    if done:
        raw.tofile(path)


def get_anchored_box(
    mon: dict,
    ref_x: int,
    ref_y: int,
    ref_w: int,
    ref_h: int,
    anchor: str = "center",
) -> dict:
    scale = mon["height"] / REF_H
    w = int(ref_w * scale)
    h = int(ref_h * scale)
    y = mon["top"] + int(ref_y * scale)

    if anchor == "left":
        x = mon["left"] + int(ref_x * scale)
    elif anchor == "right":
        offset_from_right = REF_W - ref_x
        x = mon["left"] + mon["width"] - int(offset_from_right * scale)
    else:
        offset_from_center = ref_x - (REF_W / 2)
        x = mon["left"] + (mon["width"] // 2) + int(offset_from_center * scale)

    return {"left": x, "top": y, "width": max(1, w), "height": max(1, h)}


def load_hero_id_map() -> dict[int, str]:
    if ASSETS_CACHE.exists():
        age = time.time() - ASSETS_CACHE.stat().st_mtime
        if age < 86400:
            try:
                raw = json.loads(ASSETS_CACHE.read_text(encoding="utf-8"))
                return {int(k): v for k, v in raw.items()}
            except Exception:
                pass

    data = _get_list(ASSETS_URL)
    if data:
        mapping = {}
        for h in data:
            hid = h.get("id")
            name = h.get("name")
            if isinstance(hid, int) and name:
                mapping[hid] = str(name)
        if mapping:
            write_json(ASSETS_CACHE, mapping)
            return mapping

    if ASSETS_CACHE.exists():
        try:
            raw = json.loads(ASSETS_CACHE.read_text(encoding="utf-8"))
            return {int(k): v for k, v in raw.items()}
        except Exception:
            pass

    return dict(FALLBACK_HERO_NAMES)


def _read_saved_item_index() -> dict[str, dict]:
    try:
        saved = json.loads(ITEMS_INDEX_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {name: meta for name, meta in saved.items() if isinstance(meta, dict)} if isinstance(saved, dict) else {}


def _icon_file(meta: dict) -> Path:
    """The icon in this copy's own folder, also when the list was saved in another folder or PC."""
    return ITEMS_CACHE_DIR / PureWindowsPath(str(meta.get("icon_path", ""))).name


def _icons_on_disk(index: dict) -> bool:
    return all(_icon_file(m).is_file() for m in index.values() if isinstance(m, dict) and m.get("slot_type"))


def _save_shop(data: list[dict]):
    """Name and price of everything the shop sells now, for broker_live at the next start."""
    shop = {
        item["name"]: item["cost"] for item in data
        if item.get("type") == "upgrade" and item.get("shopable") and not item.get("disabled")
        and isinstance(item.get("name"), str) and type(item.get("cost")) is int
    }
    if len(shop) < 100:
        return  # the list looks different than expected
    try:
        write_json(SHOP_FILE, shop)
    except OSError as e:
        print(f"[live_api] Could not save the shop's prices: {e}", flush=True)


def sync_item_icons(force: bool = False, verbose: bool = True) -> dict[str, dict]:
    ITEMS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if not force and ITEMS_INDEX_FILE.exists():
        age = time.time() - ITEMS_INDEX_FILE.stat().st_mtime
        saved = _read_saved_item_index() if age < ITEMS_KEPT_S else {}
        if saved and _icons_on_disk(saved):
            return saved

    if verbose:
        print("[live_api] Fetching item list from API...", flush=True)

    data = _get_list(ITEMS_URL)
    if not data:
        # API down or limited: an expired item list still beats detecting nothing.
        return _read_saved_item_index()

    _save_shop(data)
    wanted: dict[str, tuple[str, Path, dict]] = {}
    for item in data:
        if item.get("type") != "upgrade":
            continue
        if not item.get("item_slot_type"):
            continue

        name = item.get("name")
        if not isinstance(name, str) or not name or name.startswith("upgrade_") or ("_" in name and name.islower()):
            continue

        img_url = item.get("shop_image_small") or item.get("shop_image") or item.get("image")
        if not isinstance(img_url, str) or not img_url or "panorama:" in img_url:  # two retired items point at no picture
            continue

        safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", name).lower()
        icon_path = ITEMS_CACHE_DIR / f"{safe_name}.png"
        wanted[name] = (img_url, icon_path, {
            "id": item.get("id"),
            "tier": item.get("item_tier", 0),
            "slot_type": str(item.get("item_slot_type", "")),
            "icon_path": str(icon_path),
        })

    there = _save_pictures([(url, path) for url, path, _ in wanted.values()])
    index = {name: meta for name, (_, path, meta) in wanted.items() if path in there}
    complete = len(index) == len(wanted)

    if not index:
        # Nothing usable came back, so keep the saved list instead of overwriting it.
        return _read_saved_item_index()

    write_json(ITEMS_INDEX_FILE, index)
    if not complete:
        soon = time.time() - ITEMS_KEPT_S + 3600  # expires in an hour, so the missing pictures are tried again
        os.utime(ITEMS_INDEX_FILE, (soon, soon))
    if verbose:
        print(f"[live_api] Done! Cached {len(index)} shop items.", flush=True)
    return index


def _load_item_templates(icon_size: int = 56) -> list[tuple[str, np.ndarray, np.ndarray]]:
    index = sync_item_icons(verbose=False)
    templates: list[tuple[str, np.ndarray, np.ndarray]] = []

    badge_mask = np.full((icon_size, icon_size), 255, dtype=np.uint8)
    tri = np.array(
        [[int(icon_size * 0.50), 0], [icon_size, 0], [icon_size, int(icon_size * 0.50)]],
        dtype=np.int32,
    )
    cv2.fillConvexPoly(badge_mask, tri, 0)

    for name, meta in index.items():
        if name.startswith("upgrade_") or ("_" in name and name.islower()):
            continue
        # Older caches also list hero abilities and guns, which can never sit in an item slot.
        if not meta.get("slot_type"):
            continue
        path = _icon_file(meta)
        if not path.is_file():
            continue
        raw = _read_picture(path)
        if raw is None:
            continue

        resized = cv2.resize(raw, (icon_size, icon_size))
        if resized.ndim == 3 and resized.shape[2] == 4:
            bgr = resized[:, :, :3]
            alpha = (resized[:, :, 3] > 128).astype(np.uint8) * 255
            mask = cv2.bitwise_and(alpha, badge_mask)
        elif resized.ndim == 2:
            bgr = cv2.cvtColor(resized, cv2.COLOR_GRAY2BGR)
            mask = badge_mask.copy()
        else:
            bgr = resized
            mask = badge_mask.copy()

        templates.append((name, bgr, mask))
    return templates


def _get_item_bank(icon_size: int = 56) -> Optional[dict]:
    """
    Loads the shop icons once and keeps them ready for matching. Restart the overlay to
    pick up new icons. An empty load is not kept, so the next scan tries again.
    """
    with _ITEM_BANKS_LOCK:
        bank = _ITEM_BANKS.get(icon_size)
        if bank is not None:
            return bank

        names: list[str] = []
        vectors: list[np.ndarray] = []
        masks: list[np.ndarray] = []
        mask_ids: list[int] = []
        kinds: list[str] = []
        kind_of = {name: meta.get("slot_type", "") for name, meta in sync_item_icons(verbose=False).items()}
        seen_masks: dict[bytes, int] = {}
        seen_icons: set[bytes] = set()

        for name, bgr, mask in _load_item_templates(icon_size):
            weight = (mask.reshape(-1, 1) > 0).astype(np.float32)
            area = float(weight.sum())
            if area == 0:
                continue
            pixels = bgr.reshape(-1, 3).astype(np.float32)
            centered = (pixels - (pixels * weight).sum(axis=0) / area) * weight
            norm = float(np.linalg.norm(centered))
            if norm == 0:
                continue

            # Some items share one picture. Keep the first so the label never flips between them.
            icon_key = bgr.tobytes() + mask.tobytes() + str(kind_of.get(name)).encode()
            if icon_key in seen_icons:
                continue
            seen_icons.add(icon_key)

            key = mask.tobytes()
            if key not in seen_masks:
                seen_masks[key] = len(masks)
                masks.append(weight.ravel())
            names.append(name)
            kinds.append(kind_of.get(name, ""))
            vectors.append((centered / norm).ravel())
            mask_ids.append(seen_masks[key])

        if not names:
            return None

        mask_rows = np.stack(masks)
        bank = {
            "names": names,
            "kinds": np.array(kinds),
            "vectors": np.stack(vectors),
            "masks": mask_rows,
            "areas": mask_rows.sum(axis=1),
            "mask_ids": np.array(mask_ids),
        }
        _ITEM_BANKS[icon_size] = bank
        return bank


def _score_item_slots(rois: list[np.ndarray], bank: dict) -> np.ndarray:
    """
    Scores every slot against every icon in one step (rows are slots, columns are icons).
    Same formula as cv2.matchTemplate with TM_CCOEFF_NORMED and a mask.
    """
    # Shifting by 128 leaves the score unchanged and keeps float32 sums accurate.
    slots = np.stack(rois).reshape(len(rois), -1, 3).astype(np.float32) - 128.0
    masks, areas = bank["masks"], bank["areas"]

    energy = np.zeros((len(rois), len(masks)), dtype=np.float32)
    for channel in range(3):
        values = slots[:, :, channel]
        energy += (values * values) @ masks.T - (values @ masks.T) ** 2 / areas

    # A flat, empty slot has no pattern to match, so it scores 0 instead of dividing by zero.
    has_pattern = energy > areas * 0.01
    slot_norms = np.sqrt(np.where(has_pattern, energy, 1.0))
    ids = bank["mask_ids"]
    scores = (slots.reshape(len(rois), -1) @ bank["vectors"].T) / slot_norms[:, ids]
    return np.where(has_pattern[:, ids], scores, 0.0)


def _slot_kind(roi: np.ndarray) -> str:
    """The colour of the corner with the tier mark: which kind of item sits here, "" for an empty or locked slot."""
    size = roi.shape[0]
    corner = roi[size * 4 // 56:size * 12 // 56, size * 46 // 56:size * 53 // 56].reshape(-1, 3)
    colour = np.median(corner, axis=0).astype(np.uint8).reshape(1, 1, 3)
    hue, strength, light = (int(v) for v in cv2.cvtColor(colour, cv2.COLOR_BGR2HSV)[0, 0])
    for kind, low, high, least in ITEM_CORNERS:
        if low <= hue <= high and strength >= least and light >= 110:
            return kind
    return ""


def get_default_slot_boxes() -> list[tuple[int, int, int, int]]:
    return [
        (ITEM_GRID_X + col * ITEM_GRID_DX, ITEM_GRID_Y + row * ITEM_GRID_DY, ITEM_ICON_BOX, ITEM_ICON_BOX)
        for row in range(2)
        for col in range(6)
    ]


def save_grid_check(out_path: str = "grid_check.png") -> str:
    target = BASE_DIR / out_path
    frame = grab_deadlock_frame()
    if frame is None:
        print("[live_api] Deadlock window not found or minimized.", flush=True)
        return ""

    h, w = frame.shape[:2]
    scale = h / REF_H
    base_x, base_y, base_w, base_h = 0, 920, 480, 160
    crop = frame[
        int(base_y * scale):int((base_y + base_h) * scale),
        int(base_x * scale):int((base_x + base_w) * scale),
    ].copy()

    for ref_x, ref_y, ref_w, ref_h in get_default_slot_boxes():
        dx = int((ref_x - base_x) * scale)
        dy = int((ref_y - base_y) * scale)
        dw = int(ref_w * scale)
        dh = int(ref_h * scale)
        cv2.rectangle(crop, (dx, dy), (dx + dw, dy + dh), (0, 0, 255), 2)

    write_picture(target, crop)
    print(f"[live_api] Saved {target}", flush=True)
    return str(target)


DEAD_PLATE_BOX = (820, 802, 180, 38)  # the red plate "Respawn in:", on a 1920x1080 screen. It is there only while you are dead


def is_dead_now(frame: Optional[np.ndarray]) -> bool:
    """Dead: the row of items may be that of the teammate you watch. False when a menu covers the plate."""
    if frame is None:
        return False
    h, w = frame.shape[:2]
    scale = h / REF_H
    x, y, bw, bh = DEAD_PLATE_BOX
    left, top = round(w / 2 + (x - 960) * scale), round(y * scale)
    plate = frame[top:top + round(bh * scale), max(0, left):left + round(bw * scale), :3].astype(np.int16)
    if not plate.size:
        return False
    blue, green, red = plate[..., 0], plate[..., 1], plate[..., 2]
    is_red = (red > 150) & (red - green > 75) & (red - blue > 75) & (abs(green - blue) < 45)
    return float(is_red.mean()) >= 0.5


def detect_items_in_slots(
    slot_boxes: list[tuple[int, int, int, int]] | None = None,
    threshold: float = 0.40,  # catches Transcendent Cooldown (0.42)
    icon_size: int = 56,
    debug: bool = False,
    frame: Optional[np.ndarray] = None,
) -> list[str]:
    if frame is None:
        frame = grab_deadlock_frame()
    if frame is None:
        return []

    h, w = frame.shape[:2]
    scale = h / REF_H
    boxes = slot_boxes or get_default_slot_boxes()
    bank = _get_item_bank(icon_size)
    if bank is None:
        return []

    rois: list[np.ndarray] = []
    kinds: list[str] = []
    for box_x, box_y, box_w, box_h in boxes:
        x = int(box_x * scale)
        y = int(box_y * scale)
        bw = max(1, int(box_w * scale))
        bh = max(1, int(box_h * scale))
        if x >= w or y >= h:
            continue

        roi = frame[y:min(h, y + bh), x:min(w, x + bw)]
        if roi.size == 0:
            continue
        kind = _slot_kind(cv2.resize(roi, (icon_size, icon_size)))
        if not kind:
            continue  # empty or locked
        kinds.append(kind)
        for dx, dy, trim in ITEM_LOOKS:
            left, top = x + round((dx + trim) * scale), y + round((dy + trim) * scale)
            right, bottom = x + bw + round((dx - trim) * scale), y + bh + round((dy - trim) * scale)
            look = frame[max(0, top):min(h, bottom), max(0, left):min(w, right)]
            rois.append(cv2.resize(look if look.size else roi, (icon_size, icon_size)))

    if not rois:
        return []

    detected: list[str] = []
    scores = _score_item_slots(rois, bank)
    for i, kind in enumerate(kinds):
        slot_scores = scores[i * len(ITEM_LOOKS):(i + 1) * len(ITEM_LOOKS)].max(axis=0)
        slot_scores = np.where(bank["kinds"] == kind, slot_scores, 0.0)
        best = int(np.argmax(slot_scores))
        best_name = bank["names"][best]
        best_score = float(slot_scores[best])
        lead = best_score - float(np.max(np.delete(slot_scores, best), initial=0.0))

        if best_score >= max(threshold, ITEM_SURE) and lead >= ITEM_LEAD:
            canonical_name = ITEM_NAME_ALIASES.get(best_name, best_name)
            if canonical_name not in detected:
                detected.append(canonical_name)

    if debug:
        print(f"[live_api] Detected items: {detected}", flush=True)
    return detected


def _hero_name(hero_id, hero_map: dict[int, str]) -> str:
    """"" when no hero is assigned yet; the list then sends 0 or null."""
    if not isinstance(hero_id, int) or hero_id <= 0:
        return ""
    return hero_map.get(hero_id, f"Hero {hero_id}")


def _group_lanes(players: list[dict], user_team, user_lane, hero_map: dict[int, str]) -> list[dict]:
    """
    Groups players by the API's assigned_lane, the user's lane first.
    Returns [] unless every player has a lane and every lane is at most 2v2 with both teams in it.
    Player list order is never used to guess a lane.
    """
    grouped: dict[int, dict] = {}
    for p in players:
        lane = p.get("assigned_lane")
        hid = p.get("hero_id")
        if not isinstance(lane, int) or lane <= 0 or not _hero_name(hid, hero_map):
            return []
        entry = grouped.setdefault(lane, {"lane": lane, "allies": [], "enemies": []})
        side = "allies" if p.get("team") == user_team else "enemies"
        entry[side].append(_hero_name(hid, hero_map))

    for entry in grouped.values():
        if not (1 <= len(entry["allies"]) <= 2 and 1 <= len(entry["enemies"]) <= 2):
            return []
    return sorted(grouped.values(), key=lambda e: (e["lane"] != user_lane, e["lane"]))


def _parse_players(
    match_id: str | int,
    players: list[dict],
    steam32_id: str,
    start_time: int | float = 0,
    is_live: bool = False,
    duration_s: int | float = 0,
    hero_map: Optional[dict[int, str]] = None,
) -> Optional[dict]:
    players = [p for p in players if isinstance(p, dict)] if isinstance(players, list) else []
    if not players:
        return None
    players = [p if isinstance(p.get("assigned_lane"), (int, type(None))) else {**p, "assigned_lane": None} for p in players]
    if not (isinstance(start_time, (int, float)) and 0 <= start_time < 1e11):
        start_time = 0
    if not (isinstance(duration_s, (int, float)) and 0 <= duration_s < 1e7):
        duration_s = 0

    if hero_map is None:
        hero_map = load_hero_id_map()
    target_id = normalize_steam32_id(steam32_id)

    user_team = None
    user_hero = ""
    user_lane = None
    for p in players:
        pid = normalize_steam32_id(p.get("account_id", ""))
        if pid == target_id:
            user_team = p.get("team")
            user_lane = p.get("assigned_lane")
            user_hero = _hero_name(p.get("hero_id"), hero_map)
            break

    if user_team is None:
        # Not this user's match (misread match ID, for example), so there is no "your side".
        return None

    allies: list[tuple[int, str]] = []
    enemies: list[tuple[int, str]] = []
    for p in players:
        name = _hero_name(p.get("hero_id"), hero_map)
        if not name:
            continue
        lane = p.get("assigned_lane") or 99
        if p.get("team") == user_team:
            allies.append((lane, name))
        else:
            enemies.append((lane, name))

    def _sort_key(item: tuple[int, str]):
        lane, _ = item
        return (0 if lane == user_lane else 1, lane)

    elapsed = 0
    if is_live and start_time:
        elapsed = max(0, int(time.time() - float(start_time)))

    if not is_live:
        match_state = "POST_MATCH"
    elif start_time and elapsed > 0:
        match_state = "IN_PROGRESS"
    else:
        match_state = "LOBBY"

    lanes = _group_lanes(players, user_team, user_lane, hero_map)
    ended_at = 0
    if not is_live and start_time:
        ended_at = int(float(start_time) + float(duration_s or 0))

    return {
        "match_id": str(match_id),
        "match_state": match_state,
        "is_live": is_live,
        "is_demo": False,
        "ended_at": ended_at,
        "lanes_known": bool(lanes),
        "lanes": lanes,
        "start_time": int(start_time) if start_time else 0,
        "elapsed_seconds": elapsed,
        "user_hero": user_hero,
        "allies": [name for _, name in sorted(allies, key=_sort_key)],
        "enemies": [name for _, name in sorted(enemies, key=_sort_key)],
    }


def fetch_match_metadata(match_id: str | int, steam32_id: str, finished: bool = False) -> Optional[dict]:
    data = _get_json(f"{API_BASE}/matches/{match_id}/metadata")
    if not isinstance(data, dict):
        return None

    info = data.get("match_info", data)
    if not isinstance(info, dict):
        return None
    return _parse_players(
        match_id,
        info.get("players", []),
        steam32_id,
        start_time=info.get("start_time") or 0,
        is_live=not (finished or info.get("duration_s")),
        duration_s=info.get("duration_s") or 0,
    )


def load_demo_match() -> Optional[dict]:
    """
    Loads the saved demo match. Uses no network, Steam account, OCR or hero cache.
    Same dict as fetch_active_match, plus is_demo=True and the demo item list under "items".
    """
    try:
        raw = json.loads(DEMO_MATCH_FILE.read_text(encoding="utf-8"))
        hero_map = {int(k): str(v) for k, v in raw["heroes"].items()}
        parsed = _parse_players(
            raw["match_id"],
            raw["players"],
            raw["account_id"],
            start_time=time.time() - int(raw["elapsed_seconds"]),
            is_live=True,
            hero_map=hero_map,
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"[live_api] Demo match could not be loaded: {e}", flush=True)
        return None

    if parsed:
        parsed["is_live"] = False
        parsed["is_demo"] = True
        parsed["items"] = [str(name) for name in raw.get("items", [])]
    return parsed


def _open_screen():
    # mss.MSS is the new name; versions before 10.2 only have mss.mss.
    return (getattr(mss, "MSS", None) or mss.mss)()


def read_text(picture) -> str:
    """The words in a picture. The download brings its own reader, anyone else needs Tesseract installed."""
    try:
        import tesserocr
    except ImportError:
        return pytesseract.image_to_string(picture, config="--psm 6")
    with tesserocr.PyTessBaseAPI(path=plain_path(BASE_DIR / "tessdata"), lang="eng", psm=6) as reader:
        reader.SetImage(picture)
        return reader.GetUTF8Text()


SAME_MATCH_WITHIN = 1000  # numbers this close are one match: about 4 new ones start every second
MATCH_ID_MISSES = 12  # looks without a number, one every 5 seconds, before the match counts as over


def ocr_match_id_from_screen() -> str:
    try:
        with _open_screen() as sct:
            mon = get_deadlock_window_rect() or sct.monitors[1]
            regions = [
                get_anchored_box(mon, 1575, 972, 345, 108, anchor="right"),
                get_anchored_box(mon, 1536, 0, 384, 130, anchor="right"),
            ]

            for region in regions:
                shot = sct.grab(region)
                img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
                gray = img.convert("L").resize((img.width * 3, img.height * 3))
                inverted = ImageOps.invert(gray)

                text = read_text(inverted)
                m = re.search(r"MATCH\s*[:#]?\s*(\d{7,12})", text, re.IGNORECASE)
                if m:
                    return m.group(1)
    except Exception:
        pass
    return ""


def is_same_match_id(a: str, b: str) -> bool:
    """Two readings of one number: a digit or two lost, added or misread, or a few last digits."""
    if a == b or len(a) == len(b) and abs(int(a) - int(b)) < SAME_MATCH_WITHIN:
        return True
    row = list(range(len(b) + 1))  # how many digits apart they are
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[-1] <= 2


class MatchIdWatch:
    """
    Without the game's log the match number comes off the screen, over a moving picture. One wrong digit must
    not start a new match, and a moment without a number must not end one.
    """

    def __init__(self):
        self.match_id, self._reads, self._new, self._missed = "", {}, "", 0

    def feed(self, read: str) -> str:
        """Takes one reading ("" when there was none) and returns the match he is in, "" when there is none."""
        if not read:
            self._missed += 1
            self._new = ""
            if self._missed >= MATCH_ID_MISSES:
                self.forget()
            return self.match_id
        if self.match_id and any(is_same_match_id(read, known) for known in self._reads):
            self._missed, self._new = 0, ""
            self._reads[read] = self._reads.get(read, 0) + 1
            best = max(self._reads, key=self._reads.get)
            if self._reads[best] >= self._reads[self.match_id] + 2:  # the first reading was the wrong one
                self.match_id = best
            return self.match_id
        if read == self._new:  # the same number twice in a row
            self.match_id, self._reads, self._new, self._missed = read, {read: 2}, "", 0
        else:
            self._new = read
        return self.match_id

    def forget(self):
        self.__init__()


_match_id_watch = MatchIdWatch()  # used by the match poller only


def ocr_loading_hero_from_screen() -> str:
    try:
        hero_names = sorted(load_hero_id_map().values(), key=len, reverse=True)
        with _open_screen() as sct:
            mon = get_deadlock_window_rect() or sct.monitors[1]
            region = get_anchored_box(mon, 0, 270, 864, 378, anchor="left")
            shot = sct.grab(region)
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
            gray = img.convert("L").resize((img.width * 2, img.height * 2))
            inverted = ImageOps.invert(gray)
            text = read_text(inverted)

            if "JOINING" in text.upper() or "FIGHT AS" in text.upper():
                upper_text = text.upper()
                for name in hero_names:
                    if re.search(rf"\b{re.escape(name.upper())}\b", upper_text):
                        return name
    except Exception:
        pass
    return ""


# --- Current game state, read from Deadlock's own console.log ---------------------------
# Deadlock writes this file when "-condebug" is in its Steam launch options. Reading it is
# plain file access: nothing touches the game's memory, files or network traffic.

DEADLOCK_APP_ID = "1422450"
CONSOLE_LOG_PATH = Path("game") / "citadel" / "console.log"
GAME_LOG_TAIL_BYTES = 10 * 1024 * 1024
# The game logs several lines a minute even while idle, so a longer silence with the game
# open means the log is not being written.
GAME_LOG_SILENT_S = 180
# The window is gone for a moment when the video mode changes, and a read can fail while the
# game writes. A shorter gap than this is not the end of the match.
GAME_GAP_S = 5

MATCH_PHASES = ("LOADING", "IN_MATCH")

# The log names heroes by class name (hero_fencer) or model folder (fencer, abrams, archer).
HERO_LOG_NAMES: dict[str, str] = {
    "abrams": "Abrams", "archer": "Grey Talon", "artist": "Violet", "astro": "Holliday",
    "atlas": "Abrams", "baba": "Baba", "bebop": "Bebop", "bookworm": "Paige",
    "chessmaster": "Solomon", "chrono": "Paradox", "deadpack": "Deadman Danny",
    "digger": "Mo & Krill", "doorman": "The Doorman", "drifter": "Drifter",
    "dynamo": "Dynamo", "familiar": "Rem", "fencer": "Apollo", "forge": "McGinnis",
    "frank": "Victor", "geist": "Lady Geist", "ghost": "Lady Geist", "gigawatt": "Seven",
    "gigawatt_prisoner": "Seven", "haze": "Haze", "hornet": "Vindicta",
    "inferno": "Infernus", "ivy": "Ivy", "kelvin": "Kelvin", "krill": "Mo & Krill",
    "lash": "Lash", "magician": "Sinclair", "mcginnis": "McGinnis", "mirage": "Mirage",
    "nano": "Calico", "necro": "Graves", "nurse": "Nurse Harrow", "orion": "Grey Talon",
    "pocket": "Pocket", "priest": "Venator", "punkgoat": "Billy", "ratking": "Rat King",
    "shiv": "Shiv", "synth": "Pocket", "tengu": "Ivy", "unicorn": "Celeste",
    "vampirebat": "Mina", "viper": "Vyper", "viscous": "Viscous", "warden": "Warden",
    "werewolf": "Silver", "wraith": "Wraith", "yamato": "Yamato",
}

_LOG_TIME = re.compile(r"^(\d\d)/(\d\d) (\d\d):(\d\d):(\d\d) ")

# One pattern for every log line that matters. Exactly one named group matches per line.
_LOG_EVENT = re.compile(
    r"(?P<session>\[CommandLine\] command line arguments)"
    r"|Created physics for (?P<map>\S+)"
    r"|\[Client\] Map:\s+\"(?P<empty_map><empty>)\""
    r"|\[Client\] CL:\s+Connected to '(?P<server>[^']+)'"
    r"|\[Client\] Disconnecting from server:\s+(?P<disconnect>\S+)"
    r"|\[Client\] Players:\s+(?P<players>\d+) \("
    r"|(?:ChangeGameState|OnGameStateChanged):\s+(?P<state>\w+)"
    r"|\((?P<queue_start>k_EMsgClientToGCStartMatchmaking)\)"
    r"|\((?P<queue_stop>k_EMsgClientToGCStopMatchmaking|k_EMsgGCToClientMatchmakingStopped)\)"
    r"|\((?P<custom_start>k_EMsgClientToGCPartyStartMatch)\)"
    r"|(?P<bot_start>CCitadel_PlayController::StartBotMatch)"
    r"|(?P<bot_added>Initializing bot for player slot)"
    r"|Lobby\s+\d+\s+for\s+Match\s+(?P<match_made>\d+)\s+created"
    r"|Lobby\s+\d+\s+for\s+Match\s+(?P<match_gone>\d+)\s+destroyed"
    r"|(?P<spectate>Playing Broadcast)"
    r"|Attempting to spawn hero hero_(?P<spawn>\w+)"
    r"|VMDL Camera Pose Success!.*?models/heroes\w*/(?P<model>\w+)/"
    r"|(?P<shutdown>EventAppShutdown_t|Source2Shutdown)"
)


def find_console_log() -> Optional[Path]:
    """Path where Deadlock writes console.log (it may not exist yet), or None if no install is found."""
    steam_roots: list[Path] = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            steam_roots.append(Path(str(winreg.QueryValueEx(key, "SteamPath")[0])))
    except OSError:
        pass
    steam_roots += [Path(r"C:\Program Files (x86)\Steam"), Path(r"D:\Steam")]

    libraries: list[Path] = []
    for root in steam_roots:
        try:
            text = (root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="ignore")
            libraries += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
        except OSError:
            pass
        libraries.append(root)
    libraries.append(Path(r"D:\SteamLibrary"))

    for library in libraries:
        folder = "Deadlock"
        try:
            manifest = library / "steamapps" / f"appmanifest_{DEADLOCK_APP_ID}.acf"
            m = re.search(r'"installdir"\s+"([^"]+)"', manifest.read_text(encoding="utf-8", errors="ignore"))
            folder = m.group(1) if m else folder
        except OSError:
            pass
        log_path = library / "steamapps" / "common" / folder / CONSOLE_LOG_PATH
        if log_path.parent.is_dir():
            return log_path
    return None


def is_deadlock_running() -> bool:
    # Also true while minimized, unlike get_deadlock_window_rect.
    return bool(find_deadlock_window())


class GameStateReader:
    """
    Follows console.log and reports what the game is doing right now. Not thread-safe: one
    thread calls poll(), which returns a fresh dict each time:
      phase       NOT_RUNNING, NO_LOG, MENU, HIDEOUT, QUEUE, LOADING, IN_MATCH, POST_MATCH,
                  LEFT_MATCH or SPECTATING
      mode        what the log proves about the match type, else ""
      match_id    "" when the log has not named one
      is_local    the match runs on this PC (sandbox, local bots), so no API can list it
      hero        the user's hero, "" when unknown
      started_at  clock start as a Unix time, 0 when the log does not show it
      waiting     in the waiting area before the match starts
      newest_hero the last hero shown while the match loaded, which may be a swap
    """

    def __init__(self, log_path: Optional[Path] = None):
        self.log_path = log_path
        self._good_at: Optional[float] = None
        self._reset_file()

    def _reset_file(self):
        self._pos = 0
        self._partial = b""
        self._first_bytes = b""
        self._last_growth = 0.0
        self._last_line_at = 0.0
        self._reset_session()

    def _reset_session(self):
        self.phase = "MENU"
        self.map_name = ""
        self._players = 0
        self._local_server = False
        self._reset_match()

    def _reset_match(self):
        self.match_id = ""
        self.hero = ""
        self.started_at = 0.0
        self._saw_pregame = False
        self.waiting = False    # in the area before the match, where Ranked lets you swap hero once
        self.newest_hero = ""   # the last hero shown while the match was still loading
        self._custom = False
        self._bots = False

    # --- reading the file ---

    def poll(self) -> dict:
        now = time.monotonic()
        problem = self._find_problem()
        if not problem:
            self._good_at = now
        elif self._good_at is None or now - self._good_at > GAME_GAP_S:
            # Whatever the log says last (it may end mid-match after a crash) is over.
            self._good_at = None
            return self._snapshot(problem)
        return self._snapshot(self.phase)

    def _find_problem(self) -> str:
        """NOT_RUNNING, NO_LOG, or "" when the log can be trusted."""
        if not is_deadlock_running():
            return "NOT_RUNNING"
        if self.log_path is None:
            self.log_path = find_console_log()
        if self.log_path is None or not self._read_new_lines():
            return "NO_LOG"
        if time.time() - max(self._last_growth, self._last_line_at) > GAME_LOG_SILENT_S:
            return "NO_LOG"
        return ""

    def _read_new_lines(self) -> bool:
        """Opens the file only for the moment of reading, so the game can still replace it."""
        try:
            with open(self.log_path, "rb") as f:
                first_bytes = f.read(64)
                size = f.seek(0, 2)
                # A new game session starts the file again.
                if size < self._pos or not first_bytes.startswith(self._first_bytes):
                    self._reset_file()
                self._first_bytes = first_bytes
                if size == self._pos:
                    return True
                first_read = self._pos == 0
                start = max(self._pos, size - GAME_LOG_TAIL_BYTES)
                f.seek(start)
                data = f.read(size - start)
        except OSError:
            return False

        if start != self._pos:
            self._partial = b""
            data = data.partition(b"\n")[2]
        self._pos = size
        lines = (self._partial + data).split(b"\n")
        self._partial = lines.pop()
        for raw in lines:
            self._feed(raw.decode("utf-8", errors="replace").strip("\ufeff\r"))
        if not first_read:
            self._last_growth = time.time()
        elif not self._last_line_at:
            self._last_line_at = self.log_path.stat().st_mtime
        return True

    @staticmethod
    def _line_time(line: str) -> float:
        """The log prints local time without a year."""
        m = _LOG_TIME.match(line)
        if not m:
            return 0.0
        month, day, hour, minute, second = map(int, m.groups())
        now = time.time()
        year = time.localtime(now).tm_year
        try:
            stamp = time.mktime((year, month, day, hour, minute, second, 0, 0, -1))
            if stamp > now + 86400:  # a December line read in January
                stamp = time.mktime((year - 1, month, day, hour, minute, second, 0, 0, -1))
        except (ValueError, OverflowError):
            return 0.0
        return stamp

    # --- understanding one line ---

    def _feed(self, line: str):
        if line[:1].isdigit():
            self._last_line_at = self._line_time(line) or self._last_line_at
        m = _LOG_EVENT.search(line)
        if m:
            getattr(self, f"_on_{m.lastgroup}")(m.group(m.lastgroup))

    def _on_session(self, _):
        self._reset_session()

    def _on_shutdown(self, _):
        self._reset_session()

    def _on_map(self, name: str):
        name = name.lower()
        if name == self.map_name:
            return  # client and server both report the same load
        self.map_name = name
        if name == "dl_hideout":
            self._reset_match()
            self.phase = "HIDEOUT"
        elif self.phase != "SPECTATING":
            if self.phase not in MATCH_PHASES and not self.match_id:  # not a rejoin
                self.hero = ""
                self.started_at = 0.0
            self.phase = "IN_MATCH"

    def _on_empty_map(self, _):
        if self.phase == "SPECTATING":
            self.phase = "MENU"

    def _on_server(self, address: str):
        self._local_server = address.startswith("127.0.0.1")
        self._players = 0

    def _on_disconnect(self, reason: str):
        self.map_name = ""
        # LOOPDEACTIVATE is only the switch from one map to the next.
        if "LOOPDEACTIVATE" not in reason.upper() and self.phase in MATCH_PHASES:
            self.phase = "LEFT_MATCH"

    def _on_players(self, count: str):
        self._players = int(count)

    def _on_state(self, name: str):
        # The hideout runs through the same states. The numbers after the names change
        # between game versions, so only the names are used.
        if self.map_name == "dl_hideout" or not (self.map_name or self.match_id):
            return
        if self.phase in ("SPECTATING", "LEFT_MATCH") and not self.map_name:
            return
        self.waiting = name == "PreGameWait" and not self.started_at
        if name == "GameInProgress":
            self.phase = "IN_MATCH"
            # Without the pre-game states this is a rejoin, and the real start is unknown.
            if self._saw_pregame and not self.started_at:
                self.started_at = self._last_line_at
        elif "postgame" in name.lower():
            self.phase = "POST_MATCH"
        elif name in ("WaitingForPlayersToJoin", "HeroSelection", "MatchIntro", "WaitForMapToLoad", "PreGameWait"):
            self._saw_pregame = True
            if not self.started_at:
                self.phase = "LOADING"

    def _on_queue_start(self, _):
        if self.phase in ("HIDEOUT", "MENU"):
            self.phase = "QUEUE"
        self._custom = False

    def _on_queue_stop(self, _):
        if self.phase == "QUEUE":
            self.phase = "HIDEOUT" if self.map_name == "dl_hideout" else "MENU"
        self._bots = False

    def _on_custom_start(self, _):
        self._custom = True

    def _on_bot_start(self, _):
        self._bots = True

    def _on_bot_added(self, _):
        # The hideout and the sandbox always spawn practice bots.
        if self.map_name not in ("", "dl_hideout", "new_player_basics"):
            self._bots = True

    def _on_match_made(self, match_id: str):
        if match_id != self.match_id:
            custom, bots = self._custom, self._bots
            self._reset_match()
            self._custom, self._bots = custom, bots
            self.match_id = match_id
        self.map_name = ""
        self.phase = "LOADING"

    def _on_match_gone(self, match_id: str):
        if match_id == self.match_id and self.phase in MATCH_PHASES + ("LEFT_MATCH",):
            self.phase = "POST_MATCH"

    def _on_spectate(self, _):
        self._reset_match()
        self.phase = "SPECTATING"

    def _on_spawn(self, key: str):
        # Printed by a server on this PC, where the only human is the user.
        if self._local_server:
            self.hero = HERO_LOG_NAMES.get(key.lower(), self.hero)

    def _on_model(self, folder: str):
        name = HERO_LOG_NAMES.get(re.sub(r"_v\d+$", "", folder.lower()), "")
        if not name or self.phase in ("SPECTATING", "POST_MATCH", "LEFT_MATCH"):
            return
        if self.map_name == "dl_hideout" and self._players > 1:
            return  # a party shares the hideout, so this may be someone else's hero
        if self.phase == "LOADING":
            self.newest_hero = name
        # The user can swap hero in the hideout and the sandbox. In Ranked once before the match, but there
        # the log may also mean somebody else: overlay.py checks newest_hero against the faces on screen.
        if not self.hero or self.map_name in ("dl_hideout", "new_player_basics"):
            self.hero = name

    def _mode(self) -> str:
        if self.phase not in MATCH_PHASES + ("POST_MATCH", "LEFT_MATCH"):
            return ""
        if self.map_name == "new_player_basics":
            return "Sandbox"
        if self._bots:
            return "Bot match"
        if self._custom:
            return "Custom match"
        if self._local_server and self.map_name:
            return "Local match"
        return ""

    def _snapshot(self, phase: str) -> dict:
        known = phase not in ("NOT_RUNNING", "NO_LOG")
        return {
            "phase": phase,
            "mode": self._mode() if known else "",
            "match_id": self.match_id if known else "",
            "is_local": bool(known and self._local_server and self.map_name),
            "hero": self.hero if known else "",
            "started_at": self.started_at if known else 0,
            "waiting": bool(known and self.waiting and self.phase == "LOADING"),
            "newest_hero": self.newest_hero if known else "",
        }


def sync_hero_portraits() -> dict[str, str]:
    """Hero name -> portrait file name. Downloads what is missing, at most once a week."""
    index: dict[str, str] = {}
    try:
        saved = json.loads(PORTRAITS_INDEX_FILE.read_text(encoding="utf-8"))
        index = saved if isinstance(saved, dict) else {}
        on_disk = all((PORTRAITS_DIR / str(name)).is_file() for name in index.values())
        if index and on_disk and time.time() - PORTRAITS_INDEX_FILE.stat().st_mtime < 86400 * 7:
            return index
    except (OSError, ValueError):
        pass

    data = _get_list(ASSETS_URL)
    if not data:
        return index  # API down: the portraits already on disk still work

    PORTRAITS_DIR.mkdir(parents=True, exist_ok=True)
    wanted: dict[str, tuple[str, str]] = {}
    for hero in data:
        images = hero.get("images")
        name, url = hero.get("name"), images.get("icon_hero_card") if isinstance(images, dict) else ""
        if not hero.get("player_selectable") or not (isinstance(name, str) and name and isinstance(url, str) and url):
            continue
        wanted[name] = (url, re.sub(r"[^a-zA-Z0-9_-]", "_", name).lower() + ".png")
    there = _save_pictures([(url, PORTRAITS_DIR / file_name) for url, file_name in wanted.values()])
    index.update({name: file_name for name, (_, file_name) in wanted.items() if PORTRAITS_DIR / file_name in there})
    lacking = sum(PORTRAITS_DIR / file_name not in there for _, file_name in wanted.values())
    # One picture that the server does not have must not keep all the others out for good.
    if index and lacking <= len(wanted) // 10:
        write_json(PORTRAITS_INDEX_FILE, index)
        if lacking:
            soon = time.time() - 86400 * 7 + 3600  # tried again in an hour
            os.utime(PORTRAITS_INDEX_FILE, (soon, soon))
    return index


def fetch_pictures() -> bool:
    """Off the UI thread, before a match: the first start has about 230 small pictures to download."""
    return bool(sync_hero_portraits()) and bool(sync_item_icons(verbose=False))


def _digit_templates(shapes: tuple) -> np.ndarray:
    rows = np.array([[int(c, 16) for c in shape] for shape in shapes], dtype=np.float32)
    rows -= rows.mean(axis=1, keepdims=True)
    return rows / np.linalg.norm(rows, axis=1, keepdims=True)


_DIGITS, _CLOCK_DIGITS = _digit_templates(DIGIT_SHAPES), _digit_templates(CLOCK_SHAPES)


def _topbar_centre(slot: int) -> float:
    """Middle of a portrait, 0 to 11 from left to right, in reference pixels from the screen's centre."""
    side = slot if slot < TOPBAR_TEAM_SIZE else 2 * TOPBAR_TEAM_SIZE - 1 - slot
    offset = REF_W / 2 - (TOPBAR_LEFT_X + TOPBAR_DX * side)
    return -offset if slot < TOPBAR_TEAM_SIZE else offset


def _topbar_patch(bar: np.ndarray, h: int, w: int, box: tuple, zoom: int) -> np.ndarray:
    """A box of the bar at zoom times reference size. Its x counts from the screen's centre."""
    scale = h / REF_H
    x, y, box_w, box_h = box
    grid_x = (np.arange(box_w * zoom, dtype=np.float32) + 0.5) / zoom
    grid_y = (np.arange(box_h * zoom, dtype=np.float32) + 0.5) / zoom
    map_x, map_y = np.meshgrid((x + grid_x) * scale + w / 2 - 0.5, (y + grid_y) * scale - 0.5)
    if scale > zoom / 2:  # large screens: smooth first, or thin strokes break up
        bar = cv2.GaussianBlur(bar[:int((y + box_h + 4) * scale)], (0, 0), scale / zoom / 2)
    return cv2.remap(bar, map_x, map_y, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)


def _read_souls(patch: np.ndarray, digit_h: float) -> Optional[tuple[float, float]]:
    """(value, step) in thousands: 4.8k is (4.8, 0.1) and 29k is (29, 1). None when any digit is in doubt."""
    plate = np.median(patch.reshape(-1, 3), axis=0)
    # White text on blue, near black on everything else.
    for text_color, cuts in (((245, 242, 235), (0.62, 0.52, 0.72)), ((0, 18, 38), (0.42, 0.34, 0.5))):
        towards = np.array(text_color, dtype=np.float32) - plate
        if float(np.linalg.norm(towards)) < 60:
            continue
        ink = (patch - plate) @ towards / float(towards @ towards)
        top = float(np.percentile(ink[:, SOULS_ZOOM * 4:-SOULS_ZOOM * 4], 99.5))
        if top < 0.5:
            continue
        for cut in cuts:
            value = _read_ink(np.clip(ink / top, 0, 1), cut, digit_h * SOULS_ZOOM)
            # Under 10k the bar always shows a decimal, so a lone digit has lost its other half.
            if value is not None and value != (value[0] % 10, 1.0):
                return value
    return None


def _shows_respawn_timer(patch: np.ndarray) -> bool:
    """True when a red number stands on the portrait. Red hair or skin does not read as digits."""
    ink = np.clip((patch[:, :, 2] - patch[:, :, 1]) / 170, 0, 1)
    value = _read_ink(ink, 0.6, RESPAWN_DIGIT_H * SOULS_ZOOM)
    return value is not None and value[1] == 1.0


def _clock_digit(ink: np.ndarray, x: float, y: float) -> str:
    """The digit in this place of the clock, "" when there is none or it is in doubt. A 1 is narrower, and moves its neighbours."""
    cells = []
    for shift in range(-6, 13, 2):
        left, top = max(0, int(round(x + shift))), max(0, int(round(y)))
        cell = ink[top:top + CLOCK_CELL[1], left:left + CLOCK_CELL[0]]
        if cell.shape == CLOCK_CELL[::-1] and float(cell.max()) >= 0.5:
            cells.append(cv2.resize(cell, (DIGIT_W, DIGIT_H), interpolation=cv2.INTER_AREA).ravel())
    if not cells:
        return ""
    shapes = np.stack(cells)
    shapes = shapes - shapes.mean(axis=1, keepdims=True)
    scores = (_CLOCK_DIGITS @ (shapes / np.maximum(1e-6, np.linalg.norm(shapes, axis=1, keepdims=True))).T).max(axis=1)
    order = np.argsort(scores)
    return str(order[-1]) if scores[order[-1]] >= 0.8 and scores[order[-1]] - scores[order[-2]] >= 0.06 else ""


def read_clock(frame: Optional[np.ndarray]) -> Optional[int]:
    """The match clock at the top of the screen, in seconds. It stands still in a pause. None when it is covered or in doubt."""
    if frame is None:
        return None
    h, w = frame.shape[:2]
    bar = np.ascontiguousarray(frame[:int(TOPBAR_H * h / REF_H)])
    patch = _topbar_patch(bar, h, w, CLOCK_BOX, SOULS_ZOOM)
    plate = np.median(patch.reshape(-1, 3), axis=0)
    towards = np.array((245, 242, 235), dtype=np.float32) - plate
    if float(np.linalg.norm(towards)) < 60:
        return None
    ink = (patch - plate) @ towards / float(towards @ towards)
    ink = np.clip(ink / max(0.3, float(np.percentile(ink, 99))), 0, 1)
    # The two dots come first: they prove that it is a clock and say where its digits stand, all of one width.
    count, _, stats, _ = cv2.connectedComponentsWithStats((ink > 0.55).astype(np.uint8))
    dots = [(x + dw / 2, y + dh / 2) for x, y, dw, dh, _ in stats[1:count] if 5 <= dw <= 16 and 5 <= dh <= 16]
    for ax, ay in dots:
        for bx, by in dots:
            if not 13 <= by - ay <= 22 or abs(ax - bx) > 3:
                continue
            x, y = (ax + bx) / 2, (ay + by) / 2 - 23
            tens, ones, tens_s, ones_s = (_clock_digit(ink, x + dx, y) for dx in CLOCK_PLACES)
            # A minute under ten stands left of the middle, so the dots say how many digits there must be.
            long = x - ink.shape[1] / 2 > -9
            if ones and tens_s and ones_s and tens_s <= "5" and bool(tens) == long:
                return int(tens + ones) * 60 + int(tens_s + ones_s)
    return None


class ClockWatch:
    """
    Keeps his clock with the one on screen, which stands still in a pause while the log says nothing about it.
    Only two readings that fit together count, so one misread digit changes nothing.
    """

    def __init__(self):
        self.new_match()

    def new_match(self):
        self._last: Optional[tuple[int, float]] = None
        self.waiting = False  # look again soon: something changed, or the game is paused

    def look(self, seen: Optional[int], at: float, clock: Optional[float]) -> Optional[tuple[float, bool]]:
        """(the clock at that time, whether it stands still), or None when there is nothing to go by. at is time.time()."""
        self.waiting = False
        if seen is None:
            return None
        last, self._last = self._last, (seen, at)
        if last is None or at - last[1] > 40:
            self.waiting = clock is None or abs(seen + 0.5 - clock) > 2
            return None
        gone, passed = seen - last[0], at - last[1]
        if gone < 0 or gone > passed + 1.5:
            self.waiting = True  # one of the two was misread, or it still counts down to the start
            return None
        stands = gone == 0 and passed > 1.2
        self.waiting = stands
        return (seen + 0.5, stands) if gone or stands else None


def _read_ink(ink: np.ndarray, cut: float, digit_h: float) -> Optional[tuple[float, float]]:
    count, _, stats, _ = cv2.connectedComponentsWithStats((ink > cut).astype(np.uint8))
    boxes = sorted(tuple(int(v) for v in row) for row in stats[1:count])
    digits = [b for b in boxes if 0.75 * digit_h <= b[3] <= 1.15 * digit_h and b[2] <= 0.95 * digit_h]
    if not 1 <= len(digits) <= 4 or max(d[3] for d in digits) > 1.12 * min(d[3] for d in digits):
        return None
    text, dot_at = "", -1
    bottom = digits[0][1] + digits[0][3]
    for i, (x, y, w, h, _) in enumerate(digits):
        shape = cv2.resize(ink[y:y + h, x:x + w], (DIGIT_W, DIGIT_H), interpolation=cv2.INTER_AREA).ravel()
        shape = shape - shape.mean()
        scores = _DIGITS @ (shape / max(1e-6, float(np.linalg.norm(shape))))
        order = np.argsort(scores)
        if scores[order[-1]] < DIGIT_MIN_SCORE or scores[order[-1]] - scores[order[-2]] < DIGIT_MIN_LEAD:
            return None
        text += str(order[-1])
        if i + 1 == len(digits):
            continue
        gap_start, gap_end = x + w, digits[i + 1][0]
        if gap_end - gap_start > 0.85 * digit_h:
            return None  # something between them was not read
        if any(gap_start <= b[0] and b[0] + b[2] <= gap_end and b[3] < 0.35 * digit_h
               and abs(b[1] + b[3] - bottom) < 0.15 * digit_h and b[4] > 0.015 * digit_h ** 2 for b in boxes):
            if dot_at >= 0:
                return None
            dot_at = len(text)
        elif gap_end - gap_start > 0.35 * digit_h:
            return None  # room for a dot that was not seen
    if dot_at < 0:
        return float(text), 1.0
    decimals = len(text) - dot_at
    return round(int(text) / 10 ** decimals, decimals), 10.0 ** -decimals


def _read_team_bar(bar: np.ndarray, h: int, w: int, side: int) -> dict:
    """
    One team's {"souls", "dead"}, side 0 is the left one, dead lists slots, None is unknown. Souls only count when the team's total
    fits the sum of its six players, so a misread digit cannot get through. A player is down when
    the souls plate is faded and the red respawn countdown can be read on the portrait.
    """
    slots = range(side * TOPBAR_TEAM_SIZE, (side + 1) * TOPBAR_TEAM_SIZE)
    x, y, box_w, box_h = TEAM_SOULS_BOXES[side]
    total = _read_souls(_topbar_patch(bar, h, w, (x - REF_W / 2, y, box_w, box_h), SOULS_ZOOM), TEAM_DIGIT_H)

    low, high, dead, readable = 0.0, 0.0, [], True
    for slot in slots:
        centre = _topbar_centre(slot)
        x, y, box_w, box_h = PLAYER_SOULS_BOX
        plate = _topbar_patch(bar, h, w, (centre + x, y, box_w, box_h), SOULS_ZOOM)
        value = _read_souls(plate, PLAYER_DIGIT_H) if total else None
        if value is None:
            total = None
        else:
            low += value[0] - value[1] / 2
            high += value[0] + value[1]

        color = np.median(plate.reshape(-1, 3), axis=0)
        alive = any(np.abs(color - np.array(c)).max() <= PLATE_MAX_OFF for c in PLATE_COLORS)
        x, y, box_w, box_h = RESPAWN_BOX
        timer = _shows_respawn_timer(_topbar_patch(bar, h, w, (centre + x, y, box_w, box_h), SOULS_ZOOM))
        if alive == timer:
            readable = False  # the two signs disagree: covered, or a look not known here
        elif timer:
            dead.append(slot)

    souls = None
    if total and total[0] < high and total[0] + total[1] > low:
        souls = total[0]
    return {"souls": souls, "dead": dead if readable else None}


class TopBarReader:
    """
    Reads both teams off the hero portraits at the top of the screen. One reader per match,
    used by one thread. A portrait counts once two scans agree. Dead heroes are drawn as a
    dark shape and stay unknown until they are back.
    """

    def __init__(self):
        self._bank: Optional[dict] = None  # same layout as the item icon bank
        self._last_seen: list[str] = [""] * (2 * TOPBAR_TEAM_SIZE)
        self.slots: list[str] = [""] * (2 * TOPBAR_TEAM_SIZE)
        self._likely: list[str] = [""] * (2 * TOPBAR_TEAM_SIZE)  # best guess where no portrait is certain

    def _load_templates(self):
        crop_x, crop_y, crop_w, crop_h = PORTRAIT_CROP
        names, vectors, masks = [], [], []
        for name, file_name in sync_hero_portraits().items():
            raw = _read_picture(PORTRAITS_DIR / file_name)
            if raw is None or raw.ndim != 3 or raw.shape[2] != 4:
                continue
            card = cv2.resize(raw, (PORTRAIT_W, PORTRAIT_H), interpolation=cv2.INTER_AREA)
            card = card[crop_y:crop_y + crop_h, crop_x:crop_x + crop_w]
            weight = (card[:, :, 3].reshape(-1, 1) > 200).astype(np.float32)
            if not weight.any():
                continue
            pixels = card[:, :, :3].reshape(-1, 3).astype(np.float32)
            centered = (pixels - (pixels * weight).sum(axis=0) / weight.sum()) * weight
            names.append(name)
            vectors.append((centered / max(1e-6, float(np.linalg.norm(centered)))).ravel())
            masks.append(weight.ravel())
        if names:
            mask_rows = np.stack(masks)
            self._bank = {
                "names": names,
                "vectors": np.stack(vectors),
                "masks": mask_rows,
                "areas": mask_rows.sum(axis=1),
                "mask_ids": np.arange(len(names)),
            }

    def scan(self, frame: Optional[np.ndarray]) -> bool:
        """Looks at the portraits not known yet. Returns True when one became known."""
        if frame is None:
            return False
        if self._bank is None:
            self._load_templates()
        if self._bank is None:
            return False  # no portraits on disk and no connection yet
        h, w = frame.shape[:2]
        scale = h / REF_H
        crop_x, crop_y, crop_w, crop_h = PORTRAIT_CROP
        pad = PORTRAIT_SEARCH
        bar_h = crop_y + crop_h + pad
        bar = frame[:int(round(bar_h * scale))]
        if scale != 1:
            bar = cv2.resize(bar, (int(round(w / scale)), bar_h), interpolation=cv2.INTER_AREA)
        middle = bar.shape[1] / 2

        seen = list(self.slots)
        for i, known in enumerate(self.slots):
            if known:
                continue
            side = i if i < TOPBAR_TEAM_SIZE else len(self.slots) - 1 - i
            offset = REF_W / 2 - (TOPBAR_LEFT_X + TOPBAR_DX * side)
            centre = middle - offset if i < TOPBAR_TEAM_SIZE else middle + offset
            x = int(round(centre - PORTRAIT_W / 2)) + crop_x
            if x - pad < 0 or x + crop_w + pad > bar.shape[1]:
                continue
            seen[i], self._likely[i] = self._match(bar[crop_y - pad:bar_h, x - pad:x + crop_w + pad])

        if sum(map(bool, seen)) < PORTRAIT_MIN_COUNT:
            seen = list(self.slots)
        before = list(self.slots)
        self.slots = [
            known or (name if name == last else "")
            for known, name, last in zip(self.slots, seen, self._last_seen)
        ]
        self._last_seen = seen
        return self.slots != before

    def _match(self, roi: np.ndarray) -> tuple[str, str]:
        """(the hero in this place, "" unless one portrait clearly beats all others; the likeliest one)"""
        _, _, crop_w, crop_h = PORTRAIT_CROP
        views = np.lib.stride_tricks.sliding_window_view(roi, (crop_h, crop_w), axis=(0, 1))
        shifts = list(views.transpose(0, 1, 3, 4, 2).reshape(-1, crop_h, crop_w, 3))
        scores = _score_item_slots(shifts, self._bank).max(axis=0)
        order = np.argsort(scores)
        best, second = float(scores[order[-1]]), float(scores[order[-2]]) if len(order) > 1 else 0.0
        name, lead = self._bank["names"][order[-1]], best - second
        certain = (best >= PORTRAIT_MIN_SCORE and lead >= PORTRAIT_MIN_LEAD) or (
            best >= PORTRAIT_CLEAR_SCORE and lead >= PORTRAIT_CLEAR_LEAD
        )
        likely = best >= OWN_SKIN_SCORE and lead >= OWN_SKIN_LEAD
        return name if certain else "", name if likely else ""

    def _find_user(self, user_hero: str):
        """
        Your own portrait may show a skin nobody drew for us. The log says who you are, so the place
        that looks most like you is yours, or the only place left when everyone else is known.
        """
        if not user_hero or user_hero in self.slots or sum(map(bool, self.slots)) < PORTRAIT_MIN_COUNT:
            return
        open_places = [i for i, name in enumerate(self.slots) if not name]
        alike = [i for i in open_places if self._likely[i] == user_hero]
        if len(alike) == 1:
            self.slots[alike[0]] = user_hero
        elif len(open_places) == 1:
            self.slots[open_places[0]] = user_hero

    def is_complete(self) -> bool:
        return all(self.slots)

    def standing(self, user_hero: str, frame: Optional[np.ndarray]) -> dict:
        """
        Who is ahead and who is down in this picture, from the user's side: our_souls, their_souls
        and lead in thousands, our_dead and their_dead as counts, dead as the names among them that
        are known, at as the time. What is not certain is left out, and nothing certain gives {}.
        """
        n = TOPBAR_TEAM_SIZE
        in_left, in_right = user_hero in self.slots[:n], user_hero in self.slots[n:]
        if frame is None or not user_hero or in_left == in_right:
            return {}
        h, w = frame.shape[:2]
        bar = np.ascontiguousarray(frame[:int(TOPBAR_H * h / REF_H)])
        sides = [_read_team_bar(bar, h, w, side) for side in (0, 1)]
        ours, theirs = sides if in_left else sides[::-1]
        seen = {}
        if ours["souls"] is not None and theirs["souls"] is not None:
            seen.update(our_souls=ours["souls"], their_souls=theirs["souls"], lead=ours["souls"] - theirs["souls"])
        if ours["dead"] is not None and theirs["dead"] is not None:
            seen.update(our_dead=len(ours["dead"]), their_dead=len(theirs["dead"]))
            seen["dead"] = [self.slots[i] for i in ours["dead"] + theirs["dead"] if self.slots[i]]
        if seen:
            seen["at"] = time.time()
        return seen

    def teams(self, user_hero: str) -> Optional[dict]:
        """
        Both teams, seen from the side the user's hero is on. None until that hero is found,
        because only it proves which side is the user's. The game draws each team in lane
        order, so portraits 1-2, 3-4 and 5-6 of one team face the same places of the other.
        """
        self._find_user(user_hero)
        n = TOPBAR_TEAM_SIZE
        left, right = self.slots[:n], self.slots[n:]
        in_left, in_right = user_hero in left, user_hero in right
        if not user_hero or in_left == in_right:  # not found, or a mirror match
            return None
        mine, theirs = (left, right) if in_left else (right, left)

        # With fewer than six a side (Street Brawl, small custom games) places are not lanes.
        # An outermost portrait proves a full team.
        full_teams = (left[0] or left[1]) and (right[-1] or right[-2])
        lanes = []
        if full_teams:
            user_pair = mine.index(user_hero) // 2
            for pair in sorted(range(n // 2), key=lambda p: (p != user_pair, p)):
                allies = sorted(filter(None, mine[pair * 2:pair * 2 + 2]), key=lambda h: h != user_hero)
                enemies = list(filter(None, theirs[pair * 2:pair * 2 + 2]))
                if allies and enemies:
                    lanes.append({"lane": pair + 1, "allies": allies, "enemies": enemies})
                elif pair == user_pair:
                    break  # the first lane listed must be the user's own
        return {
            "allies": list(filter(None, mine)),
            "enemies": list(filter(None, theirs)),
            "lanes": lanes,
        }


def _listed_mode(match: dict) -> str:
    if match.get("game_mode") == 4:
        return "Street Brawl"
    return {1: "Unranked", 2: "Custom match", 3: "Bot match", 4: "Ranked"}.get(match.get("match_mode"), "")


def _get_active_matches(acct: str) -> Optional[list[dict]]:
    """None when the request failed, which is not the same as "no live match"."""
    matches = _get_json(f"{API_BASE}/matches/active?account_id={acct}")
    if not isinstance(matches, list):
        return None
    return [m for m in matches if isinstance(m, dict) and isinstance(m.get("players"), list)]


def fetch_listed_match(steam32_id: str, match_id: str = "") -> Optional[dict]:
    """
    Players of the match the user is in now, if the public list has it. Never falls back to an
    old match. match_id comes from the game's log; without it the list is searched by account.
    """
    acct = normalize_steam32_id(steam32_id)
    if not acct:
        return None
    active_list = _get_active_matches(acct)
    if not isinstance(active_list, list):
        return None
    for m in active_list:
        if match_id and str(m.get("match_id")) != str(match_id):
            continue
        parsed = _parse_players(
            m.get("match_id", match_id),
            m.get("players", []),
            acct,
            start_time=m.get("start_time") or 0,
            is_live=True,
        )
        if parsed:
            parsed["game_mode"] = _listed_mode(m)
            return parsed
    return None


def build_current_match(game: dict, listed: Optional[dict] = None, seen: Optional[dict] = None) -> dict:
    """
    Joins the game's own state with the public player list and the teams seen on screen, in
    the shape fetch_active_match returns. The log decides phase and clock, the list and the
    screen add players, and only the screen knows lanes. Unknown values stay empty.
    """
    listed = listed or {}
    seen = seen or {}
    if game["match_id"] and listed.get("match_id") and listed["match_id"] != game["match_id"]:
        listed = {}  # answer for an earlier match
    in_progress = game["phase"] == "IN_MATCH"
    start_time = game["started_at"] or listed.get("start_time") or 0
    lanes = listed.get("lanes") or seen.get("lanes", [])
    if seen.get("after_swap"):  # the public list may still show who everybody was before the swaps
        listed = {**listed, "user_hero": seen.get("hero", "")}
        if seen.get("complete"):
            listed.update(allies=seen["allies"], enemies=seen["enemies"], lanes=seen["lanes"])
            lanes = seen["lanes"]
    if game["mode"] == "Street Brawl" or listed.get("game_mode") == "Street Brawl":
        lanes = listed.get("lanes", [])
    return {
        "match_id": game["match_id"] or listed.get("match_id", ""),
        "match_state": "IN_PROGRESS" if in_progress else "LOBBY",
        "is_live": True,
        "is_demo": False,
        "ended_at": 0,
        "lanes_known": bool(lanes),
        "lanes": lanes,
        "start_time": int(start_time),
        "elapsed_seconds": max(0, int(time.time() - start_time)) if start_time else 0,
        "user_hero": listed.get("user_hero") or game["hero"],
        "allies": listed.get("allies") or seen.get("allies", []),
        "enemies": listed.get("enemies") or seen.get("enemies", []),
        "roster_complete": bool(listed.get("enemies") or seen.get("complete")),
        "from_game_log": True,
        "is_local": game["is_local"],
        "game_mode": game["mode"] or listed.get("game_mode", ""),
        "clock_source": "log" if game["started_at"] else "api" if start_time else "",
    }


def fetch_active_match(steam32_id: str) -> Optional[dict]:
    acct = normalize_steam32_id(steam32_id)
    if not acct:
        return None

    hud_match_id = _match_id_watch.feed(ocr_match_id_from_screen())
    loading_hero = ocr_loading_hero_from_screen()

    if hud_match_id:
        parsed = fetch_match_metadata(hud_match_id, acct)
        if parsed:
            # The match ID stays on screen after the game ends. fetch_match_metadata reports a
            # match with a final duration as POST_MATCH, so it is never relabelled as live here.
            if not parsed.get("user_hero") and loading_hero:
                parsed["user_hero"] = loading_hero
            return parsed

        active_list = _get_active_matches(acct)
        if active_list is None:
            return None  # request failed: keep whatever the overlay already shows
        if isinstance(active_list, list):
            for m in active_list:
                players = m.get("players", [])
                if any(normalize_steam32_id(p.get("account_id", "")) == acct for p in players if isinstance(p, dict)):
                    parsed = _parse_players(
                        m.get("match_id", hud_match_id),
                        players,
                        acct,
                        start_time=m.get("start_time") or 0,
                        is_live=True,
                    )
                    if parsed and not parsed.get("user_hero") and loading_hero:
                        parsed["user_hero"] = loading_hero
                    return parsed

        return {
            "match_id": str(hud_match_id),
            "match_state": "LOBBY",
            "is_live": True,
            "is_demo": False,
            "ended_at": 0,
            "lanes_known": False,
            "lanes": [],
            "start_time": 0,
            "elapsed_seconds": 0,
            "user_hero": loading_hero,
            "allies": [],
            "enemies": [],
        }

    active_list = _get_active_matches(acct)
    if active_list is None:
        return None  # request failed, which is not the same as "no live match"
    if isinstance(active_list, list) and active_list:
        for m in active_list:
            players = m.get("players", [])
            if any(normalize_steam32_id(p.get("account_id", "")) == acct for p in players if isinstance(p, dict)):
                return _parse_players(
                    m.get("match_id", "live"),
                    players,
                    acct,
                    start_time=m.get("start_time") or 0,
                    is_live=True,
                )

    history = _get_json(f"{API_BASE}/players/{acct}/match-history?limit=1")
    if isinstance(history, list) and history and isinstance(history[0], dict):
        latest = history[0]
        match_id = latest.get("match_id")
        if match_id:
            return fetch_match_metadata(match_id, acct, finished=True)

    return None


def get_steam_match_history(steam32_id: str | int, limit: int = 10) -> list[dict]:
    acct = normalize_steam32_id(steam32_id)
    if not acct:
        return []

    data = _get_json(f"{API_BASE}/players/{acct}/match-history?limit={limit}")
    return [match for match in data if isinstance(match, dict)] if isinstance(data, list) else []


if __name__ == "__main__":
    sid = detect_logged_in_steam32_id()
    if not sid:
        profile_path = BASE_DIR / "steam_profile.json"
        if profile_path.exists():
            try:
                sid = normalize_steam32_id(
                    json.loads(profile_path.read_text(encoding="utf-8")).get("steam_account_id", "")
                )
            except Exception:
                pass
    print(f"Auto-detected Steam32 ID: {sid}", flush=True)
    print(json.dumps(fetch_active_match(sid), indent=2), flush=True)