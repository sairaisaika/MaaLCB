"""What a task says in the client's log while it runs: one line per thing that happened.

The client keeps the last 500 lines of a list. Until 2026-12-20 a Mirror run printed a
line for every step ("第 4 层第 3 个节点第 12 步 … 观察等待"), so one run could push its own
beginning out of the panel and a fight that had ended still read as going on. This module
tells the same run in events: a fight, a shop visit, a floor, a payout.

It is fed the journal rows as they are written (`Journal.record`), so the live log and
`tools/reports/run_report.py <run>` come from one code path and can only say what the journal
holds. A purchase is named after its verified receipt, never after the press; a fight ends
at the first page that cannot belong to it; a count that was not seen is left out.

The every-step lines of old are the player's own setting (Settings -> Log); `run.log`
keeps every step either way. Nothing here may end a run: `feed` swallows what goes wrong.
"""
from __future__ import annotations

from datetime import datetime

from .stop_sentences import duration, ending

#: Say that the program is still there after this long without a line.
HEARTBEAT_SECONDS = 60
#: Warn after this long without progress, and again after each further STALL_REPEAT. The
#: longest normal gap over the nine stored Mirror runs of 2026-12-10/11 was 185 s; the one
#: run that was stuck in a shop (pi-20261210-122117) passed 300 s at once.
STALL_SECONDS = 300
STALL_REPEAT = 600

BATTLE = frozenset(('BATTLE_HUD', 'BATTLE_PLANNING', 'BATTLE_TIP'))
EVENT = frozenset(('EVENT_DIALOG', 'EVENT_CHOICE', 'EVENT_CHECK', 'EVENT_CHECK_READY', 'EVENT_CHECK_RESULT',
                   'EVENT_RESULT', 'EVENT_RESULT_READY'))
#: Pages that say nothing about where the run is.
PASSING = frozenset((None, 'UNKNOWN', 'UNKNOWN_DIALOG', 'LOADING', 'CUTSCENE', 'TUTORIAL'))
LOST = frozenset(('DEFEAT', 'BATTLE_DEFEAT', 'DEFEAT_SUMMARY'))
#: A page from this set means an event or a shop visit is behind the run.
OUTSIDE = BATTLE | LOST | frozenset((
    'MAP', 'NODE_PANEL', 'NODE_PREVIEW', 'PRE_BATTLE_TEAM', 'THEME_PACKS', 'BATTLE_RESULT', 'BATTLE_VICTORY', 'RUN_CLAIM', 'HOME',
    'DRIVE', 'MIRROR_ENTRY', 'DUNGEON_TEAM', 'LUXCAVATION'))
#: The journal's own housekeeping: written while nothing happens in the game.
HOUSEKEEPING = ('evidence_', 'capture_', 'diagnostic_')

