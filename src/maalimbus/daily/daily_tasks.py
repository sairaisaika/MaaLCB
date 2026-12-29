"""The small dailies: claim the season pass rewards, collect mail, assemble Enkephalin Modules.

Each is a bounded walk over pages `daily_pages` reads: look, press the one control the
page asks for, look again. They start from the main screen, Drive or the Luxcavation
stage list and leave the game on the main screen. None of them spends anything but
Enkephalin (into modules, which is what the game keeps it as).

Walked by hand on 2026-12-01: pressing a lit mission row claimed it at once (pass level
286 -> 287), "Claim All" on the Battle Pass tab answered with "Rewards Acquired" and a
Confirm and then disappeared, the mailbox said "No mail in storage.".
"""
import time
from pathlib import Path

from . import daily_pages as pages
from . import lux_pages
from ..mirror import runner
from ..screen import service_notice
from ..device import startup_wait
from .daily_ledger import DailyLedger
from .lux_run import BACK as LUX_BACK, LEDGER
from ..screen.vision import Text

STEPS = 45
SECONDS = 180.0
MISSION_LISTS = ('daily', 'weekly', 'seasonal')
#: How many presses in a row may try to lead back to the main screen, or to open the
#: task's own page from it, before the page counts as one this task cannot leave (a
#: notice lying over the main screen: the bar behind it still reads).
HOMEWARD_PRESSES = 4
#: How many pages one mission list is dragged up while its tab still carries the badge.
MISSION_SCROLLS = 3


