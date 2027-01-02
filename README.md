<img src="docs/logo.svg" width="128" alt="">

# Deadlock Brokerman

A free companion overlay for Deadlock. The Broker spots who you're up against and tells you what to do in one short order. Sell him intel, take his jobs, bet on your own win, or hold a key and talk to him.

![His card for a lane against Haze and Lash](docs/card.webp)

## Play with him

[Download him for Windows 10 or 11](https://github.com/hicksindustries1-source/deadlock-brokerman/releases/latest/download/Deadlock-Brokerman-Setup.exe), open the file, press Install, then Start. Everything he needs is inside. Windows may warn that it doesn't know the app, because it isn't signed: "More info", then "Run anyway". There is also [a zip](https://github.com/hicksindustries1-source/deadlock-brokerman/releases/latest/download/Deadlock-Brokerman-Windows.zip) that installs nothing.

![His window, with Start in the middle](docs/start.webp)

"Change settings" shows every piece he uses:

![The settings](docs/setup.webp)

- **Deadlock's game log** (needed): `-condebug` in the game's Steam launch options.
- **Pictures** (needed): download by themselves.
- **His own words** (optional): a small language model that runs on your PC, about 2 GB, fetched after you say yes. No account, nothing goes online. If you already have Ollama with `llama3.2:3b`, he uses that copy. It runs on the processor and leaves the graphics card to the game. During a match it uses at most two processor threads, but you can still lose frames while he thinks. It takes about 2.3 GB of memory, also during a match, and doesn't start with less than 3 GB free. His calls and timers never wait for it. To keep it out of matches, switch off "Own replies in a match" in House rules. Without it he keeps to written lines.
- **Talking to him** (optional): a quick microphone test. The speech part is in the download. From the source it is about 85 MB more, from this repository's `speech-model` branch.

Play in borderless windowed. "Try the demo" shows a saved example match, without the game.

## Run it from the source

With [Python 3.12](https://www.python.org/downloads/release/python-31210/):

```
setup.bat
run_brokerman.bat
```

`setup.bat` installs the Python packages into this folder, `run_brokerman.bat` starts him. `py -3.12 packaging/build_zip.py . out` builds the download, with Python, the packages and the speech model inside. It needs MinGW's gcc for the small program in `packaging/program`. The code is in `app`.

## What he can do

- **Your lane:** one order for each enemy, then the full play with counters, build and ability order.
- **Big fights:** how to take the Rift, Urn or Mid-Boss with these two teams.
- **Your builds:** he reads your recent games on the hero and names the next buy in your usual order, or a counter when strong players clearly buy one against this team.
- **His clock:** he reads the match clock on your screen, so his calls wait through a pause.
- **What you're doing:** tell him "going to farm", "pushing yellow" or "I'm low" and he gives you an order at once.
- **Anything else:** ask him whatever you like, not only about the match. Try "what's the word in New York". His gossip retells headlines from the game's own newspaper.
- **Straight questions:** ask if he records you, what he sees on your screen, or whether you can get banned. He gives the same plain answer at every Heat below 6. After bad news from real life he stays kind for a while, even when he was angry.
- **Any item:** ask "Healbane or Metal Skin?" or "why?". This works offline.
- **Business:** sell him intel, take jobs, bet on your own win. His Souls are play money.
- **Seasons:** snow and lights in winter, blossoms in spring, a block party in summer, falling leaves in autumn. It follows your PC's date and time zone. The Season button in House rules picks one or turns it off. Nothing falls during a match.
- **His eyes:** they show where you stand with him. Heat makes him suspicious, then angry. Good intel warms him up.
- **He boops.** One soft bubble sound per word when he speaks, a rising one when you get paid, a falling one when you take a strike. In a match it is a single short boop. The slider "His boops" in House rules sets the volume, and all the way left turns it off. The sound is made in code; no game audio is used.
- **Heat moves with how you treat him.** Be rude and he gets short, then hostile, and at Heat 6 he locks you out. See [His temper](#his-temper).
- **He knows places.** Ask him for a coffee shop, a bar or a bed in New York and he names one. The places are made up for this app and are not in the game.
- **House rules:** switches for everything he does by himself, also for the moving paper and eyes.

## His temper

Heat runs from 0 to 6, and it changes the Brokerman himself.

| Heat | How he sees you | What you get |
| --- | --- | --- |
| 0 to 1 | Best friend | Full, honest advice, and a second trick when you report an enemy |
| 2 to 3 | Regular | Honest advice, a little shorter |
| 4 | Customer | The order and nothing else, higher prices, no tips on enemies unless you ask |
| 5 | Enemy | No deals, insults, and about half of his advice is a lie. The card says HOSTILE |
| 6 | Locked out | Nothing works until the time is over |

- Teasing gets a warning, then 1 to 2 Heat. Insults add 1. Threats, theft and swearing at him add 2 to 3. Slurs add 3.
- The lock lasts 1 hour, then 3, 12, 24 and 72 hours for each new lock within a week. Slurs start two steps up. A line he only heard through the microphone never locks for more than 1 hour.
- To cool him down, say sorry, sell him good intel, put Souls on the counter, finish a match, or behave for five minutes.
- The heart next to the Heat is what there is between you two: bad blood, thin ice, good company, family. It outlives the Heat and never reaches zero.
- In the demo the lock lasts 30 seconds.
- Locked out by accident? Close the app and delete `app\broker_deals.json`. That also resets your bond, his memory of your rivals and any open bet.

## Ranked

Off at first. Switch on "Ranked hero swaps" under House rules. This part is new and has not been tried in a real Ranked match yet, so check what he says. Then open **Ranked** in the panel to see which heroes you have unlocked for Ranked and which to queue with.

- He counts your points from your public match history: 2 for a Standard win, 1 for a loss, 30 to unlock. That history can miss games. If a face is wrong, click it and he remembers.
- In the waiting area he reads the portraits at the top of the screen, crosses out every taken hero and tells you once whether to swap. He only names heroes you have unlocked. When your hero is fine, he says so or stays quiet.
- He looks for the faded enemy portraits that Ranked shows before the match. He can't see enemy swaps, and neither can you.
- Ask him "should I swap?", "should I switch to Haze?" or "who should I queue with?" at any time.
- His numbers come from about 24 days of public ranked matches. They are averages, not a promise.
- At Heat 5 he won't help you pick.
- Your history is only read while "Reads my past builds" is on too.

## His shelf

Off at first. Switch on "His shelf and Soul limits" under House rules for a slower game with Souls. His tips stay the same either way.

- Your purse holds only so many Souls, and news and jobs pay less. Trust and spending raise your rank, and a safe holds more. What you already have stays yours.
- **Contracts:** one a match. Quiet, Loud or Greedy. He checks the public match history afterwards.
- **Shelf:** a paper for every hero, hats and things for the shop. Each one helps a little.
- **Cursed:** four deals that can hurt you, and four other ones every Monday, out of sixteen. He names the price before you sign. The first match you leave during a deal does not count against you, once a week. Each deal you beat is done until the week is over. While one runs, or while you owe him, the switch stays on.
- **In Ranked** every cursed deal sleeps, and his contracts only pay when your team wins. Losing costs you nothing. If he can't tell whether a match was Ranked, these rules count too. Not yet tried in a real Ranked match.
- Souls are play money. To start over, close him and delete `app\broker_goods.json`.

## When Deadlock changes

His builds, counters and Ranked numbers come from matches in December 2026. He looks at the public item list every few days. From the next start he uses today's prices and leaves out items the shop no longer sells. A new hero or item has no advice until an update, and he says so or stays quiet. When the match service is down, he keeps working from his own notes and your screen.

## Keys

| Key | What it does |
|---|---|
| F9 | One order per lane enemy, and your next buy. Again: the full play. Hold: say who got you. |
| F6 | The next big fight. Again: the one after it. |
| F8 | Open or close his shop. The X closes him. |
| F10 | "The match starts now", if the timers have no clock. |
| F11 | Skip the item he just named. Hold: you already have it. Either way he names the next one. |
| N | Hold to talk to him, once you switched it on in the setup window. |

You can also say or type "skip it" or "I already have it", or use the two buttons by "Next" in his panel. He takes your word for what you own, but he only pays for an item he has seen on your screen.

## What he reads

The log file Deadlock writes with `-condebug`, your screen, and your microphone only while you hold the talk key, plus a moment after so your last word isn't cut off. Speech becomes text on your PC. What you two talk about is kept in one small file on your PC (`app/broker_talks.json`), and "Remembers our old talks" in House rules switches that off. He doesn't touch the game's memory, doesn't change its files, and presses nothing for you.

He sends your Steam ID and hero to the public service deadlock-api.com to find your match, past games and published builds. The "Reads my past builds" switch in House rules stops the requests for past games and builds. While it is on, "Ranked hero swaps", if you switched that on, also counts your unlock points from those past games.

## Help

Questions, bugs and ideas: [the Discord server](https://discord.gg/caRtw6j7mM). If you share `overlay_errors.log` there, remember that it contains your folder paths.

He is also on [YouTube](https://www.youtube.com/@DeadlockBrokerman), [TikTok](https://www.tiktok.com/@dlthebrokerman), [X](https://x.com/DLTheBrokerman) and [Bluesky](https://bsky.app/profile/deadlockbrokerman.bsky.social).

## Credits

Fan project. Not made, approved or supported by Valve. Deadlock, its heroes, items and pictures belong to Valve. Builds and counters come from match data on deadlock-api.com. Code, interface and the Brokerman's lines were made with AI help.

[GPL v3](LICENSE). [Third-party parts](packaging/files/THIRD-PARTY.txt). Fonts: Piedra and Laila, SIL Open Font License.

Built with Llama. Llama 3.2 is licensed under the Llama 3.2 Community License, Copyright © Meta Platforms, Inc. All Rights Reserved. The program that runs it is [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT). Their licenses are in [packaging/licenses](packaging/licenses).
