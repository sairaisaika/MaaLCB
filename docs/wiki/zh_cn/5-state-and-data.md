# 5 状态与数据

[English](../en_us/5-state-and-data.md) · [← 索引](index.md)
本章回答三个问题：**一帧画面到底是怎么被判定成一个「页面」的**、**一次不可回退的输入为什么必须先落盘再发**、**跑完一局之后是哪个字段决定下一局上哪支队**。

<a id="capacity-credit-phases"></a>

### 容量owner用途——de63542已安装；实机续跑待验证

Version1双槽校验和/resize恢复不变。owner.purpose为可选字段，缺失按旧input处理。purpose只描述存储阶段，不是业务或物理输入授权。每次真实捕获都会减少pool.bytes；owner.successor_pairs记录该次准入声明，不代表当前还剩多少信用。物理设备入口必须独立足额预留两份完整后继，并验证当前原始记录。

| 准入阶段 | successor_pairs | 当次预留目标 | 新鲜度 |
|---|---|---|---|
| refresh | 0 | 一份完整观察加STOP_BYTES | 必须新原生FrameRef；旧证明拒绝 |
| input | 2 | 两份完整最坏情况后继加STOP_BYTES | 维护/交接标志仍可能要求先补新观察 |

reobserve_pairs1标识所需观察。Journal.needs_fresh_capture与EvidenceCapacity.admit共用refresh_required，purpose为refresh时即使冗余标志缺失也一致。补观察完成后必须尝试完整input目标，不能仅因压力回到只读预留形成循环；实际又发生存储工作才可能要求再读，既有最多三次重观察不变。旧字段、外来信用、断电双槽及3GB保护保留。每次额外/回退捕获仍由consume_capture单独准入；一份观察信用不承诺无限回退或后续输入必定放得下。

图中节点是派生存储条件，不是新增持久枚举；slot.state仍只有ready/resizing，设备与业务门禁独立。

```mermaid
stateDiagram-v2
  [*] --> ReadNeeded: Pressured plan
  [*] --> Funded: Ample two pair admission
  ReadNeeded --> FreshFrame: New FrameRef
  FreshFrame --> Funded: Full two pair target fits
  Funded --> ReadNeeded: Freshness flag set
  Funded --> Recheck: No freshness flag
  Recheck --> ReadNeeded: New storage work
  Recheck --> StorageReady: Fresh proof and full credit
  FreshFrame --> Refused: Input target cannot fit
  ReadNeeded --> Refused: Stale proof or read shortage
  StorageReady --> [*]
  Refused --> [*]
  note right of StorageReady: Storage condition only - not sent or receipt
```


状态只落在两处：

- `config/*.json`（17 个文件）——可写的账号级与 run 级状态；
- `assets/`——只读的资源与锚点注册表（`assets/interface.json`、`assets/resource/base/anchors.json`、`assets/resource/base/pipeline/*.json`、`assets/resource/{en,jp}/locale.json`、`assets/i18n/*.json`）。

> 本章写出的每一个页面名、字段名、实体名都在对应文件里真实存在；`path:line` 指向本仓库当前工作树。凡是还没有独立证据的部分，一律标注「未验收」。

## 5.1 页面状态机

### 5.1.1 页面名从哪来

驱动里的 `page` 不是一个人工枚举，而是「一帧观测记录里的 `scene` 字段」经过逐级改名之后的名字。它有三层来源：

| 层 | 位置 | 产出 |
| --- | --- | --- |
| ① 全屏 OCR + 分类 | `agent/recognition.py:140` `LimbusRecognition.observe()` 取整屏 OCR，`agent/recognition.py:168` 调 `scene = classify(records, self.locale, size)`；`classify` 定义在 `src/maalimbus/screen/vision.py:63` | 45 个页面常量，兜底 `UNKNOWN`（`src/maalimbus/screen/vision.py:473`） |
| ② 局部复读与独立页探针 | `agent/recognition.py:169-201` 地图页头复读、`:202-209` 战斗 `TURN`、`:210-222` `HARD`；`UNKNOWN` 时再用独立控件把页面升为 `INITIAL_GIFTS`（`agent/recognition.py:223-224`）、`STAR_GRACES`（`:225-226`）、`DEPLOYMENT`（`:227-228`） | 修正后的 `scene` |
| ③ 观测事件落地 | `limbus_map_observe` → `agent/recognition.py:1130` `MapObservation` 写 `map_observed`（`agent/recognition.py:1146`）；战斗帧由 `limbus_battle_observe` 写 `battle_observed`（`agent/recognition.py:1184`） | 观战记录里的 `scene` 字段 |
| ④ 驱动侧改名 | `src/maalimbus/mirror/runner.py:838` `resolve_scene()`：`scene == 'UNKNOWN'` 且检定提示词读到 `commence` 时升为 `EVENT_CHECK`（`src/maalimbus/mirror/runner.py:846`）；随后交 `src/maalimbus/mirror/window.py:79` `resolve_overlay()` | 最终 `page` |

`resolve_overlay`（`src/maalimbus/mirror/window.py:79`）是唯一一处「**后判定的覆盖层压过先判定的页面**」：命中教学浮层时无论底下是什么页都返回 `TUTORIAL`（`src/maalimbus/mirror/window.py:88`）。

判定依据本身登记在锚点注册表 `assets/resource/base/anchors.json`：45 个页面（`pages`），3 个尚未定案的页面（`pending`：`identity_filter`、`reward_settle`、`run_end_entry_return`），reference 尺寸 1280×720，并由 `tools/probes/verify_anchors.py` 用留档观测离线复检（`anchors.json` 的 `note` 字段原文说明了 roi 与 geometry 锚点的区别）。