#: Every line, Chinese first. `{at}` is the place in the run ("第 2 局 · 第 4 层第 3 个节点 · ").
TEXT = {
    'goal': ('本次要打 {total} 局。', 'Runs to play: {total}.'),
    'run_new': ('开始第 {run} 局，{team} 号队伍。', 'Run {run} starts with team {team}.'),
    'run_carried': ('接着打没打完的一局：{team} 号队伍，第 {floor} 层。',
                    'Going on with the unfinished run: team {team}, floor {floor}.'),
    'run_gone': ('游戏里已经没有那一局了。', 'The game no longer has that run. '),
    'run_unpaid': ('上一局已经通关，先去领奖。', 'The last run is cleared; claiming its rewards first.'),
    'teams_saved': ('已应用新设置：{teams} 号队伍。', 'New settings applied to these teams: {teams}.'),
    'team_held': ('{team} 号队伍正在打，新的星光从下一局开始用。',
                  'Team {team} is playing; its new starlight is used from the next run.'),
    'at_run': ('第 {run} 局 · ', 'Run {run} · '),
    'at_floor': ('第 {floor} 层 · ', 'Floor {floor} · '),
    'at_node': ('第 {floor} 层第 {node} 个节点 · ', 'Floor {floor}, node {node} · '),
    'battle': ('{at}战斗开始。', '{at}Battle starts.'),
    'battle_again': ('{at}重打这一战。', '{at}Trying this battle again.'),
    'battle_joined': ('{at}接手时正在打一场战斗。', '{at}A battle was already going on.'),
    'battle_done': ('{at}战斗打完：{turns}用时 {time}。', '{at}Battle over: {turns}{time}.'),
    'battle_lost': ('{at}这一战全灭：{turns}用时 {time}。', '{at}Battle lost: {turns}{time}.'),
    'turns': ('{turn} 回合，', '{turn} turns, '),
    'event': ('{at}事件：选了{choices}。', '{at}Event: chose {choices}.'),
    'event_plain': ('{at}事件，已走完。', '{at}Event done.'),
    'choice': ('「{text}」', '"{text}"'),
    'shop': ('{at}进入商店{coins}。', '{at}In the shop{coins}.'),
    'shop_coins': ('，有 {coins} 金币', ' with {coins} coins'),
    'shop_done': ('{at}离开商店：{what}{coins}。', '{at}Left the shop: {what}{coins}.'),
    'bought': ('买了{items}', 'bought {items}'),
    'item': ('「{name}」（{price}）', '"{name}" ({price})'),
    'skill': ('换技能：{sinner}（{price}）', 'replaced a skill of {sinner} ({price})'),
    'fused': ('合成 {n} 次', 'fusions: {n}'),
    'refreshed': ('刷新 {n} 次', 'shelf refreshes: {n}'),
    'unproven': ('没能确认有没有买成：{items}', 'not confirmed: {items}'),
    'nothing': ('没有买东西', 'bought nothing'),
    'coins_moved': ('；金币 {before} → {after}', '; coins {before} -> {after}'),
    'floor_done': ('{at}第 {floor} 层打完{time}', '{at}Floor {floor} cleared{time}'),
    'run_cleared': ('{at}第 {floor} 层打完{time}，这一局通关', '{at}Floor {floor} cleared{time}: the run is won'),
    'took': ('，用时 {time}', ' in {time}'),
    'pack': ('第 {floor} 层选了主题包「{name}」', 'theme pack for floor {floor}: "{name}"'),
    'pack_line': ('{at}第 {floor} 层选了主题包「{name}」。', '{at}Theme pack for floor {floor}: "{name}".'),
    'paid': ('{at}已领取这一局的奖励，{time}{left}。', '{at}Rewards claimed; {time}{left}.'),
    'run_time': ('这一局用时 {time}', 'this run took {time}'),
    'run_time_carried': ('接手后用时 {time}', '{time} since it was taken over'),
    'left': ('，还剩 {n} 局', ', {n} runs to go'),
    'lost_paid': ('{at}这一局没有打完，剩下的奖励已领取，不计入完成局数。',
                  '{at}This run was lost; its rewards are claimed and it is not counted as finished.'),
    'stage': ('进入关卡{level}，{team} 号队伍。', 'Entering the stage{level} with team {team}.'),
    'level': ('（等级 {level}）', ' (level {level})'),
    'resumed': ('程序出了点小问题，正在从现在的位置接着打（第 {attempt} 次，最多 {limit} 次）。',
                'Something went wrong in the program; going on from here (try {attempt} of {limit}).'),
    'restart': ('游戏停在这个任务没法开始的画面，重启一次游戏回到大厅再做。',
                'The game is on a screen this task cannot start from; restarting the game once.'),
    'stopping': ('收到停止，正在收尾。', 'Stop received; finishing up.'),
    'still_battle': ('{at}还在战斗：{turn}已经打了 {time}{wait}。', '{at}Still fighting: {turn}{time} so far{wait}.'),
    'turn': ('第 {turn} 回合，', 'turn {turn}, '),
    'animation': ('，正在等动画播完', ', waiting for the animation'),
    'still_shop': ('{at}还在商店，已经 {time}。', '{at}Still in the shop after {time}.'),
    'still': ('{at}还在运行，现在的画面：{page}。', '{at}Still working; on screen: {page}.'),
    'still_unread': ('{at}还在运行，正在等画面稳定下来。', '{at}Still working; waiting for the screen to settle.'),
    'stalled': ('{at}已经 {time}没有进展，停在：{page}。程序还在试；想停就点「停止任务」。',
                '{at}No progress for {time}; on screen: {page}. The program keeps trying; press Stop Tasks to end it.'),
    'killed': ('{at}没有写下结果：任务没跑完，程序就被关掉了。最后的画面：{page}。',
               '{at}No result was written: the program was closed before the task ended. Last on screen: {page}.'),
    # the end of a task: evidence and logs
    'tidy': ('正在整理诊断截图（通常一两分钟，没有新东西可移时几秒；按「停止任务」可以立刻中断），整理完才交还任务列表。',
             'Tidying the diagnostic screenshots (a minute or two, seconds when nothing is new; Stop Tasks ends it at '
             'once). The task list goes on afterwards.'),
    'tidy_between': ('一局已结束，开下一局前正在整理诊断截图（通常一两分钟；按「停止任务」可以立刻中断）。',
                     'Tidying the diagnostic screenshots before the next run (a minute or two; Stop Tasks ends it at once).'),
    'tidy_stopped': ('已按停止请求中断整理；剩下的留到下次任务结束时继续。',
                     'Tidying stopped as you asked; the rest is left for the end of the next task.'),
    'tidy_left': ('已按停止请求结束本任务；诊断截图留到下次任务结束时再整理。',
                  'Ended as you asked; the screenshots are tidied at the end of the next task.'),
    'tidy_failed': ('诊断截图整理未完成（任务结果不受影响）：{error}',
                    'The screenshots could not be tidied (the task result stands): {error}'),
    'tidied': ('诊断截图整理完成，用时 {time}，腾出 {freed:.2f} GB{released}{trimmed}{left}。',
               'Screenshots tidied in {time}; {freed:.2f} GB freed{released}{trimmed}{left}.'),
    'released': ('运行中已随用随收等待画面截图 {count} 张（{size:.0f} MB），移到了归档。',
                 '{count} waiting-screen screenshots ({size:.0f} MB) went to the archive while the task ran.'),
    'tidied_released': ('，运行中已随用随收 {count} 张', ', {count} already put away while the task ran'),
    'tidied_trimmed': ('，删掉旧归档 {runs} 局（{size:.2f} GB）', ', archives of {runs} old runs deleted ({size:.2f} GB)'),
    'tidied_more': ('；还有 {left} 张留到下次', '; {left} are left for the next time'),
    'archive_notice': ('归档提醒：诊断截图归档已有 {size:.1f} GB，位于 {where}。程序不会删除它；不再需要排查问题时可自行移走或删除。',
                       'The archive of diagnostic screenshots holds {size:.1f} GB in {where}. The program does not delete '
                       'it; move or delete it yourself when you no longer need it.'),
    'logs': ('正在归档旧的运行日志。', 'Archiving old run logs.'),
    'logs_done': ('已归档 {moved} 个旧任务的运行日志（{size:.0f} MB）{left}。',
                  'Archived the run logs of {moved} old tasks ({size:.0f} MB){left}.'),
    'logs_more': ('，还有 {left} 个留到下次', ', {left} are left for the next time'),
    'logs_failed': ('运行日志整理未完成（任务结果不受影响）：{error}',
                    'The run logs could not be archived (the task result stands): {error}'),
    'history_failed': ('运行数据未记录（任务结果不受影响）：{error}',
                       'The numbers of this task were not recorded (the task result stands): {error}'),
    'helpers_missing': ('安装不完整：缺少把点击送进模拟器的组件，游戏会收不到点击。请重新解压完整的安装包。',
                        'The installation is incomplete: the parts that send presses to the emulator are missing, so '
                        'the game would not receive them. Unpack the full package again.'),
    'rescue': ('{why}，正在{what}，接着这一局打（第 {attempt} 次，最多 {limit} 次）。',
               '{why}; {what} and going on with this run (try {attempt} of {limit}).'),
    'rescue_unread': ('画面一直读不清', 'The screen stays unreadable'),
    'rescue_stuck': ('一直卡在同一步', 'Stuck at the same step'),
    'rescue_restart': ('重开游戏', 'restarting the game'),
    'rescue_look': ('重新看一遍画面', 'looking at the screen afresh'),
    'day_not_booked': ('这次打完的镜牢没能记进今天的局数（不影响已经打完的结果）：{error}。用了镜牢日程的话，今天可能会多排一局。',
                       'This Mirror run could not be booked for today (its result stands): {error}. With a Mirror '
                       'schedule, today may get one run too many.'),
    'teams_unset': ('队伍 {teams} 还没有设置：按游戏里的出战顺序上场。可以在「设置」里选它的藏品体系和出战顺序。',
                    'Not set up yet: team {teams}. It plays in the order shown in the game; choose its gift keywords '
                    'and order in the settings.'),
    'run_log_failed': ('这次的 run.log 没能写下来（任务结果不受影响）：{error}',
                       'run.log could not be written (the task result stands): {error}'),
    'pictures': ('识别图：已处理 {done}/{total}', 'Recognition pictures: {done} of {total} done'),
}


