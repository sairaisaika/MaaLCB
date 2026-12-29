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

A little helper for Limbus Company

Image recognition that plays the Mirror Dungeon and clears your dailies at one press!

Under active development 🎉… [download the latest stable release](https://github.com/sairaisaika/MaaLCB/releases/latest)

[简体中文](README.md) | [English](README_en.md)

</div>

## 📖 Before you use it

This project is **moving fast**, so a small bug may turn up now and then 🐛. No need to worry: when the program is unsure, it stops and tells you why instead of clicking at random.

- It supports **Windows + the MuMu emulator + the English game client** for now.
- It never spends your Lunacy (the paid currency) and never presses "Give Up Rewards".
- The package ships no game pictures. The first time, run "Prepare recognition pictures" once; it takes care of the rest.
- Screenshots and logs stay on your own computer; nothing is uploaded.

Something wrong? [Issues](https://github.com/sairaisaika/MaaLCB/issues) are welcome! The app version and the stop reason from the log help a lot (cover account details in screenshots).

> 💡 **Where it stands**: one Mirror Dungeon run takes about 1 hour 50 minutes, most of it the game playing its own battle animations; the daily list already runs whole by itself.
> Live verification is recorded in the [acceptance records](docs/acceptance.md); progress in [Wiki chapter 9](docs/wiki/en_us/9-execution-plan.md#public-goal).

## 🍽️ Getting started

1. **Download** the latest `MaaLCB-win-x64-v….zip` from [Releases](https://github.com/sairaisaika/MaaLCB/releases/latest).
2. **Unpack**: right-click → "Extract All" into a new empty folder with a short path, for example `D:\MaaLCB`. Do not run it from inside the zip. Then open `MaaLimbus.exe`. The program is unsigned, so Windows may show a prompt; check the download against the `SHA256SUMS` on the same page if you like.
3. **Connect the game**: open MuMu and Limbus Company, choose "Android · MuMu / ADB" in the connection settings, then your emulator and the game language.
4. **The first time**: tick "Prepare recognition pictures (run this first)" and press Start; it is done in about a minute. If you only use the small dailies (Enkephalin, rewards, mail) you can skip it.
5. Tick the tasks you want, press "Start", done ✨

**Updating**: from now on the program checks, downloads and installs new versions itself; your settings and pictures stay. If the power goes out halfway, the folder holds a file named 更新没有完成-双击修复.cmd: double-click it and the old version comes back.

**Coming from v0.3.0 or older** you move by hand once (the old version cannot install this one, and it lacks the files that press buttons in the emulator, so it "starts but never clicks"):

1. Close the old program and unpack the new one into **another** new folder. Do not open it yet.
2. Copy the whole `config` folder from the old folder into the new one. These are your settings and progress.
3. Copy `assets\resource\base\image` as well, and the pictures need no preparing again.
4. Open the new version, see that your settings are there, then delete the old folder.

Want it to go online by itself every day, or to convert Enkephalin whenever it is nearly full? See 👉 [Scheduled hosting and the stamina watch](docs/settings/hosting.md#english)

## ✨ Features

- 🪞 **Mirror Dungeon**: from the lobby to five floors cleared in one go! Graces, theme packs, the map, battles, events and the shop, then straight on to the next run. On the map it takes an event node (a question mark with no coin badge) when one is reachable. Event options are scored by how many gifts they give and how sure they are, so a fight for two gifts is taken; a reading that does not fit is read twice more, the majority is taken, and the run goes on instead of stopping.
- ⚔️ **Battles**: one-press card assignment by the game's own win rate or damage, speed switched on; leave the fighting to it.
- 🛒 **Smart shopping**: buys gifts for the team's systems and the ingredients of their recipes, with capped refreshes and a coin reserve; before leaving it fuses the recipes that are 100% certain (can be switched off). To put a gift first, write "name=weight" under "Shop manual weights". A gift it cannot recognise is read three times; if two reads agree, it is remembered under the system badge and tier printed on its card and scored like any other.
- 🎁 **Claiming after a clear**: your call whether to claim! The offer is checked first and "Give Up Rewards" is never pressed; with too few modules it cancels and the rewards wait for later.
- 🔁 **Several runs & team rotation**: several runs from one Start, with one team or a rotation.
- 🗓️ **Mirror schedule**: pick the days and the runs per day; once they are done, another Start plays no more.
- 👥 **Team settings**: just two per team: tick the gift systems and set the deployment order (best: follow the order set in the game). A team you never set up can play too: it deploys in the order set in the game.
- 🧾 **Resumes where it stopped**: shopping, deployment and claiming are booked before they act, so after a stop the next Start picks up the unfinished step.
- 📅 **Dailies in one go**: the EXP and Thread stages (the highest level unlocked, 1–10 fights in a row if you like), Enkephalin into modules, pass rewards and mail (experimental), nothing missed!
- ⏰ **Scheduled hosting**: with the client's schedule it starts the emulator and the game every day, does the list and closes them; you just sleep 😴
- 🔋 **Stamina watch**: an alarm clock that goes online when Enkephalin is nearly full, converts it into modules and sets its next time; nothing goes to waste.
- 🖼️ **Recognition pictures at one press**: one task fetches most of them; the few small ones left are cut by the program the first time it meets them in your game.
- 🩹 **Finds its way back**: on a page it does not know it restarts the game, and inside a Mirror Dungeon it goes back into the same run, a limited number of times; on a maintenance or update notice it says so and stops, pressing nothing. One failed task does not take the next ones with it.
- 🧹 **Cleans up after itself**: by default nothing is kept for troubleshooting; screenshots and logs are cleared once used. Only "Developer mode" (Settings → Storage) keeps them, for 30 days and 30 GB at most, and turning it off clears them at the end of the next task.
- 📝 **A log you can read**: it says what happened: which fight ended, what the shop bought, which floor was cleared. A stop gives its reason and what you can do in one sentence. For every single step, set "Task log" to "Every step".
- 🔄 **Updates itself**: a new version is downloaded, checked and installed after you close the program; if that fails, the old version comes back. It can be switched off.

Not in this version: the Japanese client, the PC game window, "Skip Battle" for the EXP and Thread stages, paid gift search.

## 🛠️ Developer guide

Want to contribute or look under the hood? Start here 👉 [Contributing](CONTRIBUTING.md): running it in ten minutes, where things live, and what is hard to change today.

Find code by question with `tools/wiki_route.py`; the details are in the [engineering Wiki](docs/wiki/README.md). The repository ships no game assets; what happens without them is in [local game assets](docs/setup/local-assets.md).

## 💖 Contributors

Thanks to everyone who helped build MaaLimbus! 🎉

[![Contributors](https://contrib.rocks/image?repo=sairaisaika/MaaLCB&max=1000)](https://github.com/sairaisaika/MaaLCB/graphs/contributors)

## 🙏 Acknowledgements

- [MaaFramework](https://github.com/MaaXYZ/MaaFramework): the recognition and control framework.
- [MXU](https://github.com/MistEO/MXU): the desktop GUI.
- [MaaCommonAssets](https://github.com/MaaXYZ/MaaCommonAssets) and [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR): the OCR models.
- [MaaEnd](https://github.com/MaaEnd/MaaEnd), [M9A](https://github.com/MAA1999/M9A) and other MAA ecosystem projects: references for hosting and for this page's structure.

## 📄 License

Released under [AGPL-3.0-or-later](LICENSE). The repository holds source, pipelines, language resources, OCR models (MaaCommonAssets, MIT; PaddleOCR, Apache-2.0) and public tests built on synthetic material; it holds no game asset and nobody's account settings, screenshots or run records. The desktop package is not code-signed. Licences of dependencies and data sources are in [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES/). Game assets belong to their rights holder and are not in this repository. This project is not affiliated with the game's developer or publisher.
