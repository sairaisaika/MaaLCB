# 定时托管与体力看守 / Scheduled hosting and the stamina watch

[English below](#english)

让它每天自己上线做日常，或者在体力快满时自己去换模块。两件事都靠客户端自带的「定时」，所以**客户端要一直开着**（可以最小化）。

## ⏰ 每日托管（定时执行）

想让它每天自己上线把日常做完，用客户端自带的「定时」：

1. 任务列表按这个顺序勾选：启动模拟器 → 打开游戏 → 体力兑换模块 → 自动经验本 → 自动纺锤本 → 自动镜牢 → 领取奖励 → 领取邮件 → 关闭游戏。奖励放在几个本后面，一次领完。
2. **不要勾「结束进程」**：定时由客户端自己触发，客户端关了就不会再启动；它需要一直开着（可以最小化）。
3. 点任务列表右下角的「定时」→「添加定时策略」，选重复日期和开始时间（用的是本机时区，可以加多个时间）。到点后客户端按当前勾选的任务从头跑一遍。游戏每天韩国时间早上 6 点换日，把时间定在换日之后。
4. 镜牢不想每次都打，就在「自动镜牢」的选项里设「镜牢日程」（哪几天打、每天几局）：当天打够后，这个任务会直接结束，不碰游戏。每天不止一局时，把「这次打几局」改成「不指定」，一次开始就把当天的局数打完；默认的 1 是每次开始只打一局。经验本、纺锤本、体力兑换自己记账，当天做过也是直接结束。
5. 全局设置「任务失败后」决定某一项失败时后面的还做不做；托管时如果希望一项失败不影响领奖励，选「继续」。
6. 镜牢如果上次停在本里没打完，排在它前面的日常会先重启一次游戏回到主界面再做（没打完的那局留在游戏服务器上），之后「自动镜牢」接着打。镜牢每局领奖要花模块：每周加成用完后是 5 个；每周重置（周四维护）后加成恢复，游戏里开着加成时第一局会一次用掉三个加成、花 18 个模块。局数按自己的模块来定：模块不够时游戏会拒绝领奖，程序会按取消并说明，奖励留着下次领。

模拟器如果还给别的脚本用，注意错开时间：到点时这里会把 Limbus 切到前台。

## 🔋 体力看守（体力快满时自动上线兑换）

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

<a id="english"></a>

## English

Have it go online every day for the dailies, or convert Enkephalin whenever it is nearly full. Both rely on the client's own schedule, so **keep the client open** (minimised is fine).

### ⏰ Daily hosting (scheduled runs)

To have it go online every day and do the dailies by itself, use the client's own schedule:

1. Tick the task list in this order: launch emulator → open game → Enkephalin into modules → EXP stage → Thread stage → Mirror Dungeon → claim rewards → collect mail → close game. Rewards come after the stages, so one visit claims everything.
2. **Do not tick "end process"**: the schedule is triggered by the client itself, and a client that has exited never starts again; it has to stay open (minimised is fine).
3. Press "Schedule" at the bottom right of the task list → "add a schedule policy", choose the days and the start time (local time zone; several times are possible). At that time the client runs the ticked tasks from the top. The game's day changes at 06:00 Korean time.
4. If the Mirror Dungeon should not be played every time, set "Mirror schedule" in its options (which days, how many runs a day): once the day's runs are done the task ends at once without touching the game. For more than one run a day, set "Runs to play" to "No number", so one start plays all the runs the day owes; with the default of 1 each start plays one. The EXP stage, the Thread stage and the module exchange keep their own books and also end at once when already done that day.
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