class Walk:
    """One task's bounded look-and-press loop."""

    def __init__(self, directory, observer, device, journal, task, restart=None, rebind=None):
        self.directory, self.observer, self.device, self.journal, self.task = Path(directory), observer, device, journal, task
        #: A callable that stops the game and starts it again (`game_restart.restart`),
        #: or None; used at most once, see `start_over`.
        self.restart, self.restarted = restart, False
        #: A callable that returns a fresh `(observer, device)` for after the restart.
        #: Live 2026-12-03 03:34 (pi-20261203-033405): the game was restarted, the title
        #: screen came, and the press on "TOUCH TO START" through the pair made before
        #: the restart raised "access violation"; the same had happened to the press
        #: after a Luxcavation fight, and a fresh pair cured it there.
        self.rebind = rebind
        #: Presses that only tried to reach the main screen or to open the task's page
        #: from it, in a row; and whether the task has pressed anything on its own page.
        self.homeward, self.started = 0, False
        self.deadline = time.monotonic() + SECONDS
        self.sent = 0
        self.waits = 0
        self.record = None

    def look(self):
        self.record = runner.observe(self.observer, self.deadline)
        self.scene = self.record.get('scene')
        self.size = tuple(self.record.get('size') or (1920, 1080))
        self.texts = [Text(x['text'], tuple(x['box']), x['score']) for x in self.record.get('ocr', [])]
        return self

    def image(self):
        import cv2
        return cv2.imread(str(runner.frame_file(self.directory).with_suffix('.png')))

    def press(self, box, label, homeward=False, **note):
        self.journal.record('daily_intent', task=self.task, label=label, box=list(box), **note)
        self.sent += 1
        self.waits = 0
        if homeward:
            self.homeward += 1
        else:
            self.homeward, self.started = 0, True
        return runner.one_shot_click(self.device, self.observer, box, label='daily_' + label, journal=self.journal,
                                     deadline=self.deadline, rounds=3, interval=1)

    def entry(self, box, label, **note):
        """Press the control that opens this task's own page from the main screen.

        False, and nothing pressed, once it has been pressed `HOMEWARD_PRESSES` times in
        a row and the page it opens never came: something lies over the main screen.
        """
        if self.homeward >= HOMEWARD_PRESSES:
            return False
        self.press(box, label, homeward=True, **note)
        return True

    def scroll(self, parts, label, **note):
        """One drag `(x1, y1, x2, y2, duration_ms)`, recorded like a press."""
        self.journal.record('daily_intent', task=self.task, label=label, swipe=list(parts), **note)
        self.sent += 1
        self.waits = 0
        self.homeward, self.started = 0, True
        return runner.one_shot_swipe(self.device, self.observer, parts, label='daily_' + label, journal=self.journal,
                                     deadline=self.deadline, rounds=2, interval=1)

    def wait(self, limit=5, seconds=1.5):
        """Count one unread page; True when the page has been unread too often."""
        self.waits += 1
        if self.waits > limit:
            return True
        time.sleep(seconds)
        return False

    def result(self, passed, reason, **extra):
        self.journal.record('daily_finished' if passed else 'daily_stopped', task=self.task, reason=reason,
                            input_sent=bool(self.sent), **extra)
        return dict(task=self.task, passed=passed, reason=reason, input_sent=bool(self.sent),
                    clicks_sent=self.sent, verified_clear=False, **extra)

    def service(self, **extra):
        """The task's ending when a notice of the game's service lies over the page, or None.

        Maintenance, a client update, a shutdown: nothing this task can do and nothing
        it presses. The ending carries the game's own line about when to come back.
        """
        notice = service_notice.known_service_notice(self.texts, self.size)
        if notice is None:
            return None
        return self.result(False, service_notice.ENDINGS[notice['kind']], page=self.scene, notice=notice['kind'],
                           resume=notice.get('resume_text'), **extra)

    def starting(self):
        """Wait out a game that is still starting; True when this look showed it was."""
        seen = startup_wait.state(self.texts, self.size)
        if seen is None or seen['kind'] == 'service':
            return False
        startup_wait.wait(self.observer, self.device, self.journal, self.task)
        # The wait was the game's, not this task's: its own clock starts over.
        self.deadline = time.monotonic() + SECONDS
        self.waits = 0
        return True

    def start_over(self):
        """Restart the game for a page this task cannot start from; True when it did.

        Once per task, and only before the task has pressed anything of its own: a page
        it reached by its own presses is its own failure, not somewhere the game was
        left. Presses that only tried to lead back to the main screen do not count.
        """
        if self.started or self.restarted or self.restart is None:
            return False
        self.restarted = True
        self.journal.record('daily_restart_intent', task=self.task, page=self.scene, input_sent=False)
        if not self.restart():
            return False
        if self.rebind is not None:
            self.observer, self.device = self.rebind()
        # The first frames after a start are black, then the logo: the wait takes both.
        startup_wait.wait(self.observer, self.device, self.journal, self.task)
        self.deadline = time.monotonic() + SECONDS
        self.waits = self.homeward = 0
        return True

    def lost(self, config, **extra):
        """The ending for a page this task cannot start from, after `start_over`.

        With a Mirror run open the page belongs to that run: the task leaves it alone,
        books nothing and has not failed, so the list goes on to the Mirror task.
        """
        if not self.started and pages.mirror_run_open(config):
            return self.result(True, pages.MIRROR_RUN_OPEN, page=self.scene, **extra)
        return self.result(False, 'daily_page_not_recognised', page=self.scene, **extra)

    def toward_main(self):
        """Press the one control that leads back to the main screen, or return False.

        After `HOMEWARD_PRESSES` such presses in a row the page is one they do not
        leave (a notice over the bar reads like the bar): the answer is False, and the
        caller's count of unread pages leads to `start_over`.
        """
        if self.homeward >= HOMEWARD_PRESSES:
            return False
        if lux_pages.page(self.texts, self.size) is not None:
            self.press(pages.scaled(LUX_BACK, self.size), 'luxcavation_back', homeward=True)
            return True
        if pages.season_pass(self.texts, self.size) is not None:
            self.press(pages.scaled(pages.PASS_BACK, self.size), 'pass_back', homeward=True)
            return True
        tab = pages.window_tab(self.texts, self.size)
        if tab is not None and self.scene != 'HOME':
            self.press(tab, 'window_tab', homeward=True)
            return True
        return False