两条容易踩的事实：

- **`BEFORE_ENTRY` 不是识别出来的页面。** `src/maalimbus/mirror/window.py:339` 把它和 `MIRROR_ENTRY` 放在同一个分支（`if page in ('MIRROR_ENTRY', 'BEFORE_ENTRY')`），`assets/resource/base/anchors.json` 里也有 `before_entry` 页面；但 `vision.classify` 的 50 个 `return` 常量里没有它，`agent/recognition.py` 也不会产出它。它是兼容用的同义分支。
- **`learning_dataset.py` 的 reviewed 标签不是运行时的页面名。** `src/maalimbus/learning/learning_dataset.py:7` 的 `LABELS` 只有 11 个（`STAR_GRACES`、`THEME_PACKS`、`MAP`、`PRE_BATTLE_TEAM`、`BATTLE_HUD`、`GIFT_PICK`、`GIFT_GET`、`EVENT_CHOICE`、`SHOP`、`RUN_COMPLETE`、`UNKNOWN`），是给以后的学习型分类器准备的人工标签集，文件自己也写明「Explicit reviewed page label required; OCR scene is not ground truth」（`src/maalimbus/learning/learning_dataset.py:8`）。它既不是运行时的页面全集，也不含 `RUN_COMPLETE` 之外的结算页。

### 5.1.2 运行生命周期状态图

此图是账本与领奖事务组合的逻辑状态机，不是页面跳转清单。Preparing / EntryPending / Entered 对应 active.phase；Victory / Rewarded 从 active.victory / active.reward 派生；ClaimPending 对应领奖事务 pending。边上写事件、守卫与状态效果；不是调用关系，也不表示未知时可以重复输入。页面识别仍见 5.1.1，部署和礼物事务的细分状态见后文。依据是 `src/maalimbus/common/storage.py` 的 RunStore.start / entry_intent / entry_observed / record / abandon，以及 `src/maalimbus/reward/reward_task.py` 的回执入账。

```mermaid
stateDiagram-v2
  [*] --> Idle
  Idle --> Preparing : start / 建立唯一 run scope
  Preparing --> EntryPending : entry_intent / 输入前持久化
  EntryPending --> EntryPending : 后继未证明 / 有界重读，不重发 Confirm
  EntryPending --> Entered : entry_observed [独立后继通过]
  Entered --> Entered : floor_clear [下一层与顺序已证明]
  Entered --> Victory : final_victory [floors 为 1至5，完整总结]
  Victory --> Victory : 本局预算未授权 / 不付款
  Victory --> ClaimPending : reserve [本局预算与 fresh 可见成本一致]
  ClaimPending --> ClaimPending : 回执未证明 / 保留 pending，不重复付款
  ClaimPending --> Rewarded : 完整实际回执与独立 HOME 链审计通过
  Rewarded --> Idle : entry_returned / 归档并推进轮换
  Entered --> Abandoned : 新入场队伍页证明旧局已不存在且无回执
  Abandoned --> Idle : abandon / 保留历史，不推进轮换
```

读这张图的四个要点：

1. **`MAP` 是唯一枢纽。** 地图页只有一个被证明过的前向输入（`map_node_click_is_the_only_proven_forward_input`，`src/maalimbus/mirror/window.py:531`），所有楼层内页面都从它进出。
2. **`[*]` 不是开局时的真实状态。** 驱动是被外部任务在某一个不确定的页面上启动的，所以第一帧通常是 `UNKNOWN`，靠 `HOME`/`DRIVE` 回到已知位置。
3. **`RUN_REWARD_*` 只是输入回执，不是到账证据。** `RUN_REWARD_CONFIRM` 与 `RUN_REWARD_BONUS` 的 Confirm 在账本里刻意不记任何事件（`src/maalimbus/mirror/run_wiring.py:68-73`），真正的到账由独立回执事务证明（见 5.2）。
4. **箭头分两类，行号只保证第二类。** 只要该页的分支里有一次 `_plan(...)`，那行就是「唯一被允许的输入」，箭头本身也等于它的 `expect=(...)`；而 `MIRROR_ENTRY→ENTRY_CONFIRM`、`ENTRY_CONFIRM→RESUME_DIALOG`、`EVENT_CHOICE→EVENT_CHECK`、`EVENT_CHECK→EVENT_CHECK_RESULT`、`CUTSCENE→MAP`、`BATTLE_HUD→BATTLE_TIP` 这几条是实机跑出来的**页面顺序**，它们的目标不在那一行的 `expect` 里（计划只允许自身或更保守的后继，多出来的一跳会被记成 `unexpected_successor` 并重试一次）。`BATTLE_RESULT` 更彻底：`window.py:328` 在那一页只 `_refuse`，把结算推给 pipeline 的 `PostBattleObserve`（`assets/resource/base/pipeline/mirror.json:1420`）。

### 5.1.3 只有一种安全输入的页面

有些页面看起来有多个按钮，但其中一个会花掉不可逆的资源或接受驱动器没有选择的状态，于是这些页面被登记成「只观察」。`src/maalimbus/mirror/window.py:36` 的 `OBSERVE_ONLY` 就是这份名单：

