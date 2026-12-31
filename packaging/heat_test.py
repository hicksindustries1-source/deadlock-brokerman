"""Run with the zip's own Python on Windows, after smoke_test.py: he takes "i hate you" badly, and an apology cools him."""
import faulthandler
import os
import sys
import time
from pathlib import Path

APP = Path(sys.argv[1]).resolve() / "app"
faulthandler.dump_traceback_later(90, exit=True)


def fail(kind, error, _tb):
    print(f"::error::{kind.__name__}: {error}", flush=True)
    os._exit(1)


sys.excepthook = fail
os.chdir(APP)
sys.path.insert(0, str(APP))
import live_api  # first, it limits the cores
import overlay
from broker_lore import Shop

for poller in ("start_game_state_poller", "start_live_match_poller", "start_team_reader", "start_item_scanner_poller"):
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


bridge.game_state_changed.emit({"phase": "HIDEOUT", "mode": "", "match_id": "", "is_local": False, "hero": "Celeste", "started_at": 0})
wait(1)
for words, title, heat in (("i hate you", "HEAT 1 OF 3", 1), ("your dead", "HEAT 3 OF 3", 3), ("sorry", "HEAT 2 OF 3", 2)):
    him.hear(words)
    wait(0.5)
    assert toast.isVisible() and toast.title_label.text() == title and him.back_room.heat() == heat, \
        f"{words!r}: title {toast.title_label.text()!r}, heat {him.back_room.heat()}"
    print(f"::notice::{words!r}: {toast.title_label.text()}", flush=True)
him.hear("best coffee shop in new york")
wait(0.5)
name = him.back_room.manners._sent_to[0]
assert name and name.split()[-1] in " ".join(label.text() for label in toast.findChildren(overlay.QLabel)), f"no place on the card: {name!r}"
print(f"::notice::coffee: {name}", flush=True)
os._exit(0)
