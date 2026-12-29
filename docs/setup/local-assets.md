# 本地游戏素材 / Local game assets

[English below](#english)

这个仓库不带任何游戏画面：没有图标、识别模板，也没有游戏截图。游戏美术归其权利方所有，
本项目无法确认可以再分发，所以这些文件不进 Git、不进发行包，也不进 CI。镜牢自动化
需要的 360 张位图由你在自己的机器上提供。

没有素材时仍然可以安装、跑公开测试、构建源码包；镜牢任务会在发出任何输入之前停下，
并说明缺哪一组。程序不上传任何东西，也不会用占位图冒充。

**一句话版：** 第一次用，先在任务列表里跑一次「准备识别图」，然后就可以开镜牢了。
360 张里 341 张由那个任务取好；剩下 19 张小图不用你管，程序第一次在游戏里遇到对应页面时自己裁好存下。

## 先看缺什么

```powershell
python tools/check_local_assets.py
```

退出码 0 表示七组都齐全，2 表示至少一组缺文件或内容不对。输出里另有一行说镜牢现在能不能开始：
只要 `gifts`、`themes`、`battle` 三组齐了就能，其余四组由程序自己裁。清单在
[`assets/resource/base/local-assets.json`](../../assets/resource/base/local-assets.json)，
每一行记着用途、参考位图的 SHA-256 和像素尺寸。

| 组 | 数量 | 用在哪里 | 怎么提供 |
| --- | --- | --- | --- |
| `gifts` | 332 | 饰品选择、奖励与商店页的饰品图标识别 | 从你自己克隆的 Lix 参考仓复制 |
| `themes` | 5 | 主题包页的固定小图标 | 同上 |
| `battle` | 4 | 战斗界面的胜率与技能属性小图标 | 同上 |
| `navigation` | 10 | 队伍、人格详情、教程与星光页的返回箭头和勾选框 | 程序遇到时自己裁（其中 2 张用不到） |
| `reward` | 4 | 领奖页的付费 Claim 费用读取 | 程序遇到时自己裁 |
| `event` | 4 | 事件页判定概率字样 | 同上 |
| `map` | 1 | 楼层地图节点下方的徽记 | 没有也能开始；有它时地图读得更全，目前只能手工裁 |

## 最省事的办法：在程序里点一下

任务列表里有一项「准备识别图（第一次用先跑这个）」。勾上它点开始，程序会在你自己的电脑上，
从 Lix 仓库的固定版本把 341 张图逐张取下来：每张都核对校验和与尺寸，对不上的不写入，已经有的不重取。
实测全部取完不到一分钟。它需要联网，不操作游戏，不上传任何东西。没有界面时也可以用命令行：

```powershell
agent\MaaLimbusAgent.exe --fetch-lix-assets
```

取完之后七组里的 `gifts`、`themes`、`battle` 三组就齐了，镜牢可以开始。剩下四组一共 19 张小图不用你准备，
见下面第二节。**体力兑换、领取奖励、领取邮件、体力看守不需要任何识别图**，装好就能用。

这一步是程序替你去那个项目的仓库取文件，本项目仍然不分发其中任何一张。这些图能不能使用和保存，
由你按那个项目的许可和游戏权利方的条款自行判断；不想让程序联网取，就用下面的手动办法。

## 一、来自 Lix 参考仓的 341 张

这些是 [LixAssistantLimbusCompany](https://github.com/HSLix/LixAssistantLimbusCompany)
在提交 `431b432e22f0b0da08b95d7c478fa213be20b3e8` 上的原文件。由你自己克隆到被 Git 忽略的
`sources/upstream/`，本项目的工具不会替你克隆：

```powershell
git clone https://github.com/HSLix/LixAssistantLimbusCompany sources/upstream/LixAssistantLimbusCompany
```

```powershell
git -C sources/upstream/LixAssistantLimbusCompany checkout 431b432e22f0b0da08b95d7c478fa213be20b3e8
```

```powershell
python tools/data/import_lix_assets.py
```

每个文件先按清单里的 SHA-256 核对再写入；版本不对或文件被改过会被拒绝并点名。目录文件
（`gift-catalog.json` 等）不会被改写。这些图是否可以使用和保存，由你按该仓的许可和游戏
权利方的条款自行判断。

## 二、从你自己的游戏画面裁的 19 张

这些是游戏页面上的小块界面元素：一个货币图标、一个勾选框、一个返回箭头、一行字样。

**程序自己裁 16 张。** 每张都出现在一个只靠文字就能认出来的页面的固定位置上。程序读到那个页面、
发现这张图还没有，就从当时的画面里把那一小块裁下来存到你电脑上的
`assets/resource/base/image/` 下，任务日志里会说一句裁了哪几张。它只在 1920×1080 的画面上裁；
裁之前会看一眼那一块像不像该有的样子（勾选框里有没有勾、箭头是不是箭头、字样是什么颜色），不像就不存，
等下一次。存之前还会按读图时的比例在同一帧上把它找回来一次，找不回就不存。已经有的图永远不覆盖，
所以你手工裁的图始终优先。

| 图 | 在哪个页面裁 | 用存下来的真实画面核对过吗 |
| --- | --- | --- |
| 领奖费用图标和减号（4 张） | 镜牢领奖框，费用一位数和两位数各一套 | 13 张领奖框全部裁对；全新安装演练里同一帧读出的费用与原记录一致；一位数那套 2026-12-03 实机裁过并读对报价 |
| 事件判定概率字样（4 张） | 事件判定页，按字样颜色分档 | 12 张判定页上裁出的字样与同名手裁图相似度 0.80–0.95；2026-12-03 实机四张都裁过（0.81–0.97） |
| 主题包卡片顶上的夹子（1 张） | 主题包选择页，卡片停稳之后 | 19 张主题包页上读出的卡片与手裁图完全相同；2026-12-03 实机裁过（0.924） |
| 星光确认框的「已勾选」（1 张） | 星光加护确认框，转换框被勾上时 | 实机裁过（2026-12-03）：游戏重画过这个框，和旧手裁图不像，但读勾选状态正确 |
| 人格列表的两个筛选框（2 张） | 人格列表，「只看已有」勾上而「全部」没勾时 | 没有存下来的画面，未核对 |
| 教学卡片的返回箭头和翻页箭头（2 张） | 教学卡片 | 实机裁过（2026-12-03）：与手裁图一致（1.000） |
| 人格详情和编队库的返回箭头（2 张） | 人格详情、编队库 | 没有存下来的画面，未核对 |

「未核对」的 4 张只有规则和用画出来的图做的测试；它们裁得对不对，要等实机遇到那些页面才知道。
裁错的后果是那个页面上的返回键或勾选框认不出来、任务在那里停下并说明原因；删掉那张图，程序下次会重裁。

**另外 3 张任务开始前不要求。** 两张「未勾选」的星光转换框确实用不到：判断是否勾选只看「已勾选」那张
和框里有没有笔画。地图节点徽记不一样：没有它地图也能读，但它是有用的。抽查 21 张存下来的地图画面，
有 6 张认出了徽记，这 6 张上有它时程序能点的位置更多（21 张合计 321 处对 306 处），其余 15 张读法完全一样。
没有它一局能不能照样走完五层，还没有试过；程序目前也不会自己裁它，想要的话按下面的手工办法裁。

想自己裁也可以，下面是手工办法。清单里记了像素尺寸；其中 10 张还记了在 1920×1080 截图上
的裁切矩形（星光转换框那两个矩形是 2026-10 的旧版面，现在的框在 x 1080–1115、y 520–559），可以直接裁：

```powershell
python tools/data/import_local_templates.py --frame 你的截图.png --template image/navigation/tutorial-back.png
```

另外 9 张（`event` 的 4 张、`map` 的 1 张，以及 `navigation` 里的
`star-convert-unchecked-current`、`team-library-back`、`theme-card-clip`、`tutorial_next`）
当初没有留下裁切矩形。需要你按清单里的尺寸手工裁好，再交给工具做尺寸检查和重新编码：

```powershell
python tools/data/import_local_templates.py --bitmap 你裁好的图.png --template image/event/odds_high.png
```

工具写出的文件是重新编码的，不带原图的元数据。自己裁的图内容必然和参考位图不同，
`check_local_assets.py` 只核对尺寸，并把它们计为「own captures」。裁切位置是否正确，
只有实机运行才能证明。

## 三、桌面端队伍编辑器的 22 张头像

只在自己构建 MXU 桌面端时需要。队伍编辑器显示 12 张罪人头像和 10 张星光卡，它们同样来自
上面的 Lix 参考仓。备好参考仓之后运行：

```powershell
python tools/data/export_team_editor_artwork.py
```

它会在本机生成被 Git 忽略的 `desktop/mxu/teamArtwork.ts`。没有这个文件时，
`tools/patch_mxu_client.py` 会停下并说明原因，不会用空白图代替。

## 测试与发行包

- 公开测试不依赖这些素材。需要真实游戏画面的测试用 `needs_local` 标记声明所需文件，
  缺的时候逐条跳过并写出文件名，不算通过。
- 这些路径在 `.gitignore` 里逐条列出，但忽略规则不是隐私边界：不要把游戏素材、
  截图或带账号信息的文件放进提交、Issue、PR 或发行包。
- 发行包只从已提交的文件构建，导出前还会检查包目录，带着游戏素材就拒绝导出，
  见 [Windows 开发包](windows-package.md)。本机用 `tools/make_local_app.py` 组装的应用会带上
  你导入的素材，只供本机使用，不要分发。
- 打包后的应用用 `MaaLimbusAgent.exe --local-assets-check` 查看缺哪几组，输出里的 `mirror_ready`
  说镜牢现在能不能开始、`cut_on_first_sight` 是还有几张等程序自己裁；素材放在应用目录的
  `assets/resource/base/image/` 下，可以在源码 checkout 里导入后整目录复制过去。

<a id="english"></a>

## English

This repository carries no game imagery: no icons, no recognition templates and no
screenshots. The game's artwork belongs to its rights holder and this project cannot
establish that it may be redistributed, so those files stay out of Git, out of release
packages and out of CI. The 360 bitmaps that Mirror Dungeon automation matches against
are supplied by you, on your own machine.

Without them you can still install the project, run the public tests and build the
source package. A Mirror Dungeon task stops before it sends any input and names the
missing group. The program uploads nothing and never substitutes a placeholder for a
missing bitmap.

**In one sentence:** the first time, run the task "Prepare recognition pictures" once;
after that the Mirror Dungeon can start. That task fetches 341 of the 360. The other 19
small pictures need nothing from you: the program cuts each one from your own game the
first time it meets the page it is on.

### See what is missing

```powershell
python tools/check_local_assets.py
```

Exit status 0 means all seven groups are complete; 2 means at least one group has a
missing or invalid file. One more line says whether the Mirror Dungeon can start now: it
can as soon as `gifts`, `themes` and `battle` are complete, the other four groups being
cut by the program. The manifest is
[`assets/resource/base/local-assets.json`](../../assets/resource/base/local-assets.json):
each row records the purpose, the reference bitmap's SHA-256 and its pixel size.

| Group | Files | Used for | How to supply |
| --- | --- | --- | --- |
| `gifts` | 332 | gift icon identification on gift choice, reward and shop pages | copy from your own clone of the Lix reference project |
| `themes` | 5 | fixed glyphs of the theme pack page | same |
| `battle` | 4 | win-rate and skill-type glyphs of the battle HUD | same |
| `navigation` | 10 | back arrows and checkbox states on team, identity, tutorial and star pages | cut by the program when met (2 of them are not needed) |
| `reward` | 4 | reading the paid Claim cost on the run reward page | cut by the program when met |
| `event` | 4 | skill-check odds captions on event pages | same |
| `map` | 1 | the badge under each floor map node | a task starts without it; the map is read more fully with it, and for now it can only be cut by hand |

### The easy way: one task in the program

The task list has an entry "Prepare recognition pictures (run this first)". Tick it and press Start: on your own
computer the program fetches the 341 files one by one from the Lix repository at the pinned version. Each file is
checked against its recorded checksum and size; a file that differs is not written, and a file already in place is not
fetched again. A full fetch took under a minute when measured. It needs the network, does not touch the game and
uploads nothing. Without the interface, the same from a command line:

```powershell
agent\MaaLimbusAgent.exe --fetch-lix-assets
```

After it, the groups `gifts`, `themes` and `battle` are complete and the Mirror Dungeon can start. The other four
groups, 19 small pictures in all, need nothing from you (section 2 below). **The module exchange, claim rewards,
collect mail and the stamina watch need no pictures at all** and work as installed.

In this step the program goes to that project's repository for you; this project still distributes none of the
files. Whether they may be used and kept is yours to judge by that project's licence and the game's terms; if you
would rather not have the program fetch them, use the manual way below.

### 1. The 341 files from the Lix reference project

They are unmodified files of
[LixAssistantLimbusCompany](https://github.com/HSLix/LixAssistantLimbusCompany) at commit
`431b432e22f0b0da08b95d7c478fa213be20b3e8`. Clone it yourself into the git-ignored
`sources/upstream/` directory (the three commands above); this project's tools never
clone for you. `python tools/data/import_lix_assets.py` checks every file against the
recorded SHA-256 before writing it, refuses and names a file from another revision, and
does not rewrite the catalogs. Whether you may use and keep these images is yours to
judge under that project's licence and the game rights holder's terms.

### 2. The 19 pictures cut from your own game

They are small interface elements of game pages: a currency icon, a tick box, a back
arrow, a caption.

**The program cuts 16 of them by itself.** Each one shows at a fixed place on a page that
can be told from its text alone. When the program reads that page and the picture is
still missing, it cuts that piece from the frame it is looking at and saves it on your
computer under `assets/resource/base/image/`; the task log says which ones. It cuts only
from a 1920×1080 frame, and only when the piece looks like what it should be (a tick box
with a tick in it, an arrow that is an arrow, a caption of the right colour); otherwise it
waits for the next time. Before writing, it also finds the piece again on the same frame,
scaled the way its reader will scale it, and keeps it only when that works. A picture
that is already there is never replaced, so one you cut by hand always stands.

| Picture | Cut on | Checked against stored real frames? |
| --- | --- | --- |
| reward cost icon and minus sign (4) | the Mirror reward dialog, one set for a one-digit cost and one for two digits | cut right on 13 of 13 dialogs; in a fresh-installation rehearsal the cost read on that same frame equals the stored reading; the one-digit set was cut in the live game on 2026-12-03 and read the offer right |
| event odds captions (4) | the event check page, tier told by the caption's colour | captions cut on 12 check pages are 0.80–0.95 alike to the hand-cut picture of the same name; all four cut in the live game on 2026-12-03 (0.81–0.97) |
| the clip on top of a theme card (1) | the theme pack page, once the cards have settled | the cards read on 19 theme pages are the same as with the hand-cut picture; cut in the live game on 2026-12-03 (0.924) |
| the ticked conversion box (1) | the grace confirmation, when the box is ticked | cut in the live game (2026-12-03): the game redrew the box, so it is unlike the old hand-cut picture, and the state is read right with it |
| the two inventory filter boxes (2) | the identity inventory with "owned" ticked and "all" not | no stored frame: not checked |
| the tutorial card's back arrow and page arrow (2) | tutorial card | cut in the live game (2026-12-03): the same as the hand-cut pictures (1.000) |
| the back arrows of identity details and the team library (2) | identity details, team library | no stored frame: not checked |

The 4 "not checked" pictures have their rules and tests on drawn images only; whether
they are cut right will show when the game meets those pages. A wrong cut means the back
arrow or box on that page is not recognised and the task stops there and says why;
delete the file and the program cuts it again next time.

**Three more are not asked for before a task.** The two "unticked" pictures of the
starlight conversion box really are unused: whether it is ticked is decided from the
"ticked" picture and the stroke inside the box. The map's node badge is different: the
map is read without it, but it is of use. On 21 sampled stored map frames it was
recognised on 6, and on those the program has more places to press with it than without
(321 against 306 over the 21); the other 15 read exactly the same. Whether a run walks
all five floors as well without it has not been tried, and the program does not cut it
yet; if you want it, cut it the manual way below.

You can still cut them yourself; the manual way follows. The manifest records each pixel
size; for 10 of them it also records the rectangle on a 1920×1080 screenshot (the two
rectangles of the conversion box are the layout of 2026-10; today the box is at
x 1080–1115, y 520–559), so
`tools/data/import_local_templates.py --frame SHOT.png --template <manifest path>` cuts them
directly. The other 9 (the four `event` files, the `map` file, and
`star-convert-unchecked-current`, `team-library-back`, `theme-card-clip` and
`tutorial_next` under `navigation`) have no recorded rectangle: cut them by hand at the
listed size and pass `--bitmap CROP.png --template <manifest path>`.

The output is re-encoded and carries none of the source file's metadata. Your own crops
necessarily differ from the reference bitmaps, so `check_local_assets.py` checks only
their size and counts them as own captures. Only a live run proves a crop is right.

### 3. The 22 portraits of the desktop team editor

Needed only when you build the MXU desktop client yourself. The team editor shows 12
sinner portraits and 10 star cards, which also come from the Lix reference project. With
the reference checkout in place, `python tools/data/export_team_editor_artwork.py` generates
the git-ignored `desktop/mxu/teamArtwork.ts` on your machine. Without that file
`tools/patch_mxu_client.py` stops and says why; it does not substitute blank images.

### Tests and release packages

- The public tests do not need these files. A test that needs real game imagery
  declares the files with the `needs_local` marker and is skipped one by one, naming
  what is missing. A skip is not a pass.
- These paths are listed one by one in `.gitignore`, but an ignore rule is not a privacy
  boundary: keep game assets, screenshots and anything carrying account data out of
  commits, issues, pull requests and release packages.
- A release package is built from committed files only, and the export checks the
  package folder once more and refuses it when it carries game artwork; see
  [Windows package](windows-package.md). An app assembled locally with
  `tools/make_local_app.py` does carry the assets you imported: it is for this machine
  only and must not be redistributed.
- In a packaged app, `MaaLimbusAgent.exe --local-assets-check` reports the missing
  groups; `mirror_ready` in its output says whether the Mirror Dungeon can start now and
  `cut_on_first_sight` how many pictures the program will still cut by itself. The
  bitmaps live under `assets/resource/base/image/` of the app folder; import them in a
  source checkout and copy that directory over.