| 页面 | 被禁掉的东西 | 为什么 |
| --- | --- | --- |
| `SHOP` | 任何购买输入 | 购买意图必须由 `shop_transaction` 先行落盘 |
| `EVENT_DIALOG` | 任何输入 | 事件对话框的选项不在本轮范围内 |
| `REWARD_SETTLE` | 任何输入 | 结算动画期间输入会被吞掉 |
| `FLOOR_GIFTS` | 任何输入 | 礼物选择页要由事务驱动（`gift_pick` 而不是整页点击） |
| `BATTLE_RESULT` | 任何输入 | 结果演出期输入会被吞掉（`src/maalimbus/mirror/window.py:328`） |
| `UNKNOWN` | 任何输入 | 未命名页面只有 `UNKNOWN_DIALOG` 的关闭控件一种安全输入 |

同一类「只有一个安全方向」的写法还有两处对照：`WINDOW_RESET` 只允许点 Cancel（`src/maalimbus/mirror/window.py:375`，周记录重置通知上的 Confirm 永远不点），`EXPIRED_SESSION` 只允许点 Confirm（`src/maalimbus/mirror/window.py:180`，会话过期只有领奖一条路）。

<details>
<summary>5.1 证据索引</summary>

- 页面常量全集：`src/maalimbus/screen/vision.py:65-473`（50 个 `return`）。
- 页面判定补充：`agent/recognition.py:140-228`。
- 驱动侧改名与覆盖层：`src/maalimbus/mirror/runner.py:838`、`src/maalimbus/mirror/window.py:79-88`。
- 每个页面的输入与后继：`src/maalimbus/mirror/window.py:139-953`（`_plan_step`）。
- 锚点注册表：`assets/resource/base/anchors.json`；离线复检：`tools/probes/verify_anchors.py`。
</details>

## 5.2 事务状态机

驱动里有 7 个 `*-transaction.json`。它们共享同一套形状：**先把「我准备做什么」写成 `pending` 并绑一帧证据，再发输入，再用独立的后继帧确认，确认之后才清 `pending`。** 这样即使进程在任意一步被杀掉，重启后读文件就知道自己停在哪一步，而不是靠记忆。

```mermaid
stateDiagram-v2
    [*] --> idle
    idle --> pending : intent 写 pending + proof 指向当帧
    pending --> pending : 后继帧与预期不符，保留 pending 且不再发第二次输入
    pending --> idle : observe 用独立后继帧确认，pending = null
    pending --> refused : refuse_* 记录「我拒绝了这个选项」
    refused --> idle : 同一页的第二次确认落地
    idle --> completed : 整段做完，completed = true
    completed --> receipted : receipt_intent + 后续观察
    receipted --> [*]
    note right of pending
        pending 是唯一标记「已经发过输入、还没有独立证据」的字段；
        任何 intent 在 pending 非空时都会拒绝（例如 deployment_transaction.py:55）
    end note
```

七个文件的真实字段与 `pending` 取值：

| 文件 | `pending` 的真实取值 | intent / 确认的位置 |
| --- | --- | --- |
| `config/user-floor-gift-transaction.json` | `{kind:'pick'}`, `{kind:'commit'}`, `{kind:'refuse_owned'}`, `{kind:'receipt'}` | `src/maalimbus/gifts/floor_gift_transaction.py:51`、`:103`、`:113`、`:148` |
| `config/user-grace-transaction.json` | `{card, cost, before, proof}` | `src/maalimbus/mirror/grace_transaction.py:109`，确认 `:113-117` |
| `config/user-initial-transaction.json` | `{row, title, before, capacity, proof}` | `src/maalimbus/gifts/initial_transaction.py:20`，确认 `:22-27` |
| `config/user-deployment-transaction.json` | `{kind:'card'\|'clear', before, capacity, card}` | `src/maalimbus/team/deployment_transaction.py:12`，确认 `:58-63`；另存 `saved_order` / `unavailable` 与复活收据 `revives`（`:69` 读、`:73` 记账） |
| `config/user-theme-transaction.json` | `{floor, name, proof}` | `src/maalimbus/mirror/theme_transaction.py:11`，确认 `:12-17`（确认时追加 `map_proof`） |
| `config/user-reward-claim-transaction.json` | 字符串 `'reserved'` → `'claim'` → `'confirm'`（不是 dict） | `src/maalimbus/reward/reward_claim_transaction.py:66`、`:74` |
| `config/user-shop-<scope>.json` | `{kind:'purchase'\|'refresh', stage:'card_intent'\|'confirm_intent'\|'overlay_intent'\|'refresh_intent', ...}` | `src/maalimbus/shop/shop_transaction.py:286`、`:313`、`:343`、`:383`；买成写 `bought`（`:458`）、刷新回执写 `refresh_receipts`（`:478`），标题比对走 `_same_title`（`:52`，混淆字表 `_CONFUSABLE` `:44`） |

三条从真实数据里读出来的形状差异，写代码或读账本时不能想当然：

1. **`pending` 不总是对象。** `user-reward-claim-transaction.json` 用字符串（`'reserved'` / `'claim'` / `'confirm'`），其余六个用 dict。当前文件里它的值是 `null`、并且 `completed=true`、`reward_received=true`（见下文实测值）。
2. **确认之后不一定回到 `idle`。** `floor_gift_transaction` 的 `commit` 在最终后继页上会直接把 `pending` 清成 `None` 并置 `completed=True`（`src/maalimbus/gifts/floor_gift_transaction.py:192`），而 `pick` 则回到 `idle` 等下一次选择（`:92-95`）。
3. **`receipt` 与「到账」是两件事。** `user-reward-claim-transaction.json` 里 `module_balance_delta_verified` 当前是 `false`：回执证明的是「我按了并且看到了回执」，不是「余额多了」。`docs/design.md:32-41` 的收据审计条目明确写了「never verifies an unseen balance delta」。

