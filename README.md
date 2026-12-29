<!-- markdownlint-disable MD033 MD041 -->
<p align="center">
  <img alt="LOGO" src="./assets/misc/Don-Quixote.png" width="256" height="256" />
</p>

<div align="center">

# MaaLimbus

<!-- markdownlint-disable-next-line MD036 -->
_✨ MAA 边狱公司小助手 ✨_

[![Pipeline](https://img.shields.io/badge/Pipeline-%23876f69?logo=paddypower&logoColor=%23FFFFFF)](https://github.com/MaaXYZ/MaaFramework)
[![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](https://github.com/sairaisaika/MaaLCB/tree/main/agent)
[![license](https://img.shields.io/github/license/sairaisaika/MaaLCB)](https://github.com/sairaisaika/MaaLCB/blob/main/LICENSE)
[![platform](https://img.shields.io/badge/platform-Windows-blueviolet)](https://github.com/sairaisaika/MaaLCB/releases)
[![tests](https://img.shields.io/github/actions/workflow/status/sairaisaika/MaaLCB/tests.yml?label=tests)](https://github.com/sairaisaika/MaaLCB/actions/workflows/tests.yml)
[![release](https://img.shields.io/github/v/release/sairaisaika/MaaLCB?include_prereleases&label=release)](https://github.com/sairaisaika/MaaLCB/releases)
[![stars](https://img.shields.io/github/stars/sairaisaika/MaaLCB?style=flat)](https://github.com/sairaisaika/MaaLCB/stargazers)
[![commit activity](https://img.shields.io/github/commit-activity/m/sairaisaika/MaaLCB)](https://github.com/sairaisaika/MaaLCB/commits/main)

Powered by [MaaFramework](https://github.com/MaaXYZ/MaaFramework) & [MXU](https://github.com/MistEO/MXU)

一款边狱公司（Limbus Company）小助手

基于图像识别，一键打镜牢、清日常！

绝赞开发中 🎉……[下载最新正式版](https://github.com/sairaisaika/MaaLCB/releases/latest)

[简体中文](README.md) | [English](README_en.md)

</div>

## 📖 使用须知

这是一个**正在快速迭代**的项目，可能会有一些小 BUG 出没 🐛。不过别担心：程序拿不准的时候会停下来告诉你原因，不会乱点。

- 目前支持 **Windows + MuMu 模拟器 + 英文游戏界面**。
- 不会花你的狂气（付费货币），也不会点「放弃奖励」。
- 安装包里不带任何游戏图片。第一次用先跑一次「准备识别图」，剩下的它自己会搞定。
- 截图和日志只留在你自己的电脑上，什么都不上传。

遇到问题？欢迎来提 [ISSUE](https://github.com/sairaisaika/MaaLCB/issues)！附上版本号和日志里的停止原因会帮大忙（截图记得遮住账号信息哦）。

> 💡 **现在到哪了**：镜牢一局大约 1 小时 50 分钟，大半是游戏自己在放战斗动画；每天的日常清单已经能整份自己跑完。
> 实机验证的记录见 [验收文档](docs/acceptance.md)，进度见 [Wiki 第 9 章](docs/wiki/zh_cn/9-execution-plan.md#public-goal)。

## 🍽️ 食用指南

1. **下载**：去 [Releases](https://github.com/sairaisaika/MaaLCB/releases/latest) 下载最新的 `MaaLCB-win-x64-v….zip`。
2. **解压**：右键 →「全部解压缩」，放进一个新的空文件夹，路径短一点，例如 `D:\MaaLCB`。不要在压缩包里直接双击运行。然后打开 `MaaLimbus.exe`。程序没有签名，Windows 可能弹个提示；想放心的话用同一页的 `SHA256SUMS` 核对一下。
3. **连上游戏**：打开 MuMu 和边狱公司，在程序的连接设置里选「Android · MuMu / ADB」，再选你的模拟器和游戏语言。
4. **第一次用**：勾上「准备识别图（第一次用先跑这个）」点开始，一分钟左右就好。只做体力、领奖、邮件这些小任务的话可以跳过。
5. 勾上想做的任务，点「开始任务」，完事 ✨

**更新到新版**：以后在程序里会自己检查、下载、安装，你的设置和识别图都会留着。万一更新到一半断电，文件夹里会有一个「更新没有完成-双击修复.cmd」，双击它就能恢复。

**从 v0.3.0 或更早的版本换过来**，要手动搬一次（旧版自己更新不了，而且少了点击模拟器用的文件，会出现「开始了但不点」）：

1. 关掉旧程序，把新版解压到**另一个**新文件夹，先不要打开。
2. 把旧文件夹里的 `config` 整个复制到新文件夹。这是你的设置和进度。
3. 把旧文件夹里的 `assets\resource\base\image` 也复制过去，就不用重新准备识别图。
4. 打开新版看一眼设置都在，再删旧文件夹。

想让它每天到点自己上线做日常，或者体力快满时自己去换模块？看这里 👉 [定时托管与体力看守](docs/settings/hosting.md)

## ✨ 功能一览

- 🪞 **自动镜牢**：从大厅进本到五层通关一条龙！选星光、挑主题包、走地图、打架、处理事件、逛商店，打完还能接着开下一局。地图上能走事件格（问号、头顶没有金币）就先走事件；事件选项按「能拿几件饰品、有多确定」打分，打一架拿两件饰品的也照选；读到对不上的结果会再看两次取多数，然后接着走，不会停下来。
- ⚔️ **自动战斗**：用游戏自带的胜率／伤害一键配卡，自动开倍速，战斗交给它就完事了。
- 🛒 **聪明逛店**：按队伍体系买藏品、凑配方材料，刷新有次数上限、金币可以留底；离店前顺手把 100% 成功的配方合掉（不想合可以关）。想优先买哪件，可以在「商店手动权重」里写「名字=权重」。认不出的饰品连看三次、有两次读到同一个名字，就按卡片上的体系徽记和等级记下来，以后照样打分。
- 🎁 **通关领奖**：领不领你说了算！领之前先核对报价，绝不点「放弃奖励」；模块不够就按取消，奖励留着下次领。
- 🔁 **连打多局 & 队伍轮换**：一次开始打好几局，单队或者多队轮换都行。
- 🗓️ **镜牢日程**：选好哪几天打、每天几局，打够了再点开始也不会多打。
- 👥 **队伍设置**：每队只要设两项：勾上藏品体系，定好出战顺序（推荐直接跟随游戏里排好的）。没设置过的队伍也能直接打：按游戏里排好的顺序上场。
- 🧾 **断点续跑**：买东西、出战、领奖都是先记账再动手，中途停了下次从没做完的那一步接着来。
- 📅 **日常一条龙**：经验本、纺锤本（打已解锁的最高级，可以设成一次连打 1–10 场）、体力换模块、领通行证奖励、领邮件（试验中），一个不落！
- ⏰ **定时托管**：配合客户端的定时，每天自己开模拟器、开游戏、做完、关掉，你只管睡觉 😴
- 🔋 **体力看守**：像个闹钟，体力快满时自己上线换成模块，再定好下一次的时间，一点都不浪费。
- 🖼️ **一键准备识别图**：点一下取好大部分识别图；剩下几张小图，程序第一次在游戏里遇到时自己裁好。
- 🩹 **卡住会自救**：停在认不出的页面会重启游戏，镜牢里还会回到同一局接着打，次数有上限；遇到维护或要求更新就说明并结束，不乱点。一个任务出错，不会连累后面的任务。
- 🧹 **自己清理，不占硬盘**：默认不为排查问题攒截图和日志，用完即清。只有在「设置 → 存储」里打开「开发模式」才会保留，而且最多 30 天、30 GB；关掉后下一个任务结束时自动清掉。
- 📝 **看得懂的日志**：平时只写发生了什么：哪场打完、商店买了什么、哪层通关。停下时用一句话说原因和你该做什么。想看每一步，把「任务日志」改成「每一步」。
- 🔄 **自己更新**：发现新版本，会在你关掉程序之后下载、核对、安装；装不上就恢复原来的版本。不想要可以关。

这一版不做：日语客户端、电脑版游戏窗口、经验本和纺锤本的「跳过战斗」、花钱的饰品搜索。

## 🛠️ 开发者指南

想参与开发或者深入了解项目？先看 👉 [参与开发（CONTRIBUTING）](CONTRIBUTING.md)：十分钟跑起来、东西在哪、哪些地方现在不好改。

按问题找代码用 `tools/wiki_route.py`，更细的内容都在 [工程 Wiki](docs/wiki/README.md)。仓库不带任何游戏素材，缺素材时会怎样见 [本地游戏素材](docs/setup/local-assets.md)。

## 💖 感谢贡献者

感谢所有为 MaaLimbus 添砖加瓦的朋友们！🎉

[![贡献者](https://contrib.rocks/image?repo=sairaisaika/MaaLCB&max=1000)](https://github.com/sairaisaika/MaaLCB/graphs/contributors)

## 🙏 致谢

- [MaaFramework](https://github.com/MaaXYZ/MaaFramework)：识别与控制的核心框架。
- [MXU](https://github.com/MistEO/MXU)：桌面界面。
- [MaaCommonAssets](https://github.com/MaaXYZ/MaaCommonAssets) 与 [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR)：OCR 模型。
- [MaaEnd](https://github.com/MaaEnd/MaaEnd)、[M9A](https://github.com/MAA1999/M9A) 等 MAA 生态项目：托管方式与文档结构的参考。

## 📄 许可

项目按 [AGPL-3.0-or-later](LICENSE) 发布。仓库里有源码、Pipeline、语言资源、OCR 模型（MaaCommonAssets，MIT；PaddleOCR，Apache-2.0）和只用合成素材的公开测试；没有游戏素材，也没有任何人的账号配置、运行截图和运行记录。桌面包没有代码签名。依赖与数据来源的许可见 [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES/)。游戏素材归其权利方，不在本仓库内。本项目与游戏的开发商、发行商没有关联。
