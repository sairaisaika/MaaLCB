# 参与开发 / Contributing

中文在前，English below.

这份文档写给第一次打开仓库的人。它只讲三件事：怎么跑起来、东西在哪、哪些地方现在不好改。
更细的内容在[工程 Wiki](docs/wiki/README.md)，按问题查位置用 `python tools/wiki_route.py "你的问题"`。

## 一、十分钟跑起来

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

先跑一小组，几秒钟，确认环境没问题：

```powershell
.venv\Scripts\python tools/run_tests.py -q tests/test_global_settings.py
```

再做三项检查：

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
- 第二条是全量，10 到 20 分钟，退出码应为 0。没有本机游戏素材和运行证据时，会有几百个测试带着原因逐条跳过，这是预期的：仓库不带任何游戏素材（见 [本地素材](docs/setup/local-assets.md)）。跳过不算通过，只表示这台机器没有条件验证。
- 第三条在新 checkout 上退出码是 2，并列出缺少的素材组。这是预期结果，说明缺素材时会明确报告。

跑测试一律用 `tools/run_tests.py`，它返回 pytest 自己的退出码；不要把 pytest 接到管道后面再判断成败。

两点容易踩的坑：

- 本机正在用安装版跑任务时，一批测试会以 `another_controller_owns_game` 失败（它们和真实任务抢同一把控制器锁）。等任务停了再跑全量。
- 提交前跑 `python tools/check_public_tree.py`。它拒绝本机路径、账号与设备标识、游戏素材和二进制。测试里需要「一个本机路径」当样例时写成 `Z:/someone/...`，不要写成真实用户目录的形状。

按问题找代码：

```powershell
.venv\Scripts\python tools/wiki_route.py "商店购买 收据"
```

构建 Python 源码包和 wheel：

```powershell
.venv\Scripts\python -m build --outdir build/python-package
```

Windows 桌面应用由 `tools/build_windows_package.py` 用你自己下载的 MXU 与 MaaFramework 归档组装，工具按 [Windows 开发包](docs/setup/windows-package.md)里登记的哈希核对输入，不联网下载；发行包只取已提交的文件，带着游戏素材就拒绝导出。

## 二、东西在哪

程序分两个进程：界面是未修改的 MXU（读 `assets/interface.json`），它启动 Python 写的 Agent（`agent/`），Agent 通过 MaaFramework 截图和点击。一次任务是一个「看 → 想 → 做」的循环：

| 环节 | 位置 | 说明 |
| --- | --- | --- |
| 看：截图与文字识别 | `agent/recognition.py`（`observe`、`analyze`） | 把一帧变成一条记录：文字、框、页面 |
| 看：这是哪个页面 | `src/maalimbus/screen/vision.py`（`classify`）、`src/maalimbus/screen/pages.py` | `pages.py` 是页面登记表：每个页面归谁、能做什么、允许的后继 |
| 想：这一步该点什么 | `src/maalimbus/mirror/window.py`（`plan_step`、`STEP_ROWS`） | 纯函数，不碰设备；简单页面只是 `STEP_ROWS` 里的一行 |
| 做：循环与事务 | `src/maalimbus/mirror/runner.py`（`MirrorRunner.step`）、`mirror/steps/` | 发出点击、核对后继、记账；商店、出战、领奖各有一个「先记意图再点」的事务模块 |
| 设置怎么到程序里 | `assets/interface.json` 的选项 → `assets/resource/base/pipeline/mirror.json` 里同名节点的 `attach` → Agent 用 `context.get_node_data` 读 | 新增一个设置要同时改这两个文件和三种语言的 `assets/i18n/*.json` |

常见问题的入口：

| 想改什么 | 从哪里看起 |
| --- | --- |
| 商店买什么 | `mirror/steps/shop.py` → `gifts/gift_plan.py` 的 `shop_wanted`、`shop/shop_priority.py`、`shop/shop_learning.py` |
| 出战顺序 | `mirror/steps/team.py`、`deployment_transaction.prepare`、`team_vision`、`global_settings.parse_order` |
| 通关领奖 | `reward_task.execute`、`paid_reward_action.prepare`、`reward_receipt_audit.verify` |
| 队伍设置、镜牢日程、自动领奖 | `global_settings.py`、`mirror_schedule.py`、`reward_task_budget.py` |
| 运行数据与界面日志 | `run_history.py`、`run_report.py`、`page_names.py` |
| 截图占用与回收 | `capture_retention.py`（`settle`） |