<details>
<summary>5.2 当前工作树上的实测值（用于对照）</summary>

- `config/user-floor-gift-transaction.json`：`offer="b7a36f8ff0f9…"`、`required=1`、`selected` 1 项、`commit_sent=true`、`completed=true`、`receipts` 1 项、`history` 22 项。
- `config/user-grace-transaction.json`：`requested` 3 项、`budget=100`、`selected` 3 项、`spent=60`、`available=0`、`pending=null`、`proofs` 4 项。
- `config/user-initial-transaction.json`：`keyword="charge"`、`selected` 2 项、`acknowledged` 2 项、`proofs` 3 项、`pending=null`。
- `config/user-deployment-transaction.json`：`scope="f855ac82c2b1429aae9c747a122213b8"`、`order` 12 项、`sequence` 0 项、`pending={kind:'card', before:0, capacity:11, card:6}`、`submitted=false`。
- `config/user-reward-claim-transaction.json`：`scope="d7c1499436f647208adc50860692a5c2"`、`maximum_modules=6`、`reserved_modules=6`、`pass_level=81`、`receipt_visible_amount=250`、`reward_received=true`、`module_balance_delta_verified=false`。
</details>

<a id="session-resume"></a>

### 5.2.1 会话开始对账（重启后统一处理在途记录）

每个事务的在途记录都会跨过重启保留，以前只在它自己的页面回来时才结算。游戏在做到一半时被关掉（停止后关游戏、退出软件、崩溃），下一次会话就接着一堆没有页面会回答的记录，由各模块各自发现、各自停下：2026-11-26 到 11-29 的 16 次停止里有 6 次是这一类。现在 `src/maalimbus/mirror/session_resume.py` 在每个运行器开始时武装一次（`arm`，读出上一次同一局会话最后看到的页面），在进入副本前的页面和进入后的第一个稳定页面上按一张表统一处理（`reconcile`），之后不再出现：

| 记录与阶段 | 可能已花费？ | 重启后 |
|---|---|---|
| 商店：选了卡、打开了选择框、按了选择框的 Confirm | 否 | 在不是商店的确定页面上作废（`ShopTransaction.retire_after_restart`，`spent=False`） |
| 商店：购买/刷新的 Confirm、到账通知、技能确认框的 Confirm | 可能 | 副本外（主页、Drive……）先挂起、不停；副本内非商店页：记为结果未知并忘掉已证实的金币，下次货架重新读（买到的东西会从货架消失，不会重复买）；商店页：照旧按金币差结算 |
| 编队：没提交的选人 | 否 | 不在编队页时清零，原选择记入 `dropped_sequences` |
| 星光购买 | 可能 | 副本内、不在星光页：记为结果未知，余额作废 |
| 开局饰品 | 否 | 副本内、不在它的页面：作废 |
| 主题包选择 | 否 | 主题包页再次出现时作废，重新选 |
| 上次会话停在战斗里 | — | 第一张地图先点一次队伍所在的节点（欠着的战斗） |

楼层饰品、入场记录和领奖本来就会等自己的页面而不停，不在表里。对账从不发送输入。测试：`tests/test_session_resume.py`。

同一个任务里循环出错后重建时（2026-12-20 起），不再去翻更早任务的文件夹，而是用断掉的那个循环自己最后认出的页面（`session_resume.carry`）：断在战斗里，这场战斗照样算欠着。要求的局数从任务开始时数起，所以「打 N 局」重建后仍是 N 局。测试：`tests/test_loop_rebuild.py`。

## 5.3 轮换账本状态机

`config/user-run-ledger.json` 是唯一记录「跑到哪一局、下一局用哪支队」的文件，实现在 `src/maalimbus/common/storage.py:126` 的 `RunStore`。它的核心规则是：**只有五个楼层、最终胜利、奖励到账、回到入口这四件事全部按顺序被证据证明过，轮换才前进一格。**

```mermaid
stateDiagram-v2
    [*] --> no_active
    no_active --> preparing : start 建 active 并抽 uuid storage.py:177
    preparing --> entry_pending : entry_intent 记下 Enter 前那一帧 runner.py:2356
    entry_pending --> entry_pending : entry_warning_intent 记下等级警告帧 storage.py:213
    entry_pending --> entered : entry_observed 只认四个后继页 storage.py:199
    entered --> entered : record floor_clear 必须 1..5 顺序 storage.py:259
    entered --> won : final_victory 需要 floors == [1,2,3,4,5] storage.py:263
    won --> rewarded : reward_received 需要 victory storage.py:267
    rewarded --> closed : entry_returned 写成 receipt 并推进轮换 storage.py:271
    closed --> no_active : active 置空、rotation +1、completed_runs +1 storage.py:286
    preparing --> abandoned : abandon 留下 abandoned_at storage.py:223
    entered --> abandoned : 会话过期确认 EXPIRED_SESSION run_wiring.py:142
    won --> abandoned : 入口队伍页被画出但本局已不在 run_wiring.py:198
```

四个阶段字段（`active.phase`）与它们的写入者：

