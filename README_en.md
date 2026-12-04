<!-- markdownlint-disable MD033 MD041 -->
<p align="center">
  <img alt="LOGO" src="./assets/misc/Don-Quixote.png" width="256" height="256" />
</p>

<div align="center">

# MaaLimbus

<!-- markdownlint-disable-next-line MD036 -->
_✨ MAA assistant for Limbus Company ✨_

[![Pipeline](https://img.shields.io/badge/Pipeline-%23876f69?logo=paddypower&logoColor=%23FFFFFF)](https://github.com/MaaXYZ/MaaFramework)
[![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](https://github.com/sairaisaika/MaaLCB/tree/main/agent)
[![license](https://img.shields.io/github/license/sairaisaika/MaaLCB)](https://github.com/sairaisaika/MaaLCB/blob/main/LICENSE)
[![platform](https://img.shields.io/badge/platform-Windows-blueviolet)](https://github.com/sairaisaika/MaaLCB/releases)
[![tests](https://img.shields.io/github/actions/workflow/status/sairaisaika/MaaLCB/tests.yml?label=tests)](https://github.com/sairaisaika/MaaLCB/actions/workflows/tests.yml)
[![release](https://img.shields.io/github/v/release/sairaisaika/MaaLCB?include_prereleases&label=release)](https://github.com/sairaisaika/MaaLCB/releases)
[![stars](https://img.shields.io/github/stars/sairaisaika/MaaLCB?style=flat)](https://github.com/sairaisaika/MaaLCB/stargazers)
[![commit activity](https://img.shields.io/github/commit-activity/m/sairaisaika/MaaLCB)](https://github.com/sairaisaika/MaaLCB/commits/main)

Powered by [MaaFramework](https://github.com/MaaXYZ/MaaFramework) & [MXU](https://github.com/MistEO/MXU)

In development. The first stage release is [v0.2.0](https://github.com/sairaisaika/MaaLCB/releases/tag/v0.2.0).

[简体中文](README.md) | [English](README_en.md) | [Engineering wiki](docs/wiki/README.md) | [Live acceptance records](docs/acceptance.md)

</div>

## 🧒 In plain words first

**What is it?** A small program that does your Limbus Company dailies for you. While you sleep or work, it presses the
buttons inside the emulator.

**What does it do?**

- 🪞 **Plays the Mirror Dungeon by itself**: enters, walks the map, fights, shops, claims the rewards, run after run.
- 📅 **Does the dailies by itself**: the EXP and Thread stages, Enkephalin into modules, pass rewards, mail.
- ⏰ **Goes online on time**: you pick a time; every day it starts the emulator and the game, does the list and closes them.
- 🔋 **Converts Enkephalin before it overflows**: it works out the time, goes online and converts, without you watching.

**How does it know where to press?** Every little while it takes a picture of the game, reads the words on it, works
out which page that is, and then decides what to press. When it cannot tell, it stops and says why. It does not guess.

**What will it not do?**

- It never spends your Lunacy (the paid currency) and never presses "Give Up Rewards".
- It ships no game pictures. The game's art belongs to its makers; the pictures it needs to recognise things are
  prepared on your own computer: most of them with one click, and the few small ones left are cut by the program
  itself the first time it meets them in your game.
- It uploads none of your data. Screenshots and logs stay on your computer.

**Is it good to use now?** It works, and it is still growing. The daily list runs whole by itself. One Mirror run takes
about 1 hour 50 minutes, most of it the game playing its own battle animations. Now and then it meets a page it does
not know; then it stops and tells you.

**How do I start?** Three steps: download → prepare the recognition pictures on your computer → open the program and
press Start. If you only want the dailies (Enkephalin, rewards, mail), no pictures are needed and it works right after
the download. The details are under "Getting started" below.


## 📖 Before you use it

MaaLimbus automates Limbus Company by reading the screen. Today it targets the Mirror Dungeon on **Windows + the MuMu emulator + the English game client**.

- **It is in development, not a stable release.** A Mirror Dungeon run is not yet guaranteed to finish from one Start without stopping; when the program is unsure it stops and says why instead of clicking on. See "Current status" below.
- **Neither the repository nor the release package contains game assets.** Game art belongs to its rights holder. You supply the recognition images on your own machine, as described in [local game assets](docs/local-assets.md); without them a task stops before sending any input and names the missing group.
- Problems are welcome as [issues](https://github.com/sairaisaika/MaaLCB/issues). Include the app version, the stop reason from the log and redacted screenshots; do not upload game assets or files with account information.

## ✨ Features

- 🪞 **Mirror Dungeon**: enters from the lobby and handles starlight graces, starting gifts, theme packs, map nodes, battles, events, the shop and floor gifts until five floors are cleared.
- ⚔️ **Battles**: uses the game's own win-rate or damage auto-assignment, starts the turn and switches on the speed toggle.
- 🛒 **Shop**: buys gifts for the team's systems (including the ingredients of those systems' recipes), with a bounded number of refreshes and a coin reserve; each purchase is recorded before the click and checked against coins and shelf afterwards. Before leaving, it fuses the recipes the game lists as available (only a recipe with a 100% forecast; no Wishmaking, no random fusion; it can be switched off in the task settings).
- 🎁 **Claiming rewards after a clear**: one switch, claim or not; whether a run that ended before the dungeon was cleared (lost) is claimed too is a separate item under it. A claim checks the offer on the reward page, never presses "Give Up Rewards" and never touches the weekly-bonus switches.
- 🔁 **Several runs and team rotation**: one Start can play several runs, with one team or a rotation queue. The hand-over from a claimed run to the next one has run live many times, and on 2026-12-03 one task claimed its first run and played the second through its five floors without a stop; three runs in one task with no stop have not been recorded yet (that night the third never started, because the modules did not cover the second run's claim).
- 🗓️ **Mirror schedule** (not yet accepted on a live run): choose which days to play and how many runs a day; once the day's runs are done another Start ends at once. With MXU's own scheduled execution this hosts the app unattended.
- 👥 **Mirror team settings**: two per team. Gift systems are ticked freely, one, several or all, and none at all lets the program choose freely; the deployment order best follows the order set in the game (the program records the order it read together with its screenshot, so you can check it), or it can be written out in full.
- 🧾 **Resumes where it stopped**: shop, deployment and payout record their intent before they act, so after a stop or a closed game the next Start continues from the unfinished step.
- 📝 **A log you can read**: every step names the page it recognised and what it did; a stop states its reason.
- 📊 **Run data**: one row per finished task (time per floor, waits and re-reads, stop reason); `tools/run_report.py --history` turns the rows into a trend, with no account or local path in them.
- 📅 **Small dailies**: the EXP and Thread Luxcavation stages (one clear each at the highest level with a saved team; a stage already cleared today ends at once), Enkephalin into modules, claim rewards (Pass Missions and the Battle Pass) and collect mail, each its own entry in the task list. All of them except mail have run live from a schedule; the mailbox was empty every time, so "collect mail" has only been seen opening and closing it and still carries its "trial" label. A mission list longer than five rows is dragged up and claimed again (not met live yet).
- 🔋 **Stamina watch**: an alarm clock that goes online when Enkephalin is nearly full, converts it into modules and sets its next time; it does nothing else. Set it up once, see "Stamina watch" below.
- 🩹 **Finds its way back**: a daily that starts on a page it does not know (an unfinished Mirror run, a notice over the main screen) restarts the game once and goes on; a notice of server maintenance or of a required client update ends the task with the game's own line and nothing pressed.
- 🧹 **Tidies its own screenshots**: frames of waiting pages (loaders, battle animations) are reclaimed while the task runs, and old frames are tidied again when a Mirror run ends. Everything is moved to an archive beside the installation with a record per frame, never deleted directly; the archive is trimmed by the days and size set in Settings. During battle animations the program looks without storing. Run logs older than 14 days move to the archive too; two switches under Settings → Storage make both tidy more often.
- 🚧 **In development**: the Japanese client and Windows-client input are not accepted yet (labelled "experimental" and "not accepted yet"). "Skip battle" and several clears a day for the Luxcavation stages are not done; the Mirror task does not check before a run whether the modules cover its claim (when they do not, the game refuses, the program cancels and says so, and the rewards wait for the next start). In-app updates have no real function yet; their entry was taken out of the interface.

## 🚦 Current status

Stated plainly, so you can decide whether to use it now:

- The whole chain "five floors cleared → rewards claimed → booked → next run started" has been completed on a live rig, but with several stops along the way that were fixed and resumed.
- Speed: the latest run took 107.5 minutes (2026-12-03; 110 to 136 before). About 80 of them are battles, most of that the game's own animation at its fastest setting, which the program cannot shorten; the steps outside battles went from 40 minutes to 26. The original target of 10 minutes a floor cannot be reached by program speed alone.
- Daily hosting (going online on a schedule, the module exchange, the EXP and Thread stages, claim rewards, collect mail, closing the game) has run whole on a live rig, started by the schedule. The stamina watch has run live for "the game is open: convert and set the next time".
- Not met live yet, unit tests only: three runs in one task with no stop; a mailbox with mail; dragging a mission list; meeting the missing-modules notice on the spot; a Mirror task started from the Sinners page.
- About 5,000 public tests pass in a clean environment without game assets; tests that need local assets or real game frames skip with a stated reason.
- Scope and versions of what was accepted are in the [acceptance records](docs/acceptance.md); goals and progress in [Wiki chapter 9](docs/wiki/en_us/9-execution-plan.md#public-goal).

## 🍽️ Getting started

1. Download the desktop package `MaaLimbus-win-x64-v…zip` of the [latest release](https://github.com/sairaisaika/MaaLCB/releases/latest), or build it yourself as in the developer guide below. The program is unsigned, so Windows may show a security prompt; check the download against the `SHA256SUMS` on the same page.
2. Prepare the recognition pictures: tick "Prepare recognition pictures (run this first)" in the task list and press Start; the program fetches and checks 341 of the 360 in under a minute. The other 19 small pictures (back arrows, tick boxes, the cost icon and the like) need nothing from you: the first time the program meets the page one is on, it cuts it from your own game and keeps it; details in [local game assets](docs/local-assets.md). If you only use the module exchange, claim rewards, collect mail and the stamina watch, you can skip this step.
3. Open `MaaLimbus.exe`, open Limbus Company in MuMu, and choose the device and game language in the connection settings.
4. Add and tick the Mirror task, check the team, the rotation and "Claim rewards after a clear", and press Start.

What each setting means: [task settings](docs/task-settings.md). Connection and permissions: [native control](docs/native-control.md).

### ⏰ Daily hosting (scheduled runs)

To have it go online every day and do the dailies by itself, use the client's own schedule:

1. Tick the task list in this order: launch emulator → open game → Enkephalin into modules → EXP stage → Thread stage → Mirror Dungeon → claim rewards → collect mail → close game. Rewards come after the stages, so one visit claims everything.
2. **Do not tick "end process"**: the schedule is triggered by the client itself, and a client that has exited never starts again; it has to stay open (minimised is fine).
3. Press "Schedule" at the bottom right of the task list → "add a schedule policy", choose the days and the start time (local time zone; several times are possible). At that time the client runs the ticked tasks from the top. The game's day changes at 06:00 Korean time.
4. If the Mirror Dungeon should not be played every time, set "Mirror schedule" in its options (which days, how many runs a day): once the day's runs are done the task ends at once without touching the game. The EXP stage, the Thread stage and the module exchange keep their own books and also end at once when already done that day.
5. The global setting "after a task fails" decides whether the rest of the list still runs; for hosting, choose "continue" if one failure should not keep the rewards from being claimed.
6. If a Mirror run was left unfinished, the dailies before it in the list restart the game once to get back to the main screen (the run stays on the game's server) and the Mirror task picks it up afterwards. A claim costs modules: 5 once the weekly bonuses are used up; after the weekly reset (Thursday's maintenance) the bonuses are back, and with them switched on in the game the first claim spends all three and costs 18. Choose the number of runs by your modules: when they do not cover a claim the game refuses it, the program cancels and says so, and the rewards wait for the next start.

If other scripts use the same emulator, keep their times apart: at the scheduled time this brings Limbus to the front.

### 🔋 Stamina watch (go online when Enkephalin is nearly full)

**In one sentence:** it is an alarm clock. It works out when Enkephalin will be nearly full, goes online at that time, converts it into modules and sets its own next alarm.

**Why:** Enkephalin comes back at one point every six minutes and fills up in under fifteen hours; whatever comes back after that is lost. The daily list converts once a day, which is not enough.

**Set it up once, in three steps:**

1. Open a new instance in the client (one more tab), connected to the same emulator.
2. In that instance tick only "launch emulator" and "Stamina watch", nothing else.
3. Give it one schedule **whose name contains "stamina"** (or "体力"), for example "Stamina watch", any time, and switch it on.

After that there is nothing to do: each time it converts, the program moves that schedule to the next time the bar is nearly full. With a limit of 147 that is the moment it reaches 140 (seven modules), 42 minutes before it would be full.

**When the time comes it looks first, then acts:**

| What it sees | What it does |
| --- | --- |
| The game is already open (you may be playing) | Converts only; leaves the game open |
| The emulator shows its home screen (or "launch emulator" just started it) | Starts the game → converts → closes the game; with "close the emulator afterwards" on, the emulator too |
| Another task list is running (a Mirror run, say) | Touches nothing; comes back in half an hour |
| Another app is open on the emulator | Touches nothing; comes back in half an hour |

**Good to know:**

- It only converts Enkephalin. The EXP and Thread stages, the Mirror, rewards and mail are the daily list's work; the two run separately.
- The daily list's "Enkephalin into modules" also moves the watch's time when it converts, and the watch keeps a few minutes away from the daily list's own time, so the two never fight over the game.
- The schedule is run by the client, so **keep the client open**. If the daily list ends with "end process", the client closes when it is done and the watch stops until you open the client again.
- If a time could not be moved once, no harm done: the schedule repeats every day, so it comes back at the same time the next day at the latest.

## 📦 What this repository has and does not have

| Has | Does not have |
| --- | --- |
| Source, Pipeline, language resources, design documents and a bilingual Wiki | Game assets: no icon, recognition template or game screenshot |
| OCR models (MaaCommonAssets, MIT; PaddleOCR, Apache-2.0) | Code signing: the desktop package is unsigned |
| Public tests on synthetic material, an [example configuration](docs/examples/config/README.md), a dependency lock file | Anyone's account configuration, run screenshots or run records |

## 🛠️ Developer guide

New to the code? Read [CONTRIBUTING.md](CONTRIBUTING.md) first: how to get it running, where things live, and what is hard to change today. Find code by question with `tools/wiki_route.py`; details are in the [engineering wiki](docs/wiki/README.md).

You need Windows 10/11 x64, Git and Python 3.11 (the version CI and the lock file use).

```powershell
git clone https://github.com/sairaisaika/MaaLCB.git
```

```powershell
cd MaaLCB
```

```powershell
py -3.11 -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install -c requirements-lock.txt -e ".[dev]"
```

Verify the installation:

```powershell
.venv\Scripts\python tools/check_wiki.py
```

```powershell
.venv\Scripts\python tools/run_tests.py -q
```

```powershell
.venv\Scripts\python tools/check_local_assets.py
```

- The first should end with `ok — 0 problem(s)`.
- The second should exit with 0; the whole suite takes about 10 minutes. Tests that need local files or real game frames skip one by one and name the missing file; a skip is not a pass, it only means this machine cannot verify it.
- The third exits with 2 on a new checkout and lists the missing asset groups. That is the expected result: missing assets are reported explicitly.

Find code by question:

```powershell
.venv\Scripts\python tools/wiki_route.py "shop purchase receipt"
```

Build the Python source package and wheel:

```powershell
.venv\Scripts\python -m build --outdir build/python-package
```

The Windows desktop application is assembled by `tools/build_windows_package.py` from MXU and MaaFramework archives you download yourself; the tool checks its inputs against the hashes recorded in [Windows package](docs/windows-package.md) and downloads nothing. A release package takes committed files only and refuses to export when game assets are present.

| Path | Contents |
| --- | --- |
| `src/maalimbus/` | Screen reading, task decisions, transactions and run state |
| `agent/` | The MaaFramework Agent entry and native observation |
| `assets/` | ProjectInterface, Pipeline, language resources, OCR models and the local asset manifest |
| `desktop/mxu/` | MXU desktop adaptation |
| `tools/`, `tests/` | Build and diagnostic tools, public regression tests |
| `docs/` | Design, acceptance and the bilingual engineering Wiki |

Before creating a file or handling storage, read the Wiki's [file placement table](docs/wiki/README.md#file-placement).

## 🙏 Acknowledgements

- [MaaFramework](https://github.com/MaaXYZ/MaaFramework): the recognition and control framework.
- [MXU](https://github.com/MistEO/MXU): the desktop GUI.
- [MaaCommonAssets](https://github.com/MaaXYZ/MaaCommonAssets) and [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR): the OCR models.
- [MaaEnd](https://github.com/MaaEnd/MaaEnd), [M9A](https://github.com/MAA1999/M9A) and other MAA ecosystem projects: references for hosting and for this page's structure.

## 📄 License

Released under [AGPL-3.0-or-later](LICENSE). Licences of dependencies and data sources are in [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES/). Game assets belong to their rights holder and are not in this repository. This project is not affiliated with the game's developer or publisher.