def spoken(page, language='zh'):
    """A page as the log names it, without its identifier."""
    from ..screen.page_names import NAMES
    if language == 'zh':
        return NAMES.get(page) or '未识别的画面'
    return 'an unnamed screen' if page in (None, 'UNKNOWN') else str(page).replace('_', ' ').lower()


def _print(text):
    try:
        print(text, flush=True)
    except (OSError, UnicodeError):
        pass        # a closed log pipe must not end a task


class PlayerLog:
    """The log of one task. `feed` takes the journal's rows; the rest is for single lines."""

    def __init__(self, task=None, *, folder=None, language='zh', every_step=False, stop=None, out=_print):
        self.task, self.folder, self.every_step = task, folder, every_step
        self.language = 'zh' if language == 'zh' else 'en'
        self._stop, self._out, self._said = stop, out, set()
        self.now = self.started = None
        self.spoke = self.progress = self.alarmed = self.asked = None
        self.stopping = False
        self.page = None
        # the Mirror run: which one of this task, where in it, and what is open there
        self.total = self.paid = 0
        self.run, self.run_started, self.carried, self.played = 1, None, False, False
        self.opened = False
        self.floor = self.node = self.floor_started = None
        self.entering = self.team_sent = self.lost = False
        self.battle = self.event = self.shop = self.offer = self.pack = self.answer = None

    # -- lines ---------------------------------------------------------------------------

    def text(self, key, **values):
        return TEXT[key][0 if self.language == 'zh' else 1].format(**values)

    def say(self, text):
        self.spoke = self.now
        self._out(text[:1].upper() + text[1:])

    def tell(self, key, **values):
        self.say(self.text(key, **values))

    def once(self, text):
        """A line said once a task, however often the step it belongs to comes round."""
        if text not in self._said:
            self._said.add(text)
            self.say(text)

    def step(self, line):
        """A line of the every-step view; without it the line is only in run.log."""
        if self.every_step:
            self.say('MaaLimbus ' + line)

    def seconds(self):
        """How long the task has run by its journal, or None before the first row."""
        return None if self.started is None else (self.now - self.started).total_seconds()

    def end(self, result):
        """The one line a task ends with (stop_sentences)."""
        floor = self.floor if self.floor is not None and self.floor <= 5 else None
        self.say(ending(result, self.task or result.get('task'), self.seconds(), self.language, self.folder, floor))

    # -- the journal ---------------------------------------------------------------------

    def feed(self, row):
        try:
            self._feed(row)
        except Exception:       # noqa: BLE001 - the log must never be why a run ends
            pass

    def _feed(self, row):
        event, self.now = row['event'], datetime.fromisoformat(row['utc'])
        if self.started is None:
            self.started = self.spoke = self.progress = self.run_started = self.now
        if self._stop is not None and not self.stopping and self._since(self.asked) >= 1:
            self.asked = self.now
            if self._stop():
                self.stopping = True
                self.tell('stopping')
        handler = getattr(self, '_on_' + event, None)
        if handler is not None:
            handler(row)
        if not self.stopping and not event.startswith(HOUSEKEEPING):
            self._idle()

    def _since(self, moment):
        return float('inf') if moment is None else (self.now - moment).total_seconds()

    def _time(self, moment):
        return duration(self._since(moment), self.language)

    def _moved(self):
        self.progress, self.alarmed = self.now, None

    def _idle(self):
        stalled = self._since(self.progress)
        if stalled >= STALL_SECONDS and self._since(self.alarmed) >= STALL_REPEAT:
            self.alarmed = self.now
            self.tell('stalled', at=self.at(), time=self._time(self.progress), page=spoken(self.page, self.language))
        elif self.alarmed is None and self._since(self.spoke) >= HEARTBEAT_SECONDS:
            # After a warning only the next warning speaks: a line a minute over the five
            # hours pi-20261210-122117 was stuck would have filled the whole panel.
            at = self.at()
            if self.battle:
                turn = self.battle['turn']
                waiting = self.page in PASSING
                self.tell('still_battle', at=at, turn=self.text('turn', turn=turn) if turn else '',
                          time=self._time(self.battle['since']), wait=self.text('animation') if waiting else '')
            elif self.shop:
                self.tell('still_shop', at=at, time=self._time(self.shop['since']))
            elif self.page in (None, 'UNKNOWN', 'UNKNOWN_DIALOG'):
                self.tell('still_unread', at=at)
            else:
                self.tell('still', at=at, page=spoken(self.page, self.language))

    def at(self, node=True):
        """Where in the task the run is; empty outside a Mirror run."""
        if self.floor is None:
            return ''
        text = self.text('at_run', run=self.run) if self.total != 1 else ''
        if not node or self.floor > 5:          # five cleared floors: on the way to the payout
            return text
        if self.node:
            return text + self.text('at_node', floor=self.floor, node=self.node)
        return text + self.text('at_floor', floor=self.floor)

    # -- one Mirror run after another ----------------------------------------------------

    def _on_mirror_loop_start(self, row):
        self.page = None
        if self.opened or row.get('stop_page') == 'LUXCAVATION':
            return                  # a loop built again after a crash, or one stage's fight
        self.opened = True
        self.total = int(row.get('run_count') or 0)
        if self.total > 1:
            self.tell('goal', total=self.total)

    def _on_global_build_settings_applied(self, row):
        slots, held = [str(slot) for slot in row.get('slots') or ()], str(row.get('kept_for_the_run') or '')
        if slots:
            text = self.text('teams_saved', teams='、'.join(slots) if self.language == 'zh' else ', '.join(slots))
            if held in slots:
                text += ('' if self.language == 'zh' else ' ') + self.text('team_held', team=held)
            self.say(text)

    def _on_mirror_loop_resumed(self, row):
        self.tell('resumed', attempt=row.get('attempt'), limit=row.get('limit'))

    def _on_mirror_stop_recovery_started(self, row):
        # The fight on screen was not finished: it is entered again, or lost with the restart.
        self.battle = None
        self._moved()
        self.tell('rescue', why=self.text('rescue_unread' if row.get('unread') else 'rescue_stuck'),
                  what=self.text('rescue_restart' if row.get('action') == 'restart_game' else 'rescue_look'),
                  attempt=row.get('attempt'), limit=row.get('limit'))

    def _on_mirror_run_scope_changed(self, row):
        self._leave()
        # A payout, or a floor played here, makes the next run the next number; an old run
        # the game no longer had (expired, given up by hand) does not.
        gone = self.carried and not self.played
        self.run += self.played
        self.run_started, self.carried, self.played = self.now, False, False
        self.floor = self.node = self.floor_started = self.offer = self.pack = None
        self._moved()
        self.say((self.text('run_gone') if gone else '') + self.text('run_new', run=self.run, team=row.get('team')))

    def _on_page_checkpoint(self, row):
        progress = row.get('progress') or {}
        cleared = progress.get('cleared_floors')
        if not isinstance(cleared, list) or not self.opened:
            return
        floor = len(cleared) + 1
        if self.floor is None:
            # The first reading of a run names it; later ones only count its floors.
            self.floor = floor
            if self.run == 1 and not self.played and self.run_started == self.started:
                if progress.get('phase') == 'entered':
                    self.carried = True
                    self.tell(*(('run_unpaid',) if floor > 5 else ('run_carried',)), team=progress.get('team'), floor=floor)
                else:
                    self.tell('run_new', run=self.run, team=progress.get('team'))
            self.floor_started = None if self.carried else self.now
            return
        if floor <= self.floor:
            return
        self._leave()
        took = self.text('took', time=self._time(self.floor_started)) if self.floor_started else ''
        text = self.text('run_cleared' if floor > 5 else 'floor_done', at=self.at(node=False), floor=floor - 1, time=took)
        self.floor, self.node, self.floor_started, self.played = floor, 0, self.now, True
        if self.pack and self.pack[0] == floor:
            text += ('；' if self.language == 'zh' else '; ') + self.text('pack', floor=floor, name=self.pack[1])
            self.pack = None
        self._moved()
        self.say(text + ('。' if self.language == 'zh' else '.'))

    def _on_reward_task_executed(self, row):
        if not row.get('passed'):
            return
        self._leave()
        self._moved()
        self.played = True
        at = self.text('at_run', run=self.run) if self.total != 1 else ''
        if str(row.get('reason')).startswith('lost_run'):
            self.tell('lost_paid', at=at)
            return
        self.paid += 1
        left = self.total - self.paid
        time = self.text('run_time_carried' if self.carried else 'run_time', time=self._time(self.run_started))
        self.tell('paid', at=at, time=time, left=self.text('left', n=left) if left > 0 else '')
        self.floor = self.node = None

    def _on_capture_settle_between_runs(self, row):
        self.spoke = self.now
        self._moved()

    def _on_theme_pack_recommendation(self, row):
        chosen = row.get('chosen') or {}
        if chosen.get('name') and chosen.get('floor'):
            self.offer = (chosen['floor'], chosen['name'])

    # -- what is open at the moment ------------------------------------------------------

    def _on_step_observation(self, row):
        if row.get('scene'):
            self.page = row['scene']

    def _on_step_finished(self, row):
        page, sent = row.get('page'), bool(row.get('dispatched'))
        self.page = page
        if self.battle and page not in BATTLE | EVENT | PASSING:
            self._battle_over(lost=page in LOST)
        if page in OUTSIDE:
            self._event_over()
            self._shop_over()
        if page in BATTLE:
            self._battle_on(submitted=sent and str(row.get('reason')).startswith('start_button'))
        elif page == 'PRE_BATTLE_TEAM':
            self._arrive()
            self.team_sent = self.team_sent or sent
        elif page == 'CUTSCENE' or page in EVENT:
            self._arrive()
            if page in EVENT and not self.battle and self.event is None:
                self.event = []
            if page == 'EVENT_CHOICE' and sent and self.answer and self.event is not None \
                    and self.answer not in self.event[-1:]:
                self.event.append(self.answer)
                self._moved()
        elif page in ('NODE_PANEL', 'NODE_PREVIEW') and sent:
            if not self.entering:
                self._moved()
            self.entering = True
        elif page == 'THEME_PACKS' and sent and self.offer:
            self.pack, self.offer = self.offer, None
            self._moved()
        elif page == 'MAP' and self.pack and self.pack[0] == self.floor:
            # Floor 1 has no floor before it whose end could carry the line.
            self.node, self.floor_started = 0, self.now
            self.tell('pack_line', at=self.at(node=False), floor=self.floor, name=self.pack[1])
            self.pack = None
        elif page == 'FUSION_CONFIRM' and sent and self.shop:
            self.shop['fusing'] = True
        elif page == 'GIFT_GET' and self.shop and self.shop.pop('fusing', None):
            self.shop['fused'] += 1

    def _arrive(self):
        """The node that was entered from the map is on screen now."""
        if self.entering:
            self.entering, self.played = False, True
            if self.node is not None:
                self.node += 1

    def _leave(self):
        if self.battle:
            self._battle_over()
        self._event_over()
        self._shop_over()
        self.entering = False

    def _battle_on(self, submitted=False):
        self._arrive()
        if self.battle is None:
            self._event_over()
            how = 'battle_again' if self.lost else 'battle' if self.team_sent else 'battle_joined'
            # A battle joined in the middle has no turn number until the badge is read.
            self.battle = dict(since=self.now, turn=None if how == 'battle_joined' else 1, read=0, sent=False,
                               moved=False)
            self.team_sent, self.lost, self.played = False, False, True
            self.tell(how, at=self.at())
        if submitted:
            # The badge is often unreadable (two of seven fights of pi-20261210-082542 gave
            # one number at most): a turn submitted after the last one landed is the next.
            if self.battle['moved'] and self.battle['turn']:
                self.battle['turn'] += 1
            self.battle.update(sent=True, moved=False)

    def _battle_over(self, lost=False):
        battle, self.battle, self.lost = self.battle, None, lost
        self.tell('battle_lost' if lost else 'battle_done', at=self.at(), time=self._time(battle['since']),
                  turns=self.text('turns', turn=battle['turn']) if battle['turn'] else '')

    def _on_battle_turn_changed(self, row):
        self._moved()
        self._battle_on()
        turn, seen = str(row.get('turn')), self.battle['turn']
        # The badge overrules the count unless it goes back or jumps: that is a misread digit.
        if turn.isdigit() and self.battle['read'] <= int(turn) <= (seen + 3 if seen else int(turn)):
            self.battle.update(turn=int(turn), read=int(turn), sent=False, moved=False)

    def _on_battle_turn_advanced(self, row):
        self._moved()
        if self.battle:
            self.battle['moved'] = self.battle['moved'] or self.battle['sent']

    def _on_event_option_scores(self, row):
        self.answer = row.get('answer')

    _on_event_choice_moved = _on_cyborg_city_choice = _on_event_option_scores

    def _event_over(self):
        choices, self.event, self.answer = self.event, None, None
        if choices is None:
            return
        named = ('' if self.language == 'zh' else ', ').join(self.text('choice', text=text) for text in choices)
        self.tell('event' if choices else 'event_plain', at=self.at(), choices=named)

    # -- the shop ------------------------------------------------------------------------

    def _on_shop_offers(self, row):
        coins = row.get('currency')
        if self.shop is None:
            self._arrive()
            self.shop = dict(since=self.now, first=coins, coins=coins, bought=[], unproven=[], skills=[], fused=0,
                             refreshed=0, pending=None)
            self.played = True
            self.tell('shop', at=self.at(), coins='' if coins is None else self.text('shop_coins', coins=coins))
            self._moved()
        elif coins is not None and coins != self.shop['coins']:
            self.shop['first'] = coins if self.shop['first'] is None else self.shop['first']
            self.shop['coins'] = coins
            self._moved()

    def _on_shop_purchase_sent(self, row):
        if self.shop:
            self.shop['pending'] = (row.get('gift'), row.get('price'))

    def _on_shop_receipt_verified(self, row):
        if not self.shop:
            return
        if row.get('kind') == 'refresh':
            self.shop['refreshed'] += 1
        elif self.shop['pending']:
            self.shop['bought'].append(self.shop['pending'])
            self.shop['pending'] = None

    def _on_shop_skill_receipt_verified(self, row):
        receipt = row.get('receipt') or {}
        if self.shop:
            self.shop['skills'].append((receipt.get('sinner'), receipt.get('price')))
            if type(receipt.get('coins_after')) is int:
                self.shop['coins'] = receipt['coins_after']
            self._moved()

    def _on_mismatch_accepted_and_continued(self, row):
        if self.shop and self.shop['pending']:
            self.shop['unproven'].append(self.shop['pending'])
            self.shop['pending'] = None

    def _items(self, pairs):
        return ('' if self.language == 'zh' else ', ').join(self.text('item', name=n, price=p) for n, p in pairs)

    def _shop_over(self):
        shop, self.shop = self.shop, None
        if shop is None:
            return
        what = [self.text('bought', items=self._items(shop['bought']))] if shop['bought'] else []
        what += [self.text('skill', sinner=sinner, price=price) for sinner, price in shop['skills']]
        what += [self.text(key, n=shop[key]) for key in ('fused', 'refreshed') if shop[key]]
        if shop['unproven']:
            what.append(self.text('unproven', items=self._items(shop['unproven'])))
        if not shop['bought'] and not shop['unproven']:
            what.insert(0, self.text('nothing'))
        known = None not in (shop['first'], shop['coins'])
        self.tell('shop_done', at=self.at(), what=('；' if self.language == 'zh' else '; ').join(what),
                  coins=self.text('coins_moved', before=shop['first'], after=shop['coins']) if known else '')

    # -- Luxcavation ---------------------------------------------------------------------

    def _on_lux_battle_handed_to_the_loop(self, row):
        level = (row.get('stage') or {}).get('level')
        self.team_sent = True
        self._moved()
        self.tell('stage', level=self.text('level', level=level) if level else '', team=row.get('team'))