| `phase` | 谁写 | 前置条件 |
| --- | --- | --- |
| `preparing` | `RunStore.start()`（`src/maalimbus/common/storage.py:177`） | 没有 active 时才建 |
| `entry_pending` | `RunStore.entry_intent()`（`src/maalimbus/common/storage.py:186`），调用点 `src/maalimbus/mirror/runner.py:2469` | 必须先有 Enter 前那一帧的 sha256 |
| `entry_pending`（加警告） | `RunStore.entry_warning_intent()`（`src/maalimbus/common/storage.py:213`），调用点 `src/maalimbus/mirror/runner.py:2471` | 同一 phase 内只允许一次 |
| `entered` | `RunStore.entry_observed()`（`src/maalimbus/common/storage.py:199`），调用点 `src/maalimbus/mirror/runner.py:1533` | 后继页只能是 `STAR_GRACES` / `INITIAL_GIFTS` / `THEME_PACKS` / `MAP` 之一 |

推进（或回退）轮换的三条路径，都在 `src/maalimbus/mirror/run_wiring.py`：

- **正常收尾**：`entry_returned` 事件把 active 整个搬进 `receipts`（截断到最近 50 条）、`completed_runs += 1`、`rotation = (rotation + 1) % len(team_slots)`（`src/maalimbus/common/storage.py:283-287`）。
- **作废（`abandon`）**：会话过期确认后把 active 搬进 `abandoned`（同样截断到 50 条）并附 `abandoned_at`，**轮换不动**，同一支队下次再来（`src/maalimbus/mirror/run_wiring.py:129-153`）。
- **对账（`reconcile`）**：如果在账本还认为有局在跑时却看到了入口队伍页，说明游戏那边这局已经没了；此时若 `victory && reward` 已经成立，就补记一次 `entry_returned` 当作 receipt 而不是作废（`src/maalimbus/mirror/run_wiring.py:183-197`），否则作废（`:198-205`）。

**每周奖励（Weekly Bonus）只花在赚到它的那一局上。** 领奖可能问第二遍「要不要花每周奖励」，而每周奖励只有三个、每周重置、不结转，所以答案不能从画面读，只能从账本推：`run_wiring.earned_its_payout()`（`src/maalimbus/mirror/run_wiring.py:208-252`）比较最新 receipt 的 `settled_at` 与最新 `abandoned` 的 `abandoned_at`；两者缺一就返回 False，因为「不知道」不是花掉稀缺资源的理由（`:243-250`）。

`config/user-run-ledger.json` 当前实测：`team_slots=[5,4,1,6,2,7,3]`、`rotation=5`（指向 slot 7）、`completed_runs=2`、`active.team=7`、`active.floors=[1,2,3]`、`active.phase="entered"`、`active.events` 三个 `floor_clear`、`receipts` 2 条、`abandoned` 7 条。`team_slots` 的顺序与 `config/user-team-profiles.json` 的 `teams[].slot` 顺序一致（同一份 `[5,4,1,6,2,7,3]`），这不是巧合：`RunStore.__init__` 会用 `ProfileStore` 的 slot 顺序校验既有账本，不一致就拒绝启动（`src/maalimbus/common/storage.py:69-74`）。

轮换只能通过三个显式入口改动，手工编辑 `rotation` 是被排除在支持范围外的做法：

- `seed_run_store()`（`src/maalimbus/common/storage.py:96`）——只在文件不存在时写；`overwrite=True` 也仅在账本「什么都没记过」时允许；
- `RunStore.point_at()`（`src/maalimbus/common/storage.py:151`）——把轮换指向某支已存队伍，active 非空时拒绝；
- CLI：`tools/run_ledger.py:46`（seed）、`:54`（abandon）、`:64`（point_at）。

## 5.4 数据模型图

实体名＝文件名（去扩展名）；`user-shop-<scope>` 与 `user-exploration-<scope>` 里的 `<scope>` 就是当次 run 的 `active.id`，所以在磁盘上是一局一个文件（当前实例：`config/user-shop-f855ac82c2b1429aae9c747a122213b8.json`）。属性只列**当前文件里真实存在的键**。

**逻辑数据模型：** 下图表达保存队伍、一局、事件和证据的引用关系及基数；它不是数据库物理表，FK 没有数据库约束。历史局可能没有当前队伍档案，故档案端为可选。后面的文件属性图仅用于 JSON 文档字段盘点。

```mermaid
erDiagram
    SAVED_TEAM o|--o{ RUN : "slot reference"
    RUN ||--o{ RUN_EVENT : "contains"
    RUN_EVENT }o--|| FRAME_EVIDENCE : "proof reference"
    SAVED_TEAM {
        int slot "profile identity"
        string name
        array deployment
        array keywords
    }
    RUN {
        string id "run scope"
        int team "saved slot reference"
        array floors
        bool victory
        bool reward
        object events
    }
    RUN_EVENT {
        string event_key "map key; idempotency within run"
        string kind
        int floor "optional"
        string evidence
        string sha256
    }
    FRAME_EVIDENCE {
        string path "private relative locator preferred"
        string sha256 "evidence file digest"
        string image_sha256 "frame JSON field"
    }
```

