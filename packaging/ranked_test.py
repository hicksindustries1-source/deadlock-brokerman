"""
Run with the zip's own Python on Windows, after heat_test.py: Ranked and his shelf are off for a new player and open
after a click under House rules, today's item list is read and fits his notes, the Ranked page opens, a click on a face is remembered,
and in a made-up waiting area he names one free hero, or none once his shop is hostile. There is no game here,
so reading real faded portraits is not checked.
"""
import faulthandler
import os
import sys
import time
from pathlib import Path

__file__ = os.path.abspath(__file__)  # before the folder changes
APP = Path(sys.argv[1]).resolve() / "app"
faulthandler.dump_traceback_later(170, exit=True)


def fail(kind, error, _tb):
    print(f"::error::{kind.__name__}: {error}", flush=True)
    os._exit(1)


sys.excepthook = fail
os.chdir(APP)
sys.path.insert(0, str(APP))
import live_api  # first, it limits the cores
import broker_live
import numpy as np
import overlay
from broker_lore import Shop
from broker_ranked import DraftReader

for poller in ("start_game_state_poller", "start_live_match_poller", "start_team_reader", "start_item_scanner_poller", "_count_unlocked"):
    setattr(overlay.BrokermanOverlay, poller, lambda self: None)  # there is no game here to look at
app = overlay.QApplication([])
bridge, toast = overlay.OverlayBridge(), overlay.LoreToast()
him = overlay.BrokermanOverlay(bridge, toast)
toast.anchor_widget = him
him.lore = Shop(him, toast, bridge)
him.show()


def wait(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


wait(0.5)
if not him.is_expanded:
    him.toggle()
assert not him.ranked_btn.isVisible() and not him.goods_btn.isVisible(), "Ranked and the shelf have to be off at first"
him.open_rules()
for key in ("ranked", "souls"):
    him.switches[key].click()
him.close_counter()
wait(0.3)
him.goods_btn.click()
wait(0.3)
assert him.shelf_page.isVisible() and him.rack.height() > 50, "his shelf did not open"
him.close_counter()
live_api._save_shop(live_api._get_list(live_api.ITEMS_URL))
shop, notes = broker_live._read_shop(), [x for items in overlay.GAME_DATA["shop_items"].values() for x in items]
assert shop, "today's item list could not be read"
print(f"::notice::shop: {len(shop)} items today, {sum(x not in shop for x in notes)} of his {len(notes)} gone", flush=True)
assert him.ranked_btn.isVisible(), "the Ranked button is missing"
him.ranked_btn.click()
wait(0.5)
assert him.ranked.isVisible() and him.ranked_label.text() == "Which heroes are yours?", him.ranked_label.text()
assert him.shelf_faces.height() > 50, "no faces on the shelf"

mine = ["Haze", "Infernus", "Vindicta", "Mina"]
for name in mine:
    him._click_shelf(name)
wait(0.3)
assert set(him.shelf.unlocked()) == set(mine) and (APP / "broker_ranked.json").exists(), him.shelf.unlocked()
assert him.ranked_label.text().startswith("Queue with "), him.ranked_label.text()
screen = him.screen().availableGeometry()
assert him.panel.height() <= screen.height(), f"{him.panel.height()} high on {screen.height()}"

friends = ["Viscous", "Seven", "Graves", "Dynamo", "Lash", "Ivy"]
foes = ["Abrams", "Mo & Krill", "Victor", "Shiv", "Kelvin", "Warden"]
state = {"phase": "LOADING", "mode": "", "map": "", "match_id": "100", "is_local": False, "hero": "Viscous",
         "started_at": 0, "waiting": True, "newest_hero": ""}


def draft():
    him._latest_game = state
    him._on_game_state(dict(state))
    him._on_draft_seen(dict(friends=friends, foes=foes, hero="Viscous", is_draft=True, match_id="100"))
    wait(0.5)
    return toast.body_label.text()


says = draft()
named = [name for name in mine if name in says]
assert "Swap to" in says and named or "Stay on Viscous" in says, says
him._draft, him._advice = {}, None
him.back_room.mood = lambda: "enemy"
cold = draft()
assert "Pick your own hero" in cold and not any(name in cold for name in mine), cold

reader = DraftReader()
for shade in (0, 90):
    seen = reader.look(np.full((1080, 1920, 3), shade, np.uint8), "Viscous")
    assert not seen.get("foes"), f"he sees enemies on an empty picture: {seen}"
print(f"::notice::ranked: {says!r}, hostile: {cold!r}, page {him.panel.width()} x {him.panel.height()}", flush=True)
for name in ("broker_switches.json", "broker_ranked.json", "broker_goods.json"):
    (APP / name).unlink(missing_ok=True)
os._exit(0)