**游戏新增一个页面时要改的地方：** `vision.py`（`classify` 认出它）、`pages.py`（登记）、`page_names.py`（给它一个玩家看得懂的名字）、`window.py`（`STEP_ROWS` 加一行，或在 `_plan_step` 里写规则）、`assets/resource/<语言>/locale.json`（它的文字）、以及对应测试。`tests/test_pages.py` 会指出漏登记的表。

## 三、规矩和还不好改的地方

- 函数最长 100 行，`src/maalimbus/` 根下不放模块；`tests/test_repository_layout.py` 会指出是哪一个。
- `MirrorRunner.step` 是一张顺序表，每行一个阶段。阶段都写在 `src/maalimbus/mirror/steps/`，一步里共用的数据放在 `tick` 里。改某一页，就开那一页的文件（[按内容找文件](docs/wiki/zh_cn/2.2-modules.md)）。
- 测试里要换掉主循环的某个函数，用 `tests/patching.py` 的 `patch_loop`：主循环分成多个文件，只换 `runner` 里的那份不够。
- 有些测试直接读源码文本，用 `maalimbus.mirror.whole_source` 把阶段放回原处再读。
- 还不好改的：大多数函数没有类型标注，没有配置格式化工具，一部分旧模块一行写多条语句，很多注释在讲某次运行的经过。

现在的计划和进度在[这份计划](docs/specs/readable-repository.md)。**新代码请按近期的小模块来写**：`mirror/mirror_schedule.py`、`report/run_history.py`、`settings/global_settings.py`。开头说清这个模块保证什么，报错时指出错的是哪个输入，测试测行为而不是源码文本。

## 四、提交

- 一个提交做一件事；说明里写清楚改了什么、为什么，以及**哪些没有验证**。
- 测试通过后才提交。改了行为就改 Wiki 对应的章节（中英两份）和 `docs/wiki/routes.json`；新模块必须有路由（`tests/test_wiki_route_coverage.py` 会检查）。
- 不要提交游戏素材、截图、账号或设备信息。

---

# Contributing (English)

This page is for someone opening the repository for the first time. It covers how to get it running, where things live, and what is hard to change today. Details are in the [engineering Wiki](docs/wiki/README.md); find code by question with `python tools/wiki_route.py "your question"`.

## 1. Running in ten minutes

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

A small group first, a few seconds, to see that the environment works:

```powershell
.venv\Scripts\python tools/run_tests.py -q tests/test_global_settings.py
```

Then three checks:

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
- The second is the whole suite, 10 to 20 minutes, and should exit with 0. Without local game assets and run evidence, some hundreds of tests skip one by one with a stated reason; that is expected, because the repository ships no game assets (see [local assets](docs/setup/local-assets.md)). A skip is not a pass, it only means this machine cannot verify it.
- The third exits with 2 on a new checkout and lists the missing asset groups. That is the expected result: missing assets are reported explicitly.

Always run tests through `tools/run_tests.py`, which returns pytest's own exit code.

Two things to know:

- While the installed app is running a task on the same machine, a group of tests fails with `another_controller_owns_game`: they compete with the real task for one controller lock. Run the full suite when no task is running.
- Run `python tools/check_public_tree.py` before committing. It rejects local paths, account and device identifiers, game assets and binaries. When a test needs "some local path" as sample data, write `Z:/someone/...`, not the shape of a real user folder.

Find code by question:

```powershell
.venv\Scripts\python tools/wiki_route.py "shop purchase receipt"
```

Build the Python source package and wheel:

```powershell
.venv\Scripts\python -m build --outdir build/python-package
```

