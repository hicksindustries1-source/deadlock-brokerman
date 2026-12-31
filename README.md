# Deadlock Brokerman

A free companion overlay for Deadlock. The Broker spots who you're up against and tells you what to do in one short order. Sell him intel, take his jobs, bet on your own win, or hold a key and talk to him.

![His card for a lane against Haze and Lash](docs/card.webp)

## Run it

Windows 10 or 11, with [Python 3.12](https://www.python.org/downloads/release/python-31210/).

```
py -3.12 -m pip install -r packaging/pinned.txt
py -3.12 -c "import live_api as a; a.sync_hero_portraits(); a.sync_item_icons()"
py -3.12 overlay.py --demo
```

The second line fetches the hero and item pictures. The demo is a saved example match, so it works without the game. For a real match, add `-condebug` to Deadlock's launch options in Steam, play in borderless windowed, and start `overlay.py` without `--demo`.

To talk to him, run `py -3.12 setup_voice.py` once (about 85 MB). It gets the speech model from this repository's `voice-model` release, so it works for others once the repository is public.

Players don't need any of this: `py -3.12 packaging/build_zip.py . out` builds one zip with everything inside.

**His own words (optional).** With [Ollama](https://ollama.com) installed, run `ollama pull llama3.2:3b` once (about 2 GB). Between matches he then answers in his own words, on your PC. During matches the model is unloaded. Without Ollama he uses his written lines.

## What he can do

- **Your lane:** one order for each enemy, then the full play with counters, build and ability order.
- **Big fights:** how to take the Rift, Urn or Mid-Boss with these two teams.
- **Your builds:** he reads your recent games on the hero and names the next buy in your usual order, or a counter when strong players clearly buy one against this team.
- **Any item:** ask "Healbane or Metal Skin?" or "why?". This works offline.
- **Business:** sell him intel, take jobs, bet on your own win. His Souls are play money.
- **House rules:** switches for everything he does by himself.

## Keys

| Key | What it does |
|---|---|
| F9 | One order per lane enemy, and your next buy. Again: the full play. Hold: say who got you. |
| F6 | The next big fight. Again: the one after it. |
| F8 | Open or close his shop. The X closes him. |
| F10 | "The match starts now", if the timers have no clock. |
| N | Hold to talk to him, once voice is set up. |

## What he reads

The log file Deadlock writes with `-condebug`, your screen, and your microphone only while you hold the talk key. Speech becomes text on your PC. He doesn't touch the game's memory, doesn't change its files, and presses nothing for you.

He sends your Steam ID and hero to the public service deadlock-api.com to find your match, past games and published builds. The "Reads my past builds" switch in House rules stops the requests for past games and builds.

## Credits

Fan project. Not made, approved or supported by Valve. Deadlock, its heroes, items and pictures belong to Valve. Builds and counters come from match data on deadlock-api.com. Code, interface and the Brokerman's lines were made with AI help.

[GPL v3](LICENSE). [Third-party parts](packaging/files/THIRD-PARTY.txt). Fonts: Piedra and Laila, SIL Open Font License.
