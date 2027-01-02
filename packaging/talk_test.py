"""
Run with the zip's own Python on Windows, after engine_test.py: a talk with him and his real language model.
Written answers come at once, his own words are short and in time, and he stays kind for a while after bad news, at Heat 5 too.
"""
import faulthandler
import os
import sys
import time
from pathlib import Path

APP = Path(sys.argv[1]).resolve() / "app"
faulthandler.dump_traceback_later(420, exit=True)


def fail(kind, error, _tb):
    print(f"::error::{kind.__name__}: {error}", flush=True)
    os._exit(1)


sys.excepthook = fail
os.chdir(APP)
sys.path.insert(0, str(APP))
import live_api  # first, it limits the cores
import overlay
from broker_engine import ENGINE
from broker_lore import Shop

for poller in ("start_game_state_poller", "start_live_match_poller", "start_team_reader", "start_item_scanner_poller"):
    setattr(overlay.BrokermanOverlay, poller, lambda self: None)  # there is no game here to look at
app = overlay.QApplication([])
bridge, toast = overlay.OverlayBridge(), overlay.LoreToast()
him = overlay.BrokermanOverlay(bridge, toast, demo=False)
toast.anchor_widget = him
him.lore = Shop(him, toast, bridge)
him.show()


def wait(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def be(hero):
    bridge.game_state_changed.emit({"phase": "HIDEOUT", "mode": "", "match_id": "", "is_local": False, "hero": hero, "started_at": 0})
    wait(6)  # he reads ahead


def say(words):
    start = time.monotonic()
    him.hear(words)
    while him._thinking and time.monotonic() - start < 60:
        wait(0.05)
    took = time.monotonic() - start
    wait(0.2)
    title, said = toast.title_label.text(), toast.body_label.text()
    print(f"{took:5.1f} s  {title}: {words!r} -> {said}", flush=True)
    return took, title, said


him.tongue.look()
wait(1)
him.back_room._pay(heat=-9)
talk, own = [], []
for hero in ("Apollo", "Haze", "Rem"):
    be(hero)
    took, _, said = say("hello")
    assert took < 0.5 and said in him.back_room.manners._heroes[hero]["hello"], f"{hero} is greeted with: {said}"
    for words in ("what are you up to tonight", "i found a wallet on the street", "do you ever sleep"):
        took, _, said = say(words)
        own.append(took)
        talk.append(f"{hero}, {words!r}: {said} ({took:.1f} s)")
        assert said and len(said.split()) <= 30, f"too long: {said}"
took, _, said = say("will i get banned for using you")
assert took < 0.5 and "approved" in said, f"about bans: {said}"
took, _, said = say("how many planets are there")
assert "eight" in said.lower() or "8" in said, f"planets: {said}"
# A whole match later he still knows what he was told, and it is in a small file.
say("my parrot is called Biscuit")
for i in range(70):
    him.tongue.remember(f"that was fight number {i} in this lane", "Count your fingers.")
him.tongue.rest()  # as after a pause: he starts again and reads the last lines ahead
him.get_ready_to_talk()
ready_by = time.monotonic() + 90
while (not ENGINE.running() or ENGINE._talking.locked()) and time.monotonic() < ready_by:
    wait(1)
took, _, said = say("what's my parrot's name")
assert "biscuit" in said.lower(), f"forgot the parrot: {said}"
talk.append(f"70 lines later: {said} ({took:.1f} s)")
took, _, said = say("is he a good parrot")
talk.append(f"and then: {said} ({took:.1f} s)")
him.tongue.talks.save()
size = (APP / "broker_talks.json").stat().st_size
assert 0 < size <= 64 * 1024, f"his memory takes {size} bytes"
talk.append(f"his memory takes {size} bytes")
him.back_room._pay(heat=5)
_, title, said = say("my dog died")
assert title != "HOSTILE", f"hostile about a dead dog: {said}"
assert "sorry" in said.lower(), f"no kind word about a dead dog: {said}"
talk.append(f"Heat 5, 'my dog died': {said}")
_, title, said = say("his name was max")
assert title != "HOSTILE", f"hostile right after bad news: {said}"
talk.append(f"then 'his name was max': {said}")
him.tongue.close()
own.sort()
for at in range(0, len(talk), 4):
    print("::notice::talk: " + " | ".join(talk[at:at + 4]), flush=True)
print(f"::notice::talk: {len(own)} own answers, middle {own[len(own) // 2]:.1f} s, slowest {own[-1]:.1f} s", flush=True)
os._exit(0)