def claim_rewards(config, directory, observer, device, journal, *, now, restart=None, rebind=None):
    """Claim every lit Pass Mission row (Daily, Weekly, Seasonal), then the Battle Pass rewards."""
    walk = Walk(directory, observer, device, journal, 'claim', restart, rebind)
    stages = list(MISSION_LISTS) + ['battle_pass']
    index, tab_opened, last, repeats, claim_presses, scrolls = 0, False, None, 0, 0, 0
    claimed = dict(missions=0, battle_pass=0, confirms=0)
    for _ in range(STEPS):
        walk.look()
        ended = walk.service(claimed=claimed)
        if ended is not None:
            return ended
        notice = pages.popup(walk.texts, walk.size)
        if notice is not None:
            if notice['confirm'] is None:
                if walk.wait():
                    return walk.result(False, 'reward_notice_confirm_not_read', claimed=claimed)
                continue
            walk.press(notice['confirm'], 'confirm_' + notice['kind'])
            claimed['confirms'] += 1
            continue
        season = pages.season_pass(walk.texts, walk.size)
        if season is not None:
            if index >= len(stages):
                walk.press(pages.scaled(pages.PASS_BACK, walk.size), 'pass_back')
                DailyLedger(Path(config) / LEDGER).book('rewards', now, proof=Path(directory).name)
                return walk.result(True, 'pass_rewards_claimed' if claimed['missions'] or claimed['battle_pass']
                                   else 'nothing_to_claim_on_the_pass', claimed=claimed)
            stage = stages[index]
            shown = pages.missions_shown(walk.texts, walk.size)
            if stage == 'battle_pass':
                if shown:
                    walk.press(season['battle_pass'], 'battle_pass_tab')
                    continue
                box = pages.claim_all(walk.texts, walk.size)
                if box is not None and claim_presses < 3:
                    claim_presses += 1
                    claimed['battle_pass'] += 1
                    walk.press(box, 'battle_pass_claim_all')
                    continue
                index += 1
                continue
            if not shown:
                walk.press(season['missions'], 'missions_tab')
                continue
            if not tab_opened:
                tab_opened = True
                walk.press(pages.scaled(pages.SIDE_TABS[stage], walk.size), 'missions_' + stage)
                continue
            image = walk.image()
            rows = pages.claimable_rows(image, walk.size)
            if rows:
                key = (stage, rows[0][1])
                repeats = repeats + 1 if key == last else 1
                if repeats > 2:
                    return walk.result(False, 'a_lit_mission_row_stayed_lit_after_two_presses', list=stage, claimed=claimed)
                if key != last:
                    claimed['missions'] += 1
                last = key
                walk.press(rows[0], 'mission_row', list=stage)
                continue
            if pages.tab_lit(image, walk.size, stage):
                # No lit row among the five in view, and the tab still carries its badge:
                # the rest are further down (the Seasonal list is longer than a page).
                if scrolls < MISSION_SCROLLS:
                    scrolls += 1
                    last = None
                    walk.scroll([round(value * walk.size[0] / 1920) for value in pages.MISSION_SCROLL[:4]]
                                + [pages.MISSION_SCROLL[4]], 'missions_scroll', list=stage, page=scrolls)
                    continue
                claimed.setdefault('tabs_left_lit', []).append(stage)
            index, tab_opened, scrolls = index + 1, False, 0
            continue
        if (walk.scene == 'HOME' and pages.main_bar(walk.texts, walk.size)
                and walk.entry(pages.scaled(pages.HOME_BANNER, walk.size), 'season_pass_banner')):
            continue
        if walk.starting() or walk.toward_main():
            continue
        if walk.wait():
            if walk.start_over():
                continue
            return walk.lost(config, claimed=claimed)
    return walk.result(False, 'daily_step_bound_reached', claimed=claimed)


def collect_mail(config, directory, observer, device, journal, *, now, restart=None, rebind=None):
    """Open the mailbox, press Claim All when there is mail, close it."""
    walk = Walk(directory, observer, device, journal, 'mail', restart, rebind)
    claim_presses, outcome, confirms = 0, None, 0
    for _ in range(STEPS):
        walk.look()
        ended = walk.service()
        if ended is not None:
            return ended
        notice = pages.popup(walk.texts, walk.size)
        if notice is not None and notice['confirm'] is not None:
            walk.press(notice['confirm'], 'confirm_' + notice['kind'])
            continue
        confirm = pages.lone_confirm(walk.texts, walk.size) if claim_presses else None
        if confirm is not None and confirms < 3:
            # What "Claim All" answered with, whatever its title.
            confirms += 1
            walk.press(confirm, 'confirm_mail_claimed')
            continue
        box = pages.mailbox(walk.texts, walk.size)
        if box is not None:
            if not box['empty'] and box['claim_all'] is not None and claim_presses < 2:
                claim_presses += 1
                walk.press(box['claim_all'], 'mail_claim_all')
                continue
            if box['close'] is None:
                if walk.wait():
                    return walk.result(False, 'mailbox_close_not_read')
                continue
            outcome = 'mail_claimed' if claim_presses and box['empty'] else (
                'no_mail_in_storage' if box['empty'] else 'mail_left_after_claim_all')
            walk.press(box['close'], 'mail_close')
            return walk.result(outcome != 'mail_left_after_claim_all', outcome, claim_all_presses=claim_presses)
        if (walk.scene == 'HOME' and pages.main_bar(walk.texts, walk.size)
                and walk.entry(pages.scaled(pages.MAIL_ICON, walk.size), 'mail_icon')):
            continue
        if walk.starting() or walk.toward_main():
            continue
        if walk.wait():
            if walk.start_over():
                continue
            return walk.lost(config)
    return walk.result(False, 'daily_step_bound_reached')


