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

开发中。第一个阶段性正式版是 [v0.2.0](https://github.com/sairaisaika/MaaLCB/releases/tag/v0.2.0)。

[简体中文](README.md) | [English](README_en.md) | [工程 Wiki](docs/wiki/README.md) | [实机验收记录](docs/acceptance.md)

</div>

## 🧒 先用大白话说一遍

**它是什么？** 一个替你做《边狱公司》日常的小程序。你睡觉、上班的时候，它在模拟器里替你点。

**它会做什么？**

- 🪞 **自己打镜牢**：进本、走地图、打架、逛商店、领奖，一局接一局。
- 📅 **自己做日常**：经验本、纺锤本、把体力换成模块、领通行证奖励、领邮件。
- ⏰ **到点自己上线**：你定个时间，它每天自己开模拟器、开游戏、做完、关掉。
- 🔋 **体力快满了自己去换**：算好时间上线换成模块，不用你盯着。

**它怎么知道该点哪？** 它隔一会儿给游戏画面拍张照，读出上面的字，知道现在在哪个页面，再决定点什么。
认不出来的时候它会停下来告诉你原因，不会乱点。

**它不会做什么？**

- 不会花你的狂气（付费货币），也不会点「放弃奖励」。
- 不带任何游戏图片。游戏的图属于游戏公司，需要的识别图在你自己的电脑上准备：点一下就能取好大部分，剩下几张小图程序第一次在游戏里遇到时自己裁，不用你动手。
- 不上传你的任何数据。截图和日志只留在你自己的电脑上。

**现在好用吗？** 能用，还在长大。每日清单能整份自己跑完。镜牢一局大约 1 小时 50 分钟，其中大部分是游戏自己在放战斗动画。
偶尔会遇到它不认识的页面，这时它会停下并说明。

**怎么开始？** 三步：下载 → 在自己电脑上准备识别图 → 打开程序点「开始任务」。只想用日常那几项（体力、领奖、邮件）的话，不需要识别图，下载完就能用。详细步骤在下面的「食用指南」。


## 📖 使用须知

MaaLimbus 是基于图像识别的 Limbus Company（边狱公司）自动化工具，目前只面向 **Windows + MuMu 模拟器 + 英文游戏界面**的镜像迷宫（镜牢）。

- **还在开发，不是稳定版。** 一局镜牢目前还不能保证一次开始、不停机打完；程序在拿不准时会停下并说明原因，而不是继续乱点。当前进度见下面的「当前状态」。
- **仓库和发行包里不带任何游戏素材。** 游戏美术归其权利方所有。镜牢要用的识别图由你在自己的机器上提供，步骤见[本地游戏素材](docs/local-assets.md)；没有素材时任务会在发出任何输入之前停下，并说明缺哪一组。
- 遇到问题欢迎提 [Issue](https://github.com/sairaisaika/MaaLCB/issues)。反馈时附上应用版本、日志里的停止原因和已脱敏的截图；不要上传游戏素材或带账号信息的文件。

## ✨ 功能一览

- 🪞 **自动镜牢**：从大厅进本，依次处理星光增益、初始藏品、主题包、地图走点、战斗、事件、商店、楼层藏品，直到五层通关。
- ⚔️ **战斗**：使用游戏自带的胜率／伤害自动配卡并开战，自动开启倍速。
- 🛒 **商店**：按队伍体系购买藏品（包括该体系配方的材料），支持有限次数刷新和金币保留；每笔购买先记意图再点击，买完核对金币和货架。离店前合成游戏列为可合的配方（只合预测 100% 的配方，不许愿、不做随机合成；可在任务设置里关掉）。
- 🎁 **通关后领取奖励**：一个开关，领或不领；没打完就结束的局（输了）领不领是它下面单独的一项。领取会核对奖励页的报价，绝不点「放弃奖励」，也不改每周加成的开关。
- 🔁 **连续多局与队伍轮换**：一次开始可以打多局；可单队，也可按队列轮换。实机上打完一局、领奖、整理截图、再开下一局的衔接已多次走通，2026-12-03 一次任务里第一局领奖后不停顿地打完了第二局的五层；一次任务里从头到尾不停地连打三局还没有记录（那晚第三局因为模块不够领第二局的奖励没有开始）。
- 🗓️ **镜牢日程**（实机待验收）：选「哪几天打、每天几局」，当天打够后再点开始会直接结束。配合 MXU 自带的定时执行即可挂机托管。
- 👥 **镜牢队伍设置**：每支队伍两项。藏品体系直接勾选，可以勾一个、几个或全部，一个都不勾就让程序自由选；出战顺序推荐跟随游戏里排好的（程序把读到的顺序连同截图记下来，方便核对），也可以写出完整顺序。
- 🧾 **停了能接着跑**：商店、出战、领奖都是「先记账再操作」，中途停机或关掉游戏后，下次开始会从未完成的那一步接上。
- 📝 **看得懂的日志**：每一步写出认出了什么画面、做了什么；停机时写明原因。
- 📊 **运行数据**：每个任务结束记一行（各层用时、等待与重读次数、停机原因），`tools/run_report.py --history` 汇总趋势，不含账号和本机路径。
- 📅 **每日小任务**：经验本、纺锤本（各打一次最高等级，用存好的队伍，当天打过就直接结束）、体力兑换模块、领取奖励（通行证任务和 Battle Pass）、领取邮件，各是任务列表里单独的一项。经验本、纺锤本、体力兑换、通行证任务亮行和 Battle Pass 的领取、关闭游戏都已由定时触发在实机上跑通；邮箱每次都是空的，所以「领取邮件」只验证过打开和关闭，仍标着「试验中」。任务列表超过五行时会向上翻页再领（实机上还没遇到过）。
- 🔋 **体力看守**：像个闹钟，体力快满时自己上线换成模块，再定好下一次的时间；只换体力，不跑别的任务。设置一次就行，见下面「体力看守」。
- 🩹 **卡住时自己回主界面**：日常任务开始时如果游戏停在它认不出的页面（一局没打完的镜牢、被弹窗盖住的主界面），会重启一次游戏再做；遇到服务器维护或要求更新客户端的提示，会直接说明并结束，不乱点。
- 🧹 **自己整理截图**：读条和战斗动画这类等待画面的截图，运行中随用随收（每段等待只留第一张和最新一张）；镜牢一局结束时再整理一次旧截图。都是移到安装目录旁的归档并逐张留记录，不直接删除；归档按设置里的天数和大小清理。只有几步的小任务结束时不做整理。战斗动画期间程序只看不存（参考 MaaFramework 的 save_on_error 思路），认出页面才做带存证的读取。旧的运行日志超过 14 天也会移到归档；「设置 → 存储」里有两个勾选可以让截图和日志清得更勤。
- 🚧 **开发中**：日语界面和 Windows 客户端输入尚未验收（界面上标着「实验性」「未验收」）。经验本、纺锤本的「跳过战斗」和一天多次还没做；镜牢开局前不检查模块够不够领奖（不够时游戏会拒绝，程序按取消并说明，奖励留到下次领）。应用内自动更新还没有真实功能，入口已从界面拿掉，做好再放回来。

## 🚦 当前状态

如实说明，方便你判断要不要现在就用：

- 实机上已经走通过「五层通关 → 领奖 → 记账 → 自动开下一局」的完整链路，但中途停过多次，是修完再续跑打通的。
- 速度：最近一局实测 107.5 分钟（2026-12-03；此前是 110 到 136 分钟），其中约 80 分钟是战斗，大部分是游戏以最高速度播放的动画，程序压不动；战斗以外的步骤从 40 分钟压到了 26 分钟。原定「每层 10 分钟」单靠程序提速达不到。
- 每日托管（定时上线、体力兑换、经验本、纺锤本、领取奖励、领取邮件、关闭游戏）已在实机上由定时触发整份跑通。体力看守实机跑通过「游戏已开着时兑换并改好下次时间」。
- 还没在实机上出现过、只有单元测试的：一次任务连打三局不停；有邮件的邮箱；任务列表翻页；领奖当场遇到模块不足的提示；从 Sinners 编队页起步的镜牢任务。
- 日常任务开始时如果游戏停在它认不出的页面（比如一局没打完的镜牢里），会先重启一次游戏回到主界面再做；没打完的镜牢留在游戏服务器上，之后「自动镜牢」可以继续。
- 公开测试约 5,000 条，在不带游戏素材的干净环境里通过；需要本机素材或真实游戏画面的测试会带着原因跳过。
- 详细的验收范围和版本见[验收文档](docs/acceptance.md)，目标与进度见 [Wiki 第 9 章](docs/wiki/zh_cn/9-execution-plan.md#public-goal)。

## 🍽️ 食用指南

1. 下载[最新版](https://github.com/sairaisaika/MaaLCB/releases/latest)的桌面包 `MaaLimbus-win-x64-v…zip`，或按下面「开发者指南」自己构建。程序没有签名，Windows 可能弹出安全提示；用同一页的 `SHA256SUMS` 核对下载。
2. 准备识别图：在任务列表里勾「准备识别图（第一次用先跑这个）」点开始，程序会把 360 张里的 341 张取好并逐张校验，不到一分钟。剩下 19 张小图（返回箭头、勾选框、费用图标这类）不用你准备：程序第一次在游戏里遇到对应页面时，会从你自己的游戏画面里裁好存下，细节见[本地游戏素材](docs/local-assets.md)。只用体力兑换、领取奖励、领取邮件、体力看守的话，这一步可以跳过。
3. 打开 `MaaLimbus.exe`，在 MuMu 里打开 Limbus Company，在连接设置里选择对应设备和游戏语言。
4. 添加并勾选「自动镜牢」，核对队伍、轮换和「通关后领取奖励」，点「开始任务」。

设置项的含义见[任务设置](docs/task-settings.md)，连接与权限见[原生控制说明](docs/native-control.md)。

### ⏰ 每日托管（定时执行）

想让它每天自己上线把日常做完，用客户端自带的「定时」：

1. 任务列表按这个顺序勾选：启动模拟器 → 打开游戏 → 体力兑换模块 → 自动经验本 → 自动纺锤本 → 自动镜牢 → 领取奖励 → 领取邮件 → 关闭游戏。奖励放在几个本后面，一次领完。
2. **不要勾「结束进程」**：定时由客户端自己触发，客户端关了就不会再启动；它需要一直开着（可以最小化）。
3. 点任务列表右下角的「定时」→「添加定时策略」，选重复日期和开始时间（用的是本机时区，可以加多个时间）。到点后客户端按当前勾选的任务从头跑一遍。游戏每天韩国时间早上 6 点换日，把时间定在换日之后。
4. 镜牢不想每次都打，就在「自动镜牢」的选项里设「镜牢日程」（哪几天打、每天几局）：当天打够后，这个任务会直接结束，不碰游戏。经验本、纺锤本、体力兑换自己记账，当天做过也是直接结束。
5. 全局设置「任务失败后」决定某一项失败时后面的还做不做；托管时如果希望一项失败不影响领奖励，选「继续」。
6. 镜牢如果上次停在本里没打完，排在它前面的日常会先重启一次游戏回到主界面再做（没打完的那局留在游戏服务器上），之后「自动镜牢」接着打。镜牢每局领奖要花模块：每周加成用完后是 5 个；每周重置（周四维护）后加成恢复，游戏里开着加成时第一局会一次用掉三个加成、花 18 个模块。局数按自己的模块来定：模块不够时游戏会拒绝领奖，程序会按取消并说明，奖励留着下次领。

模拟器如果还给别的脚本用，注意错开时间：到点时这里会把 Limbus 切到前台。

### 🔋 体力看守（体力快满时自动上线兑换）

**一句话：** 它像一个闹钟。算好体力什么时候快满，到点自己上线把体力换成模块，再给自己定好下一次的闹钟。

**为什么要它：** 体力每 6 分钟回 1 点，十几个小时就满了，满了以后再回的都浪费。日常清单一天只换一次，接不住。

**设置一次就行，三步：**

1. 在客户端里新开一个实例（就是多开一个标签页），连同一台模拟器。
2. 这个实例里只勾「启动模拟器」和「体力看守」两项，别的都不勾。
3. 给它加一个定时，**名字里要有「体力」两个字**（比如就叫「体力看守」），时间随便填，打开它。

之后就不用管了：每次换完体力，程序都会把这个定时改到下一次快满的时间。上限 147 时，就是攒到 140 点（7 个模块）的那一刻，离满还有 42 分钟。

**到点时它先看一眼，再决定做什么：**

| 它看到的情况 | 它做什么 |
| --- | --- |
| 游戏已经开着（可能你正在玩） | 只换体力，游戏不关 |
| 模拟器停在桌面（或刚被「启动模拟器」打开） | 自己打开游戏 → 换体力 → 关掉游戏；选项「兑换后关闭模拟器」开着时，再把模拟器也关掉 |
| 别的任务清单正在跑（比如镜牢） | 什么都不碰，半小时后再来 |
| 模拟器里开着别的应用 | 什么都不碰，半小时后再来 |

**还要知道的几点：**

- 它只换体力。经验本、纺锤本、镜牢、领奖、邮件都不会跑，那是日常清单的事，两边各走各的。
- 日常清单里的「体力兑换」换完，也会顺手把看守的时间往后调；看守定时间时也会避开日常清单定时的前后几分钟，两边不会抢游戏。
- 定时是客户端在执行，**客户端要一直开着**。如果日常清单最后勾了「结束进程」，跑完会把客户端关掉，看守也就停了，下次打开客户端才接着走。
- 万一哪次没能改好时间也不要紧：定时每天都会重复，最晚第二天同一时间还会再来一次。

## 📦 这个仓库有什么、没有什么

| 有 | 没有 |
| --- | --- |
| 源码、Pipeline、语言资源、设计文档与中英文 Wiki | 游戏素材：图标、识别模板和游戏截图一张都不带 |
| OCR 模型（MaaCommonAssets，MIT；PaddleOCR，Apache-2.0） | 代码签名：桌面包没有签名 |
| 只用合成素材的公开测试、[示例配置](docs/examples/config/README.md)、依赖锁文件 | 任何人的账号配置、运行截图和运行记录 |

## 🛠️ 开发者指南

第一次参与请先读 [CONTRIBUTING.md](CONTRIBUTING.md)：怎么跑起来、东西在哪、哪些地方现在不好改。按问题找代码用 `tools/wiki_route.py`，更细的内容在[工程 Wiki](docs/wiki/README.md)。

需要 Windows 10/11 x64、Git 和 Python 3.11（CI 与锁文件使用的版本）。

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

验证安装：

```powershell
.venv\Scripts\python tools/check_wiki.py
```

```powershell
.venv\Scripts\python tools/run_tests.py -q
```

```powershell
.venv\Scripts\python tools/check_local_assets.py
```

- 第一条应以 `ok — 0 problem(s)` 结束。
- 第二条的退出码应为 0，全量约 10 分钟。需要本机文件或真实游戏画面的测试会逐条跳过，并写出缺的是哪个文件；跳过不算通过，只表示这台机器没有条件验证。
- 第三条在新 checkout 上退出码是 2，并列出缺少的素材组。这是预期结果，说明缺素材时会明确报告。

按问题找代码：

```powershell
.venv\Scripts\python tools/wiki_route.py "商店购买 收据"
```

构建 Python 源码包和 wheel：

```powershell
.venv\Scripts\python -m build --outdir build/python-package
```

Windows 桌面应用由 `tools/build_windows_package.py` 用你自己下载的 MXU 与 MaaFramework 归档组装，工具按 [Windows 开发包](docs/windows-package.md)里登记的哈希核对输入，不联网下载；发行包只取已提交的文件，带着游戏素材就拒绝导出。

| 路径 | 内容 |
| --- | --- |
| `src/maalimbus/` | 画面识别、任务决策、交易和运行状态 |
| `agent/` | MaaFramework Agent 入口及原生观察 |
| `assets/` | ProjectInterface、Pipeline、语言资源、OCR 模型和本地素材清单 |
| `desktop/mxu/` | MXU 桌面端适配 |
| `tools/`、`tests/` | 构建、诊断工具和公开回归测试 |
| `docs/` | 设计、验收和中英文工程 Wiki |

新建文件或处理存储之前，先看 Wiki 的[文件落点表](docs/wiki/README.md#file-placement)。

## 🙏 致谢

- [MaaFramework](https://github.com/MaaXYZ/MaaFramework)：识别与控制的核心框架。
- [MXU](https://github.com/MistEO/MXU)：桌面界面。
- [MaaCommonAssets](https://github.com/MaaXYZ/MaaCommonAssets) 与 [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR)：OCR 模型。
- [MaaEnd](https://github.com/MaaEnd/MaaEnd)、[M9A](https://github.com/MAA1999/M9A) 等 MAA 生态项目：托管方式与文档结构的参考。

## 📄 许可

项目按 [AGPL-3.0-or-later](LICENSE) 发布。依赖与数据来源的许可见 [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES/)。游戏素材归其权利方，不在本仓库内。本项目与游戏的开发商、发行商没有关联。