The Windows desktop application is assembled by `tools/build_windows_package.py` from MXU and MaaFramework archives you download yourself; the tool checks its inputs against the hashes recorded in [Windows package](docs/setup/windows-package.md) and downloads nothing. A release package takes committed files only and refuses to export when game assets are present.

## 2. Where things live

There are two processes: the GUI is an unmodified MXU reading `assets/interface.json`; it starts the Python Agent (`agent/`), which captures and clicks through MaaFramework. A task is an observe, plan, act loop:

| Stage | Where | Notes |
| --- | --- | --- |
| Observe: capture and OCR | `agent/recognition.py` (`observe`, `analyze`) | Turns a frame into a record: texts, boxes, page |
| Observe: which page is this | `src/maalimbus/screen/vision.py` (`classify`), `src/maalimbus/screen/pages.py` | `pages.py` is the page registry: owner, allowed actions, expected successors |
| Plan: what to click | `src/maalimbus/mirror/window.py` (`plan_step`, `STEP_ROWS`) | Pure functions, no device; a simple page is one row of `STEP_ROWS` |
| Act: the loop and its transactions | `src/maalimbus/mirror/runner.py` (`MirrorRunner.step`), `mirror/steps/` | Sends input, checks the successor, books results; shop, deployment and payout each have a "record the intent, then click" transaction module |
| How a setting reaches the program | an option in `assets/interface.json` → the `attach` of the node of the same name in `assets/resource/base/pipeline/mirror.json` → read by the Agent with `context.get_node_data` | A new setting changes both files and the three `assets/i18n/*.json` |

Entry points for common questions:

| To change | Start reading at |
| --- | --- |
| What the shop buys | `mirror/steps/shop.py` → `shop_wanted` in `gifts/gift_plan.py`, `shop/shop_priority.py`, `shop/shop_learning.py` |
| Deployment order | `mirror/steps/team.py`, `deployment_transaction.prepare`, `team_vision`, `global_settings.parse_order` |
| Claiming rewards | `reward_task.execute`, `paid_reward_action.prepare`, `reward_receipt_audit.verify` |
| Team settings, Mirror schedule, automatic claim | `global_settings.py`, `mirror_schedule.py`, `reward_task_budget.py` |
| Run data and the task log | `run_history.py`, `run_report.py`, `page_names.py` |
| Screenshot storage | `capture_retention.py` (`settle`) |

**When the game adds a page, change:** `vision.py` (`classify` recognises it), `pages.py` (register it), `page_names.py` (a player-facing name), `window.py` (a row in `STEP_ROWS` or a rule in `_plan_step`), `assets/resource/<language>/locale.json` (its texts) and the tests. `tests/test_pages.py` names a registry table you forgot.

## 3. House rules, and what is still hard to change

- A function has at most 100 lines and `src/maalimbus/` itself holds no module; `tests/test_repository_layout.py` names the offender.
- `MirrorRunner.step` is the order of one step, one line per phase. The phases live in `src/maalimbus/mirror/steps/`, and what they share within a step is on `tick`. To change a page, open that page's file ([files by content](docs/wiki/en_us/2.2-modules.md)).
- To replace a function of the loop in a test, use `patch_loop` from `tests/patching.py`: the loop is spread over several files, and replacing the name in `runner` alone is not enough.
- Some tests read source text; `maalimbus.mirror.whole_source` puts the phases back in place for them.
- Still hard: most functions have no type annotations, no formatter is configured, some older modules put several statements on a line, and many comments narrate a past run.

The current plan and its progress are in [this plan](docs/specs/readable-repository.md) (Chinese). **Write new code like the recent small modules**: `mirror/mirror_schedule.py`, `report/run_history.py`, `settings/global_settings.py`. A docstring that states what the module guarantees, errors that name the bad input, and tests of behaviour rather than of source text.

## 4. Commits

- One change per commit; say what changed, why, and **what was not verified**.
- Commit only when tests pass. A behaviour change updates the matching Wiki section (both languages) and `docs/wiki/routes.json`; a new module must have a route (`tests/test_wiki_route_coverage.py` checks).
- Never commit game assets, screenshots, or account or device information.