```mermaid
erDiagram
    user-run-ledger {
        int version
        array team_slots
        int rotation
        int completed_runs
        object active
        array receipts
        array abandoned
    }
    user-team-profiles {
        int version
        array teams
    }
    user-mirror-starlight {
        int version
        string source
        object task
    }
    user-launch {
        string graces
        int grace_budget
        string gift_keyword
        string gift_search
        bool update
        bool update_stage
    }
    user-mirror-settings {
        int version
        int max_reward_modules
        bool module_budget_pending
        int max_floor
        bool infinity_mirror
        int refill_lunacy
        int convert_modules
        string source
        string reward_budget_scope
        string reward_budget_authorization
    }
    user-deployment-transaction {
        string scope
        array order
        array saved_order
        array unavailable
        array sequence
        object pending
        array revives
        bool submitted
    }
    user-floor-gift-transaction {
        string scope
        string offer
        int required
        array selected
        object picked_owned
        object pending
        bool commit_sent
        array receipts
        array substitutions
        bool completed
        array proofs
        array history
    }
    user-grace-transaction {
        string scope
        array requested
        int budget
        array selected
        int spent
        int available
        object pending
        array proofs
        object affordable_plan
    }
    user-initial-transaction {
        string scope
        string keyword
        array selected
        object pending
        array proofs
        object receipt_pending
        array acknowledged
    }
    user-theme-transaction {
        string scope
        object pending
        array selected
    }
    user-reward-claim-transaction {
        string scope
        int maximum_modules
        int reserved_modules
        object offer
        object before_balances
        string proof
        bool claim_sent
        bool confirm_sent
        bool completed
        string pending
        bool reward_received
        string receipt_proof
        int receipt_visible_amount
        string pass_receipt_proof
        int pass_level
        array receipt_chain
        string home_return_proof
        bool module_balance_delta_verified
    }
    user-shop-f855ac82c2b1429aae9c747a122213b8 {
        int version
        string scope
        object visits
        array bought
        array unspent_intents
        object pending
        string current_visit
    }
    user-exploration-f855ac82c2b1429aae9c747a122213b8 {
        int version
        string scope
        array attempts
        object pending
    }
    user-difficulty-transaction {
        string scope
        object pending
        bool hard
        string proof
    }
    user-update-state {
        string etag
        float retry_at
        int failures
        object payload
        string status
    }

    user-team-profiles ||--o{ user-run-ledger : "team_slots 就是 teams.slot 的顺序"
    user-run-ledger ||--o| user-deployment-transaction : "scope == active.id"
    user-run-ledger ||--o| user-floor-gift-transaction : "scope == active.id"
    user-run-ledger ||--o| user-grace-transaction : "scope == active.id"
    user-run-ledger ||--o| user-initial-transaction : "scope == active.id"
    user-run-ledger ||--o| user-theme-transaction : "scope == active.id"
    user-run-ledger ||--o| user-shop-f855ac82c2b1429aae9c747a122213b8 : "scope 同时是文件名"
    user-run-ledger ||--o| user-exploration-f855ac82c2b1429aae9c747a122213b8 : "scope 同时是文件名"
```

资源侧（只读）的真实结构：

```mermaid
erDiagram
    interface {
        int interface_version
        string name
        string version
        object languages
        array controller
        array resource
        object agent
        array group
        array task
        object option
        array global_option
        array setting
    }
    anchors {
        int version
        int reference_width
        int reference_height
        string note
        array pages
        array pending
    }
    page {
        string id
        string title
        array evidence
        array identity
        array controls
        array live_derived
        string why
    }
    mirror {
        string recognition
        string action
        array next
        object attach
        string custom_action
        array on_error
        int timeout
        string target
        int max_hit
        int post_delay
    }
    sinner-neural {
        bool enabled
        object recognition
        object action
    }
    locale-en {
        string home_drive
        string initial_selected
        string gift_get
        string gift_search
    }
    i18n-zh_cn {
        string mumu_adb
        string mumu_adb_description
        string description
    }
    gift-plan {
        int version
        string note
        array default
        array teams
        array sources
    }

    interface ||--o{ mirror : "task.entry 指向 pipeline 节点"
    interface ||--o{ locale-en : "resource[].path 决定叠加顺序"
    interface ||--o{ i18n-zh_cn : "languages.zh_cn = i18n/zh_cn.json"
    anchors ||--o{ page : "pages[]"
    page ||--o{ mirror : "controls 提供点击框"
```

资源侧两张图里有两个可缺省字段：`page.why`（45 个页面里 14 个有）与 `page.live_derived`（45 个里 3 个有）；`anchors.pages[]` 的完整键并集是 `id, title, evidence, identity, controls, live_derived, why`。`pipeline/*.json` 的实体属性是**节点字段的并集**：`mirror.json` 792 个节点的并集是 `recognition, action, custom_action, next, timeout, on_error, custom_recognition, custom_recognition_param, target, max_hit, post_delay, custom_action_param, key, attach`，`sinner-neural.json` 12 个节点则只有 `enabled, recognition, action`。

实体与文件、写入者的对应：

