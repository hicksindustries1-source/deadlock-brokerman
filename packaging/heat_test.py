"""
Run with the zip's own Python on Windows, after smoke_test.py: he takes "i hate you" badly, an apology cools him, and at
Heat 6 he locks his shop. The lock outlives a restart, and in the demo it opens again after 30 seconds.
"""
import faulthandler
import os
import subprocess
import sys
import time
from pathlib import Path

__file__ = os.path.abspath(__file__)  # before the folder changes
APP, MODE = Path(sys.argv[1]).resolve() / "app", (sys.argv[2:] or ["all"])[0]
faulthandler.dump_traceback_later(170, exit=True)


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
him = overlay.BrokermanOverlay(bridge, toast, demo=MODE == "demo")
toast.anchor_widget = him
him.lore = Shop(him, toast, bridge)
him.show()


def wait(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def note(words):
    print(f"::notice::{MODE}: {words}", flush=True)


def hear(words):
    him.hear(words)
    wait(0.5)


def check_lock():
    """Black paper with the same torn edge, and minimise and close on top of it."""
    if not him.is_expanded:
        him.toggle()
    wait(0.5)
    assert him.back_room.locked_for() > 0 and him.lock_screen.isVisible() and him.pill_btn.text().endswith("LOCKED"), "he is not locked"
    panel = him.panel
    locked = panel.grab().toImage()
    him.lock_screen.hide()
    paper = panel.grab().toImage()
    him.lock_screen.show()
    for button in him._way_out:
        button.raise_()
    scale, wide, tall = locked.devicePixelRatio(), locked.width(), locked.height()
    spots = [(x, y) for x in range(0, wide, 3) for y in range(0, tall, 3)]
    edge = sum(locked.pixelColor(x, y).alpha() != paper.pixelColor(x, y).alpha() for x, y in spots)
    clear = sum(locked.pixelColor(x, y).alpha() < 10 for x, y in spots)
    black = sum(locked.pixelColor(x, y).alpha() > 200 and locked.pixelColor(x, y).lightness() < 12 for x, y in spots)
    assert edge < len(spots) * 0.01 and clear and black > len(spots) * 0.6, f"the lock is not painted right: {edge}, {clear}, {black} of {len(spots)}"
    for button in him._way_out:
        assert button.isVisible() and panel.childAt(button.geometry().center()) is button, "a button is under the lock"
    note(f"lock: {black * 100 // len(spots)}% black, torn edge kept, {panel.width()} x {panel.height()}, scale {scale:g}, tab {him.pill_btn.text()!r}")


def check_silence():
    for ask in (him.show_matchup_card, him.show_fight_call, lambda: him.hear("what should i buy")):
        toast.hide()
        ask()
        wait(0.3)
        assert toast.title_label.text() == "LOCKED OUT" and not him.matchup_card.isVisible(), f"he still talks: {toast.title_label.text()}"
    note("every question gets: LOCKED OUT")


def start_again(mode):
    subprocess.run([sys.executable, __file__, str(APP.parent), mode], check=True, timeout=80)


wait(0.5)
if MODE == "restart":
    check_lock()
    check_silence()
    him._way_out[0].click()
    wait(0.3)
    assert not him.is_expanded and him.pill_btn.isVisible(), "minimise does not work on the lock"
    him.toggle()
    wait(0.3)
    left = []
    app.aboutToQuit.connect(lambda: left.append(True))
    overlay.QTimer.singleShot(200, him._way_out[1].click)
    overlay.QTimer.singleShot(5000, lambda: fail(AssertionError, "close does not work on the lock", None))
    app.exec()
    note(f"still locked after a restart, minimise and close work: {bool(left)}")
    os._exit(0)

if MODE == "demo":
    while not him.back_room.locked_for():
        hear("i'll kill you")
    check_lock()
    start = time.monotonic()
    while him.lock_screen.isVisible() and time.monotonic() - start < 40:
        wait(0.2)
    took = time.monotonic() - start
    assert 20 < took < 35 and not him.back_room.locked_for() and him.note_input.isEnabled(), f"the demo is still locked after {took:.0f} s"
    him.show_matchup_card()
    wait(0.3)
    assert him.matchup_card.isVisible(), "no card after the lock"
    note(f"open again after {took:.0f} s, and his card is back")
    os._exit(0)

bridge.game_state_changed.emit({"phase": "HIDEOUT", "mode": "", "match_id": "", "is_local": False, "hero": "Celeste", "started_at": 0})
wait(1)
for words, title, heat in (("i hate you", "HEAT 1 OF 6", 1), ("your dead", "HEAT 3 OF 6", 3), ("sorry", "HEAT 2 OF 6", 2)):
    hear(words)
    assert toast.isVisible() and toast.title_label.text() == title and him.back_room.heat() == heat, \
        f"{words!r}: title {toast.title_label.text()!r}, heat {him.back_room.heat()}"
    note(f"{words!r}: {toast.title_label.text()}")
hear("best coffee shop in new york")
name = him.back_room.manners._sent_to[0]
assert name and name.split()[-1] in " ".join(label.text() for label in toast.findChildren(overlay.QLabel)), f"no place on the card: {name!r}"
note(f"coffee: {name}")
hear("i'll kill you")
assert him.back_room.heat() == 4, f"heat {him.back_room.heat()}"
hear("i'll kill you")
assert him.back_room.heat() == 6 and toast.title_label.text() == "LOCKED OUT", f"heat {him.back_room.heat()}, {toast.title_label.text()}"
check_lock()
start_again("restart")
(APP / "broker_deals.json").unlink()  # he forgets the lock, for the tests after this one
(APP / "broker_stash.json").unlink(missing_ok=True)
start_again("demo")
os._exit(0)
