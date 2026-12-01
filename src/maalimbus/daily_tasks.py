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
from . import lux_pages, runner, startup_wait
from .daily_ledger import DailyLedger
from .lux_run import BACK as LUX_BACK, LEDGER
from .vision import Text

STEPS = 45
SECONDS = 180.0
MISSION_LISTS = ('daily', 'weekly', 'seasonal')


class Walk:
    """One task's bounded look-and-press loop."""

    def __init__(self, directory, observer, device, journal, task):
        self.directory, self.observer, self.device, self.journal, self.task = Path(directory), observer, device, journal, task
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

    def press(self, box, label, **note):
        self.journal.record('daily_intent', task=self.task, label=label, box=list(box), **note)
        self.sent += 1
        self.waits = 0
        return runner.one_shot_click(self.device, self.observer, box, label='daily_' + label, journal=self.journal,
                                     deadline=self.deadline, rounds=3, interval=1)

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

    def starting(self):
        """Wait out a game that is still starting; True when this look showed it was."""
        if startup_wait.state(self.texts, self.size) is None:
            return False
        startup_wait.wait(self.observer, self.device, self.journal, self.task)
        # The wait was the game's, not this task's: its own clock starts over.
        self.deadline = time.monotonic() + SECONDS
        self.waits = 0
        return True

    def lost(self, config, **extra):
        """The ending for a page this task cannot start from.

        With a Mirror run open the page belongs to that run: the task leaves it alone,
        books nothing and has not failed, so the list goes on to the Mirror task.
        """
        if not self.sent and pages.mirror_run_open(config):
            return self.result(True, pages.MIRROR_RUN_OPEN, page=self.scene, **extra)
        return self.result(False, 'daily_page_not_recognised', page=self.scene, **extra)

    def toward_main(self):
        """Press the one control that leads back to the main screen, or return False."""
        if lux_pages.page(self.texts, self.size) is not None:
            self.press(pages.scaled(LUX_BACK, self.size), 'luxcavation_back')
            return True
        if pages.season_pass(self.texts, self.size) is not None:
            self.press(pages.scaled(pages.PASS_BACK, self.size), 'pass_back')
            return True
        tab = pages.window_tab(self.texts, self.size)
        if tab is not None and self.scene != 'HOME':
            self.press(tab, 'window_tab')
            return True
        return False


def claim_rewards(config, directory, observer, device, journal, *, now):
    """Claim every lit Pass Mission row (Daily, Weekly, Seasonal), then the Battle Pass rewards."""
    walk = Walk(directory, observer, device, journal, 'claim')
    stages = list(MISSION_LISTS) + ['battle_pass']
    index, tab_opened, last, repeats, claim_presses = 0, False, None, 0, 0
    claimed = dict(missions=0, battle_pass=0, confirms=0)
    for _ in range(STEPS):
        walk.look()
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
            rows = pages.claimable_rows(walk.image(), walk.size)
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
            index, tab_opened = index + 1, False
            continue
        if walk.scene == 'HOME' and pages.main_bar(walk.texts, walk.size):
            walk.press(pages.scaled(pages.HOME_BANNER, walk.size), 'season_pass_banner')
            continue
        if walk.starting() or walk.toward_main():
            continue
        if walk.wait():
            return walk.lost(config, claimed=claimed)
    return walk.result(False, 'daily_step_bound_reached', claimed=claimed)


def collect_mail(config, directory, observer, device, journal, *, now):
    """Open the mailbox, press Claim All when there is mail, close it."""
    walk = Walk(directory, observer, device, journal, 'mail')
    claim_presses, outcome = 0, None
    for _ in range(STEPS):
        walk.look()
        notice = pages.popup(walk.texts, walk.size)
        if notice is not None and notice['confirm'] is not None:
            walk.press(notice['confirm'], 'confirm_' + notice['kind'])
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
        if walk.scene == 'HOME' and pages.main_bar(walk.texts, walk.size):
            walk.press(pages.scaled(pages.MAIL_ICON, walk.size), 'mail_icon')
            continue
        if walk.starting() or walk.toward_main():
            continue
        if walk.wait():
            return walk.lost(config)
    return walk.result(False, 'daily_step_bound_reached')


def assemble_modules(config, directory, observer, device, journal, *, now):
    """Turn the Enkephalin on hand into modules (20 each): open the dialog, take the most, confirm."""
    walk = Walk(directory, observer, device, journal, 'stamina')
    before = after = None
    tab_pressed = maxed = confirmed = False
    for _ in range(STEPS):
        walk.look()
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
            have = bar[0]
            if confirmed or tab_pressed:
                after = have
                made = None if before is None else (before - after) // pages.ENKEPHALIN_PER_MODULE
                if confirmed and before is not None and after < before:
                    DailyLedger(Path(config) / LEDGER).book('stamina', now, proof=Path(directory).name)
                    return walk.result(True, 'modules_assembled', before=before, after=after, modules=made)
                return walk.result(not confirmed, 'not_enough_enkephalin_to_assemble' if not confirmed
                                   else 'enkephalin_unchanged_after_confirm', before=before, after=after)
            if have < pages.ENKEPHALIN_PER_MODULE:
                return walk.result(True, 'not_enough_enkephalin_to_assemble', before=have)
            before = have
            walk.press(bar[2], 'enkephalin_bar', enkephalin=have)
            continue
        if walk.starting() or walk.toward_main():
            continue
        if walk.wait():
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
}


def say(result):
    """The task's ending as one sentence for the log."""
    values = dict(result.get('claimed') or {}, **{k: result.get(k) for k in ('before', 'after', 'modules')})
    text = SAY.get(result.get('reason'))
    if text is None:
        return '%s：%s' % ('已完成' if result.get('passed') else '已停止', result.get('reason'))
    try:
        return text.format(**values)
    except (KeyError, IndexError):
        return text