| 实体 | 文件 | 谁写 |
| --- | --- | --- |
| `user-run-ledger` | `config/user-run-ledger.json` | `RunStore`（`src/maalimbus/common/storage.py:126`）+ `run_wiring`（`src/maalimbus/mirror/run_wiring.py:81`） |
| `user-team-profiles` | `config/user-team-profiles.json` | `ProfileStore`（`src/maalimbus/common/storage.py`），上限 40 支、slot 必须唯一；任务选了没有记录的队伍时补一条空记录（`ensure_teams`） |
| `user-launch` | `config/user-launch.json` | 用户/启动器 |
| `user-mirror-settings` | `config/user-mirror-settings.json` | 用户；`module_budget_pending` 是账号侧「不许花钱」的设置 |
| `user-difficulty-transaction` | `config/user-difficulty-transaction.json` | 难度证据事务（`hard=true`，账号级）。切到 Hard 的点击先记 `pending` 再发；之后任何一次在选包页读到 Hard 都会结清它，别的局留下的 `pending` 直接清掉；本局仍显示 Normal 时最多按 2 次（`attempts`），再不行以 `difficulty_switch_pending` 停，绝不在 Normal 上选包 |
| `difficulty-switch-progress` / `initial-gift-progress` / `star-selection-progress` | `config/*.json` | 已无读者（2026-11-27）。这三个进度文件只被纯管线的旧镜牢层读写，那一层删除后程序不再读它们，也不会删除用户目录里已有的文件。`user-mirror-settings.json` 里的 `graces` / `enhance` / `max_starlight` / `convert_remaining_starlight` 四个字段同理；星光购买现在由队伍设置或任务选项决定，由循环自己读 |
| `user-*-transaction` × 4 | `config/user-{deployment,floor-gift,grace,initial,theme}-transaction.json` | 见 5.2 表 |
| `user-reward-claim-transaction` | `config/user-reward-claim-transaction.json` | `src/maalimbus/reward/reward_claim_transaction.py`；原生奖励任务也会直接写（`src/maalimbus/reward/reward_task.py:47-48`） |
| `user-shop-*` / `user-exploration-*` | `config/user-shop-<scope>.json` 等 | 一局一个文件，文件名里的 `<scope>` 与 `scope` 字段同值 |
| `user-update-state` | `config/user-update-state.json` | 更新检查（ETag + `retry_at` 退避） |
| `interface` | `assets/interface.json` | 1.2 MB 的声明文件；`option` 有 175 个键（其中 80 个是每队两项的 `global_team_N_systems`／`global_team_N_order`，另有 `mirror_queue_N` 这类按队伍展开的项；2026-11-23 之前每队 15 项、共 695 个键、3.5 MB） |
| `anchors` / `page` | `assets/resource/base/anchors.json` | 45 个页面 + 3 个 pending；离线校验 `tools/probes/verify_anchors.py` |
| `mirror` / `sinner-neural` | `assets/resource/base/pipeline/*.json` | `mirror.json` 792 个节点，字段最多的三个是 `recognition` / `action` / `next`（各 792），另有 `custom_action` 74 个、`on_error` 103 个 |
| `locale-en` | `assets/resource/en/locale.json` | 87 个键；JP 版 24 个键。**`assets/resource/base/locale.json` 不存在**（见下） |
| `i18n-*` | `assets/i18n/{zh_cn,en_us,ja_jp}.json` | 各 161 个键，是 ProjectInterface 的界面文案 |
| `gift-plan` | `assets/resource/base/gift-plan.json` | 按队伍给初始礼物优先名单（`default` + `teams` + `sources`），`note` 原文声明「不是普适最优攻略」 |

### 5.4.1 用户设置的字段语义

本章只讲**状态文件的结构**，不讲用户可改的设置项语义。设置项分两份文档：总设置与各任务选项在 `docs/task-settings.md`（210 行），镜牢商店策略在 `docs/shop-settings.md`（169 行）。它们与本章的衔接点是：设置先落进 `config/user-mirror-settings.json` 这类用户态文件（见上表），运行期再由 `assets/interface.json` 的 `option` 传给任务。

### 与共享契约的冲突

- **`assets/resource/base/locale.json` 不存在。** 共享事实契约把 `resource/{base,en,jp}/locale.json` 列成资源层的一部分；实际目录里只有 `assets/resource/en/locale.json`（87 键）与 `assets/resource/jp/locale.json`（24 键），`base/` 下没有 `locale.json`。`agent/recognition.py:103` 也是按 `assets/resource/{locale}/locale.json` 读的，即语言包必须自带，没有 base 兜底。
- **`assets/resource/base/` 的文件远多于契约里列的四个。** 除 `anchors.json` 与 `pipeline/` 外，还有 `battle-catalog.json`、`gift-catalog.json`、`gift-observed-catalog.json`、`gift-plan.json`、`identity-catalog.json`、`identity-index.json`、`theme-catalog.json` 以及 `wiki-identity-*.json`、`image/` 目录等。本章只把这些当作「资源侧的只读输入」，没有逐一展开。
- **仓库 `docs/` 目前有 31 个扁平 `.md`。** 其中与状态直接相关的是 `docs/design.md:298-302`（设计级的流程串：home → Drive → Mirror Dungeon → … → 下一局）与 `docs/design.md:32-41`（收据审计不验证未见过的余额变化）。本章的页面状态机比这两处更细，但方向一致。

### 未验收 / 存疑

- `assets/resource/base/pipeline/*.json` 的节点级语义（`recognition`/`action` 的取值域、`on_error` 的实际效果）本章没有逐个核实，只核实了字段名与计数。
- `assets/resource/base/` 下的 `wiki-identity-*.json` 与 `learning_dataset.py` 的 11 个标签集之间的关系未核实。
- `user-exploration-<scope>.json` 的 `attempts[]` 内部字段（`candidate` / `before` / `successor` / `reviewed`）本章只确认了键存在，没有展开其判定规则。

<details>
<summary>本章实际打开读过的文件</summary>