def step_line(journal, line):
    """Print a line of the every-step view, or leave it to run.log (the player's setting).

    A loop started outside a task of the client (the harness, a test) has no player log
    and prints as it always did.
    """
    log = getattr(journal, 'player', None)
    if log is None:
        _print('MaaLimbus ' + line)
    else:
        log.step(line)


def task_of(rows, result=None):
    """The task a stored run belongs to, for a journal older than its `task_log` row."""
    if (result or {}).get('task'):
        return result['task']
    for row in rows:
        event = row.get('event')
        if event in ('task_log', 'main_task_stopped', 'lux_intent', 'daily_intent') and row.get('task'):
            return row['task']
        if event == 'mirror_loop_start':
            return 'mirror' if row.get('stop_page') != 'LUXCAVATION' else None
        if event in ('game_open_observed', 'game_launch_intent'):
            return 'open_game'
    return None


def replay(rows, result=None, run=None, language='zh'):
    """`[(time, line)]`: the log a stored run gives, through the code the live task uses.

    Without a result (the program was killed) the last line says so and where it was.
    """
    said = []
    log = PlayerLog(task_of(rows, result), folder=run, language=language,
                    out=lambda text: said.append((log.now, text)))
    for row in rows:
        log.feed(row)
    if result is None:
        log.tell('killed', at=log.at(), page=spoken(log.page, log.language))
    elif result.get('reason') == 'an_earlier_task_in_the_list_failed':
        from .stop_sentences import skipped
        log.say(skipped(log.task, result.get('failed_task'), log.language))
    else:
        log.end(result)
    return said