def assemble_modules(config, directory, observer, device, journal, *, now, restart=None, rebind=None):
    """Turn the Enkephalin on hand into modules (20 each): open the dialog, take the most, confirm."""
    walk = Walk(directory, observer, device, journal, 'stamina', restart, rebind)
    before = after = limit = None
    tab_pressed = maxed = confirmed = False
    for _ in range(STEPS):
        walk.look()
        ended = walk.service(before=before)
        if ended is not None:
            return ended
        dialog = pages.charge(walk.texts, walk.size)
        if dialog is not None:
            if confirmed or dialog['insufficient']:
                if dialog['cancel'] is not None:
                    walk.press(dialog['cancel'], 'charge_cancel')
                    continue
                if walk.wait():
                    return walk.result(False, 'charge_dialog_cancel_not_read', before=before)
                continue
            if not tab_pressed and dialog['modules_tab'] is not None:
                tab_pressed = True
                walk.press(dialog['modules_tab'], 'charge_modules_tab')
                continue
            if not maxed:
                maxed = True
                walk.press(pages.scaled(pages.CHARGE_MAX, walk.size), 'charge_most')
                continue
            if dialog['confirm'] is None:
                if walk.wait():
                    return walk.result(False, 'charge_dialog_confirm_not_read', before=before)
                continue
            confirmed = True
            walk.press(dialog['confirm'], 'charge_confirm', enkephalin=before)
            continue
        bar = pages.enkephalin(walk.texts, walk.size) if pages.main_bar(walk.texts, walk.size) else None
        if bar is not None:
            have, limit = bar[0], bar[1]
            if confirmed or tab_pressed:
                after = have
                made = None if before is None else (before - after) // pages.ENKEPHALIN_PER_MODULE
                if confirmed and before is not None and after < before:
                    DailyLedger(Path(config) / LEDGER).book('stamina', now, proof=Path(directory).name)
                    return walk.result(True, 'modules_assembled', before=before, after=after, modules=made,
                                       limit=limit)
                return walk.result(not confirmed, 'not_enough_enkephalin_to_assemble' if not confirmed
                                   else 'enkephalin_unchanged_after_confirm', before=before, after=after, limit=limit)
            if have < pages.ENKEPHALIN_PER_MODULE:
                return walk.result(True, 'not_enough_enkephalin_to_assemble', before=have, limit=limit)
            before = have
            if walk.entry(bar[2], 'enkephalin_bar', enkephalin=have):
                continue
        if walk.starting() or walk.toward_main():
            continue
        if walk.wait():
            if walk.start_over():
                continue
            return walk.lost(config)
    return walk.result(False, 'daily_step_bound_reached', before=before)


RUNNERS = {'claim': claim_rewards, 'mail': collect_mail, 'stamina': assemble_modules}