`AGENTS.md`、`PROJECT.md`（约定）、`docs/design.md`、`config/` 全部 17 个 JSON、`assets/interface.json`、`assets/resource/base/anchors.json`、`assets/resource/base/pipeline/mirror.json`、`assets/resource/base/pipeline/sinner-neural.json`、`assets/resource/{en,jp}/locale.json`、`assets/resource/base/gift-plan.json`、`assets/i18n/{zh_cn,en_us,ja_jp}.json`、`src/maalimbus/screen/vision.py`、`src/maalimbus/mirror/window.py`、`src/maalimbus/mirror/runner.py`、`src/maalimbus/common/storage.py`、`src/maalimbus/mirror/run_wiring.py`、`src/maalimbus/learning/learning_dataset.py`、`src/maalimbus/gifts/floor_gift_transaction.py`、`src/maalimbus/mirror/grace_transaction.py`、`src/maalimbus/gifts/initial_transaction.py`、`src/maalimbus/team/deployment_transaction.py`、`src/maalimbus/mirror/theme_transaction.py`、`src/maalimbus/reward/reward_claim_transaction.py`、`src/maalimbus/shop/shop_transaction.py`、`src/maalimbus/reward/reward_task.py`、`src/maalimbus/shop/shop_outcomes.py`、`agent/recognition.py`、`tools/run_ledger.py`。
</details>
<a id="feature-5-5"></a>

## 5.5 学习数据的引用与复核关系

这是跨私有 JSON 制品的逻辑引用模型，不是数据库物理表，也不声称自动维护外键。箭头含义由关系名限定，approved 后还需训练入口核 hash、scope、数据拆分及独立评估；不是复核一次就可生产输入。购买价值数据还需要同局延迟结果。

```mermaid
erDiagram
  RUN_SCOPE ||--o{ FRAME_PROOF : binds
  FRAME_PROOF ||--o{ LABEL_PROPOSAL : supports
  LABEL_PROPOSAL ||--o| HUMAN_REVIEW : awaits
  HUMAN_REVIEW ||--o{ REVIEWED_SAMPLE : approves_or_corrects
  DATASET_MANIFEST ||--o{ REVIEWED_SAMPLE : enumerates_hashes
  DATASET_MANIFEST ||--o{ MODEL_CARD : binds_training_split
  MODEL_CARD ||--o{ NATIVE_EVALUATION : binds_model_hash
  MODEL_CARD ||--o{ SHADOW_REPORT : identifies_model
  FRAME_PROOF ||--o{ SHADOW_REPORT : identifies_pixels
  LABEL_PROPOSAL {
    string proposed_label
    boolean training_eligible
    boolean input_authorized
  }
  HUMAN_REVIEW {
    string status
    boolean approved
    string corrected_label
  }
```

源码落点：`src/maalimbus/screen/unknown_exploration.py:1`; `src/maalimbus/learning/learning_dataset.py:1`; `src/maalimbus/learning/shop_value_training.py:422`; `src/maalimbus/learning/neural_shadow.py:98`.

<a id="feature-5-6"></a>

## 5.6 核心记录与语义适配


下面是逻辑数据模型，不是现有数据库 schema，也不要求新建数据库。规范类型名不能冒充当前已有类；首个共享类型是 `runtime_contracts.TransitionVerdict`，`map_dispatch.MapTransition` 为兼容别名。完整字段由词典和本模型约束，迁移时给每个旧字段写明来源/单位/含义。

公共`runtime_contracts.FrameRef`现由原生绑定器实际创建；`TransitionVerdict`继续由领域裁决拥有。通用Observation及其他核心类型仍在迁移。

```mermaid
erDiagram
  LAUNCH_SPEC ||--o{ RUN_STATE : binds
  RUN_STATE ||--o{ ACTION_PROPOSAL : proposes
  OBSERVATION ||--|| FRAME_REF : identifies
  ACTION_PROPOSAL ||--o{ ACTION_ATTEMPT : attempts
  ACTION_ATTEMPT ||--o{ TRANSITION_EVIDENCE : observed_after
  TRANSITION_EVIDENCE }o--|| FRAME_REF : references
  TRANSITION_EVIDENCE ||--o| TRANSITION_VERDICT : judged_as
  TRANSITION_VERDICT ||--o{ BUSINESS_EVENT : can_prove
  TRANSITION_EVIDENCE ||--o{ LEARNING_RECORD : supports
  LEARNING_RECORD ||--o{ REVIEW_REVISION : reviewed_by
  FRAME_REF }o--|| EVIDENCE_BLOB : hashes
  FRAME_REF {
    string frame_id
    string record_path
    string captured_at "nullable original time"
    string json_sha256
    string png_sha256
    int_pair size "capture pixels"
  }
```

| 记录 | 必需语义 |
| --- | --- |
| LaunchSpec / RunState | spec_id/version、配置来源、次数、队伍命名空间、绑定 scope、策略/模型版本；次数独立于部署 |
| Observation / FrameRef | frame_id、时间、JSON/PNG 哈希、页面/前景控件、viewport_revision、各候选来源/置信度 |
| ActionProposal / Attempt | action_id/attempt_id、scope、实体/坐标空间、前置条件、分数分解、带单位成本、后继判据、尝试预算、dispatch 状态 |
| TransitionEvidence / Verdict | 前后引用、输入轨迹、裁决值、理由及判据版本；unjudged 不生成负标签 |
| BusinessEvent / Receipt | 事件种类、业务对象、实际数额/单位、因果动作和独立结果；floor/payout/HOME/reentry 分开 |
| LearningRecord / ReviewRevision | 来源类型、教师身份、episode、标签版本、人工修订、训练资格、模型/数据哈希与评估记录 |

学习记录引用业务事实，不拥有账本；存储保留资格不代表交易 accepted；objective approved 不表示 human reviewed。兼容适配器必须保留旧文件及未决 scope 的解释，未知字段不得默认成成功。迁移不静默重写历史收据、授权或人工标注。
