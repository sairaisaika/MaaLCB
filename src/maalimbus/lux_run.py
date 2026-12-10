"""One Luxcavation stage: reach the stage list, enter the highest stage, fight, book the day.

The EXP and Thread dailies are the same walk (live by hand, 2026-12-01, EXP stage 10):

    HOME -> Drive -> Luxcavation -> (tab) -> Enter -> [Thread: Level Select -> Enter]
         -> the team page ("TEAMS #n", "To Battle!") -> the battle -> Victory, Confirm
         -> the stage list again, with the stage's module cost taken (26 -> 23)

This module owns the walk up to the team page and the bookkeeping after the fight. The
fight itself is the Mirror loop's own battle handling, handed in as `battle`: a callable
that plays from the team page until the stage list is seen again and returns the loop's
result. A stage is booked in the daily ledger only when that result shows the Victory
page was confirmed.
"""
import re
import time
from pathlib import Path

from . import lux_pages, runner, service_notice, startup_wait, team_navigation
from .daily_ledger import DailyLedger
from .daily_pages import MIRROR_RUN_OPEN, mirror_run_open
from .lux_task import target as menu_target
from .vision import Text, find

LEDGER = 'user-daily-ledger.json'
TASKS = ('experience', 'thread')
#: Inputs one start may send before the fight: menu, tab, stage, level, team row, and room for a re-read.
STEPS = 26
SECONDS = 150.0
#: The back arrow at the stage list's top left prints no text (1920x1080 frame).
BACK = (100, 46, 84, 44)


def _texts(record):
    return [Text(x['text'], tuple(x['box']), x['score']) for x in record.get('ocr', [])]


def owed(config, task, times, now):
    """How many clears of `task` today still owes, by the daily ledger."""
    row = next((r for r in DailyLedger(Path(config) / LEDGER).summary({task: int(times)}, now)['items']
                if r['item'] == task), None)
    return 0 if row is None else row['left']


def shown_team(texts, size):
    """The slot the team page's header shows ("TEAMS #2"), or None."""
    hits = find(texts, r'^TEAMS\s*#\s*\d{1,2}$', (.15, .13, .30, .20), size, .85)
    return int(re.search(r'\d+', hits[0].text).group()) if len(hits) == 1 else None


def team_row(texts, size, slot):
    """The box of a saved team's row in the list on the left, or None when not in view."""
    hits = find(texts, r'^TEAMS\s*#\s*%d$' % slot, (.05, .38, .16, .76), size, .85)
    return list(hits[0].box) if len(hits) == 1 else None


def choose(texts, size, task):
    """The one input a Luxcavation page asks for: ``dict(action, box, reason, ...)``.

    EXP cards stand lowest to highest from the left, so the last card is the highest
    stage; Thread has one open card a day. On Level Select the highest level in view
    is taken. `action` is 'click', 'wait' (the page is not fully read yet) or 'stop'.
    """
    name = lux_pages.page(texts, size)
    if name == 'LUX_LEVEL_SELECT':
        rows = lux_pages.levels(texts, size)
        if not rows:
            return dict(action='wait', reason='lux_level_rows_not_read')
        top = max(rows, key=lambda row: row['level'])
        return dict(action='click', box=top['box'], level=top['level'], cost=top['cost'],
                    reason='the_highest_level_in_the_list_is_entered')
    if name != 'LUXCAVATION':
        return None
    if lux_pages.shown_tab(texts, size) != task:
        box = lux_pages.tab_button(texts, size, task)
        if box is None:
            return dict(action='wait', reason='lux_tab_not_read')
        return dict(action='click', box=box, reason='the_tasks_own_tab_is_opened')
    cards = lux_pages.stages(texts, size)
    if not cards:
        return dict(action='wait', reason='lux_stage_cards_not_read')
    card = cards[-1]
    have = lux_pages.modules(texts, size)
    if card['cost'] is not None and have is not None and have < card['cost']:
        return dict(action='stop', reason='not_enough_enkephalin_modules_for_the_stage',
                    modules=have, cost=card['cost'])
    return dict(action='click', box=card['box'], level=card['level'], cost=card['cost'], modules=have,
                reason='the_highest_open_stage_is_entered')


def won(result):
    """Whether the loop's result shows the Victory page was reached and the list came back.

    The loop's last step is the handoff on the stage list (`stopped` is
    stop_page_reached). A run whose every step passed reports the reason
    window_steps_passed, not that step's own reason: live pi-20261201-022339 won its
    Thread stage, came back to the list and was not booked because only the reason was
    looked at.
    """
    steps = (result or {}).get('steps') or []
    last = steps[-1] if steps else {}
    back = ((result or {}).get('reason') == 'stop_page_reached'
            or last.get('stopped') == 'stop_page_reached' or last.get('handoff') is True)
    return bool(back and any(step.get('page_before') == 'BATTLE_VICTORY' for step in steps))