#: One line for the task log, in the user's language, per ending.
SAY = {
    'pass_rewards_claimed': '通行证奖励已领取：任务 {missions} 条，Battle Pass 领取 {battle_pass} 次。',
    'nothing_to_claim_on_the_pass': '通行证上没有可领取的奖励。',
    'mail_claimed': '邮件已全部领取。',
    'no_mail_in_storage': '邮箱里没有邮件。',
    'mail_left_after_claim_all': '点了 Claim All 之后邮箱里还有邮件，请手动看一下。',
    'modules_assembled': '脑啡肽 {before} → {after}，兑换了 {modules} 个模块。',
    'not_enough_enkephalin_to_assemble': '脑啡肽不足 20，今天这次不兑换。',
    pages.MIRROR_RUN_OPEN: '游戏正停在一局没打完的镜牢里，这个任务这次不做，也不算失败；等「自动镜牢」把这局打完再做。',
    'server_scheduled_maintenance': '游戏服务器正在例行维护，这次没有做；维护结束后再运行。',
    'game_client_update_required': '游戏提示客户端需要更新，这次没有做；请先在模拟器里把游戏更新到最新版本。',
    'the_game_says_it_cannot_be_operated_and_is_shutting_down': '游戏提示当前无法操作并即将关闭，这次没有做。',
    'the_game_asks_to_be_restarted_to_download_an_update': '游戏提示需要重启来下载更新，这次没有做；请手动重启游戏完成下载。',
    'the_game_asks_to_download_data_first': '游戏要先下载更新数据（画面上问 Close / Confirm），下不下载由你决定，这次没有点；'
                                            '在游戏里点 Confirm，下载完成后再运行。',
    'the_game_is_downloading_data': '游戏正在下载更新数据，这次没有做；等下载完成后再运行。',
}


#: The same endings for a client that is not set to Chinese.
SAY_EN = {
    'pass_rewards_claimed': 'Pass rewards claimed: {missions} missions, {battle_pass} Battle Pass claims.',
    'nothing_to_claim_on_the_pass': 'Nothing to claim on the pass.',
    'mail_claimed': 'All mail is claimed.',
    'no_mail_in_storage': 'The mailbox is empty.',
    'mail_left_after_claim_all': 'Some mail is still there after Claim All; please look at it yourself.',
    'modules_assembled': 'Enkephalin {before} -> {after}, {modules} modules assembled.',
    'not_enough_enkephalin_to_assemble': 'Less than 20 Enkephalin, so nothing was assembled today.',
    pages.MIRROR_RUN_OPEN: 'The game is inside an unfinished Mirror run, so this was left out (not an error); '
                           'run it after "Mirror Dungeon" has finished that run.',
    'server_scheduled_maintenance': 'The game server is under maintenance, so nothing was done; run it again afterwards.',
    'game_client_update_required': 'The game asks for a client update, so nothing was done; '
                                   'update the game in the emulator first.',
    'the_game_says_it_cannot_be_operated_and_is_shutting_down': 'The game says it cannot be used now and is closing, '
                                                                'so nothing was done.',
    'the_game_asks_to_be_restarted_to_download_an_update': 'The game asks to be restarted for a download, so nothing '
                                                           'was done; restart it yourself and let it download.',
    'the_game_asks_to_download_data_first': 'The game wants to download data first (Close / Confirm). That is your '
                                            'choice, so nothing was pressed; press Confirm in the game and run this '
                                            'again after the download.',
    'the_game_is_downloading_data': 'The game is downloading data, so nothing was done; run it again afterwards.',
}


def say(result, language='zh'):
    """The task's ending as one sentence for the log."""
    chinese = language == 'zh'
    values = dict(result.get('claimed') or {}, **{k: result.get(k) for k in ('before', 'after', 'modules')})
    text = (SAY if chinese else SAY_EN).get(result.get('reason'))
    if text is None:
        done = ('已完成', '已停止') if chinese else ('Done', 'Stopped')
        return ('%s：%s' if chinese else '%s: %s') % (done[0 if result.get('passed') else 1], result.get('reason'))
    try:
        text = text.format(**values)
    except (KeyError, IndexError):
        pass
    if result.get('resume'):
        text += ('游戏的提示：%s。' if chinese else ' The game says: %s.') % str(result['resume']).rstrip('.')
    left = (result.get('claimed') or {}).get('tabs_left_lit')
    if left:
        if chinese:
            names = dict(daily='每日', weekly='每周', seasonal='赛季')
            text += '「%s」任务标签上还亮着红点，翻了 %d 页也没找到可领的行，请手动看一下。' % (
                '、'.join(names.get(name, name) for name in left), MISSION_SCROLLS)
        else:
            text += (' The red dot on the %s missions is still lit and no row to claim was found on %d pages; '
                     'please look at it yourself.' % (' and '.join(left), MISSION_SCROLLS))
    return text