def run(config, directory, observer, device, journal, task, build, battle, *, now, times=1, rebind=None,
        restart=None):
    """Play one clear of `task` if today still owes one. Returns the task's result.

    `rebind`, when given, returns a fresh `(observer, device)` for the one press after
    the fight: the pair made before it does not outlive the loop that fought.
    `restart`, when given, stops the game and starts it again (`game_restart.restart`);
    it is used once, before anything was pressed, for a page the task cannot start from.
    """
    if task not in TASKS:
        raise ValueError('Unknown Lux task')
    config, directory = Path(config), Path(directory)
    left = owed(config, task, times, now)
    base = dict(task=task, team=build.slot, verified_clear=False)
    if left <= 0:
        journal.record('lux_already_done_today', task=task, times=times, input_sent=False)
        return dict(base, passed=True, reason='lux_done_today', input_sent=False, clicks_sent=0)
    deadline = time.monotonic() + SECONDS
    sent = 0
    entered = None

    def stop(reason, **extra):
        journal.record('lux_stopped', task=task, reason=reason, input_sent=bool(sent), **extra)
        return dict(base, passed=False, reason=reason, input_sent=bool(sent), clicks_sent=sent, **extra)

    def lost(reason, page):
        """A page this task did not open itself: with a Mirror run open it is that run's.

        Without this the team page of a Mirror battle would be taken for the stage's
        own and the fight handed to the loop as a Luxcavation clear.
        """
        if not sent and mirror_run_open(config):
            journal.record('lux_left_for_the_mirror_run', task=task, page=page, input_sent=False)
            return dict(base, passed=True, reason=MIRROR_RUN_OPEN, input_sent=False, clicks_sent=0, page=page)
        return stop(reason, page=page)

    restarted = False

    def start_over(page):
        """Restart the game for a page this task cannot start from; True when it did."""
        nonlocal restarted, deadline, waits, observer, device
        if sent or restarted or restart is None:
            return False
        restarted = True
        journal.record('lux_restart_intent', task=task, page=page, input_sent=False)
        if not restart():
            return False
        if rebind is not None:
            # The pair made before the restart does not outlive it (daily_tasks.Walk).
            observer, device = rebind()
        startup_wait.wait(observer, device, journal, task)
        if rebind is not None:
            # The title screen can outlast the pair's own clock: live pi-20261210-050824
            # waited 73 s for HOME, and the first press there timed out at once, which
            # stopped a whole scheduled list with ten Mirror runs behind it.
            observer, device = rebind()
        deadline = time.monotonic() + SECONDS
        waits = 0
        return True

    def press(box, label, **note):
        nonlocal sent
        journal.record('lux_intent', task=task, label=label, box=list(box), **note)
        sent += 1
        return runner.one_shot_click(device, observer, box, label='lux_' + label, journal=journal,
                                     deadline=deadline, rounds=3, interval=1)

    waits = 0
    browsing = {}
    for _ in range(STEPS):
        record = runner.observe(observer, deadline)
        scene = record.get('scene')
        size = tuple(record.get('size') or (1920, 1080))
        texts = _texts(record)
        notice = service_notice.known_service_notice(texts, size)
        if notice is not None:
            # Maintenance, a client update, a shutdown: nothing to press and no stage today.
            return stop(service_notice.ENDINGS[notice['kind']], page=scene, notice=notice['kind'],
                        resume=notice.get('resume_text'))
        if not sent and startup_wait.state(texts, size) is not None:
            # The game is still starting (the list began with it closed): wait it out,
            # then give the walk its own clock back.
            startup_wait.wait(observer, device, journal, task)
            deadline = time.monotonic() + SECONDS
            continue
        if scene == 'PRE_BATTLE_TEAM' and not sent and mirror_run_open(config):
            if start_over(scene):
                continue
            return lost('lux_unexpected_page', scene)
        if scene == 'PRE_BATTLE_TEAM':
            shown = shown_team(texts, size)
            if shown != build.slot:
                row = team_row(texts, size, build.slot)
                if shown is not None and row is None:
                    # The saved team's row is out of view: the list keeps where it was
                    # last scrolled to. Live pi-20261210-044528: after "read the team
                    # orders" had walked ten teams the list showed #7..#10, team 2 was
                    # wanted, and the stage stopped a whole scheduled list (ten Mirror
                    # runs behind it). The list is dragged the way the Mirror task and
                    # the order reader drag it (team_navigation.browse).
                    step = team_navigation.browse(texts, size, build.slot, browsing)
                    if step.get('start'):
                        x, y, w, h = step['start']
                        journal.record('lux_intent', task=task, label='team_list_drag', slot=build.slot, shown=shown,
                                       direction=step.get('direction'), rows=step.get('rows'))
                        sent += 1
                        runner.one_shot_swipe(device, observer, [x + w // 2, y + h // 2, step['to'][0], step['to'][1], 600],
                                              label='lux_team_list', journal=journal, deadline=deadline, rounds=2,
                                              interval=1.0)
                        continue
                    if step.get('reason') in ('team_list_search_stalled', 'team_list_search_budget_exhausted',
                                              'saved_team_slot_invalid'):
                        return stop('lux_saved_team_not_reachable_on_the_team_page', shown=shown, wanted=build.slot,
                                    search=step.get('reason'), rows=step.get('rows'))
                if shown is None or row is None:
                    waits += 1
                    if waits > 3:
                        return stop('lux_saved_team_not_reachable_on_the_team_page', shown=shown, wanted=build.slot)
                    time.sleep(1.0)
                    continue
                press(row, 'team_row', slot=build.slot, shown=shown)
                continue
            journal.record('lux_battle_handed_to_the_loop', task=task, team=build.slot, stage=entered,
                           input_sent=False)
            result = battle(build.slot)
            clicks = sent + int((result or {}).get('clicks_sent') or 0)
            if not won(result):
                DailyLedger(config / LEDGER).fail(task, now, (result or {}).get('reason') or 'lux_battle_not_won')
                journal.record('lux_stopped', task=task, reason=(result or {}).get('reason'), input_sent=True)
                return dict(base, passed=False, reason=(result or {}).get('reason') or 'lux_battle_not_won',
                            input_sent=True, clicks_sent=clicks, stage=entered, battle=_brief(result))
            done = DailyLedger(config / LEDGER).book(task, now, proof=directory.name)
            journal.record('lux_clear_booked', task=task, done_today=done, stage=entered, input_sent=False)
            # Leave the stage list for Drive: the next task may be one that only waits on
            # this page (the Mirror loop does). The clear is booked whatever this does.
            # Live 2026-12-01 (pi-20261201-190312 and -191217): both clears were booked and
            # the back arrow was never pressed. The device bound before the fight was dead
            # after it ("access violation reading ..."), and the walk's own clock, set
            # before a six-minute fight, had run out. The Mirror task that followed found
            # the stage list and stopped on page_unreadable_after_waiting.
            try:
                if rebind is not None:
                    observer, device = rebind()
                deadline = time.monotonic() + 45.0
                left_for = press(list(BACK), 'back_to_drive')['settled'].get('scene')
            except (ValueError, KeyError, OSError, RuntimeError, TimeoutError) as error:
                left_for = None
                journal.record('lux_back_not_sent', task=task, error=str(error)[:120])
            clicks = sent + int((result or {}).get('clicks_sent') or 0)
            return dict(base, passed=True, reason='lux_stage_cleared', verified_clear=True, input_sent=True,
                        clicks_sent=clicks, stage=entered, done_today=done, page_after=left_for,
                        battle=_brief(result))
        if scene in ('LUXCAVATION', 'LUX_LEVEL_SELECT'):
            decision = choose(texts, size, task)
            if decision is None or decision['action'] == 'wait':
                waits += 1
                if waits > 3:
                    return stop((decision or {}).get('reason') or 'lux_page_not_read')
                time.sleep(1.0)
                continue
            if decision['action'] == 'stop':
                return stop(decision['reason'], modules=decision.get('modules'), cost=decision.get('cost'))
            if decision.get('level') is not None:
                entered = dict(level=decision['level'], cost=decision.get('cost'), modules=decision.get('modules'))
            press(decision['box'], decision['reason'], **{k: decision[k] for k in ('level', 'cost') if k in decision})
            continue
        if scene == 'DRIVE':
            # The caption is read enlarged by the agent (drive_menu_native.repair).
            from .drive_menu_native import LUX_BAND, LUX_CAPTION
            captions = find(texts, LUX_CAPTION, LUX_BAND, size, .85)
            if not captions:
                waits += 1
                if waits > 3:
                    return stop('lux_menu_control_missing', page=scene)
                time.sleep(1.0)
                continue
            press(list(max(captions, key=lambda t: t.score).box), 'menu_drive')
            continue
        if scene == 'HOME':
            try:
                box, _successor = menu_target(record)
            except ValueError as error:
                return stop('lux_menu_control_missing', error=str(error), page=scene)
            press(box, 'menu_home')
            continue
        if scene in ('LOADING', 'UNKNOWN'):
            waits += 1
            if waits > 6:
                if start_over(scene):
                    continue
                return lost('lux_page_never_became_readable', scene)
            time.sleep(1.5)
            continue
        if start_over(scene):
            continue
        return lost('lux_unexpected_page', scene)
    return stop('lux_step_bound_reached')


def _brief(result):
    """The few fields of the loop's result a reader of the task's own result wants."""
    result = result or {}
    return dict(reason=result.get('reason'), passed=result.get('passed'),
                steps=len(result.get('steps') or []), clicks_sent=result.get('clicks_sent'))
