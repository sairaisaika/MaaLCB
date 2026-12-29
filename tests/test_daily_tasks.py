"""The small dailies: what each presses on each page.

The pages were walked by hand on 2026-12-01 and are retyped here from the OCR of that
day's screenshots: the main screen, the season pass (Pass Missions with two lit rows,
then the Battle Pass tab with "Claim All", then "Rewards Acquired"), the mailbox with
no mail, and Charge Enkephalin with too little Enkephalin. The lit rows are drawn.
"""
from datetime import datetime, timezone

import numpy as np

from maalimbus.daily import daily_pages as pages
from maalimbus.daily import daily_tasks
from maalimbus.mirror import runner
from maalimbus.daily.daily_ledger import DailyLedger
from maalimbus.screen.vision import Text
from patching import patch_loop

SIZE = (1920, 1080)
NOW = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
BAR = [('Window', (1188, 968, 92, 32), .998), ('Sinners', (1308, 968, 90, 28), .999), ('Drive', (1438, 968, 68, 28), .996),
       ('Inventory', (910, 1004, 110, 22), .999), ('LUNACY', (800, 950, 64, 28), .99)]
MAIN = BAR + [('23/147', (542, 990, 82, 36), .988), ('Copy', (404, 196, 76, 42), .999)]
PASS = [('Battle Pass', (264, 63, 174, 40), 1.0), ('Pass Missions', (470, 71, 174, 26), .999),
        ('Pass Level', (1362, 815, 100, 28), .98), ('287', (1372, 843, 86, 64), .999)]
MISSIONS = PASS + [('Assemble 1 Enkephalin Module(', (624, 301, 366, 28), .976), ('CLEAR', (894, 305, 164, 94), .995),
                   ('Clear EXP Luxcavation 1 time(s)', (622, 434, 364, 28), .977),
                   ('Clear Thread Luxcavation 1 time(s)', (622, 565, 396, 28), .981),
                   ('Defeat10 enemies', (616, 823, 226, 36), .997)]
BATTLE_PASS = PASS + [('119', (402, 271, 66, 62), 1.0), ('120', (672, 273, 70, 58), 1.0), ('EX', (1000, 277, 46, 48), 1.0)]
CLAIM_ALL = ('Claim All', (1194, 867, 112, 34), .999)
ACQUIRED = PASS + [('Rewards Acquired', (800, 353, 318, 40), 1.0), ('Confirm', (910, 688, 132, 36), .999)]
MAILBOX = MAIN + [('Mailbox', (886, 160, 148, 42), 1.0), ('History', (418, 808, 106, 33), 1.0),
                  ('Close', (1122, 808, 84, 35), .999), ('Claim All', (1392, 810, 124, 33), .999)]
NO_MAIL = ('No mail in storage.', (766, 498, 384, 53), .975)
CHARGE = MAIN + [('Charge Enkephalin', (796, 152, 326, 52), 1.0), ('Modules', (704, 319, 104, 34), 1.0),
                 ('Use Lunacy', (896, 319, 122, 32), .999), ('× Cancel', (710, 782, 144, 35), .928),
                 ('Confirm', (1110, 784, 112, 33), 1.0)]
INSUFFICIENT = ('Insufficient Enkephalin.', (824, 720, 268, 26), 1.0)


def texts(rows):
    return [Text(*row) for row in rows]


def lit(*rows):
    """A frame whose given mission rows (0-4) are lit: brown fill inside a bright orange frame."""
    image = np.zeros((1080, 1920, 3), np.uint8)
    for row in rows:
        y = pages.ROW_CENTRES[row]
        image[y - 57:y + 57, 518:1050] = (20, 150, 255)       # bright orange (BGR)
        image[y - 44:y + 44, 560:1010] = (30, 60, 100)        # the brown fill
    return image


def dot(image, *tabs):
    """`image` with the red badge drawn on the given side tabs."""
    image = image.copy()
    for name in tabs:
        x, y, w, h = pages.TAB_DOTS[name]
        image[y + 8:y + h - 8, x + 12:x + w - 12] = (12, 10, 205)     # BGR: the badge's dark red
    return image


class Journal:
    def __init__(self):
        self.rows = []

    def record(self, event, **fields):
        self.rows.append((event, fields))


def play(monkeypatch, tmp_path, task, script, restart=None):
    """Run a task over `script`: a list of (scene, rows, image) pages, advanced by each press.

    `restart`, when given, is called with the page queue in place of a game restart.
    """
    queue = list(script)
    pressed = []

    def page():
        scene, rows, *rest = queue[0]
        return dict(scene=scene, size=list(SIZE), ocr=[dict(text=t, box=list(b), score=s) for t, b, s in rows])
    patch_loop(monkeypatch, 'observe', lambda observer, deadline=None, **kw: page())

    def click(device, observer, box, label=None, **kw):
        pressed.append((label.replace('daily_', ''), list(box)))
        if len(queue) > 1:
            queue.pop(0)
        return dict(passed=True, settled=page())
    patch_loop(monkeypatch, 'one_shot_click', click)

    def swipe(device, observer, parts, label=None, **kw):
        pressed.append((label.replace('daily_', ''), list(parts)))
        if len(queue) > 1:
            queue.pop(0)
        return dict(passed=True, settled=page())
    patch_loop(monkeypatch, 'one_shot_swipe', swipe)
    monkeypatch.setattr(daily_tasks.time, 'sleep', lambda seconds: None)
    monkeypatch.setattr(daily_tasks.Walk, 'image', lambda self: (queue[0][2] if len(queue[0]) > 2 else lit()))
    folder = tmp_path / 'pi-test'
    folder.mkdir(exist_ok=True)
    result = daily_tasks.RUNNERS[task](tmp_path, folder, None, None, Journal(), now=NOW,
                                       restart=None if restart is None else (lambda: restart(queue)))
    return result, pressed


def test_the_pages_are_read_from_their_own_captions():
    assert pages.main_bar(texts(MAIN), SIZE) and pages.enkephalin(texts(MAIN), SIZE)[:2] == (23, 147)
    assert pages.season_pass(texts(MISSIONS), SIZE) and pages.missions_shown(texts(MISSIONS), SIZE)
    assert not pages.missions_shown(texts(BATTLE_PASS), SIZE) and pages.claim_all(texts(BATTLE_PASS), SIZE) is None
    assert pages.claim_all(texts(BATTLE_PASS + [CLAIM_ALL]), SIZE) == [1194, 867, 112, 34]
    assert pages.popup(texts(ACQUIRED), SIZE) == dict(kind='rewards_acquired', confirm=[910, 688, 132, 36])
    assert pages.mailbox(texts(MAILBOX + [NO_MAIL]), SIZE)['empty'] and not pages.mailbox(texts(MAILBOX), SIZE)['empty']
    assert pages.charge(texts(CHARGE + [INSUFFICIENT]), SIZE)['insufficient']
    assert pages.season_pass(texts(MAIN), SIZE) is None and pages.mailbox(texts(MAIN), SIZE) is None


def test_only_lit_mission_rows_are_claimable():
    assert pages.claimable_rows(lit(), SIZE) == []
    assert pages.claimable_rows(lit(1, 2), SIZE) == [[600, 425, 380, 80], [600, 556, 380, 80]]
    dim = np.zeros((1080, 1920, 3), np.uint8)
    dim[465 - 57:465 + 57, 518:1050] = (10, 60, 90)            # an unfinished row's dark frame
    assert pages.claimable_rows(dim, SIZE) == []


def test_claiming_presses_the_lit_rows_then_claim_all_then_leaves(monkeypatch, tmp_path):
    result, pressed = play(monkeypatch, tmp_path, 'claim', [
        ('HOME', MAIN), ('UNKNOWN', BATTLE_PASS + [CLAIM_ALL]), ('UNKNOWN', MISSIONS, lit(1, 2)),
        ('UNKNOWN', MISSIONS, lit(1, 2)), ('UNKNOWN', MISSIONS, lit(2)), ('UNKNOWN', MISSIONS, lit()),
        ('UNKNOWN', MISSIONS, lit()), ('UNKNOWN', MISSIONS, lit()),
        ('UNKNOWN', BATTLE_PASS + [CLAIM_ALL]), ('UNKNOWN', ACQUIRED), ('UNKNOWN', BATTLE_PASS), ('HOME', MAIN)])
    labels = [label for label, _ in pressed]
    assert labels == ['season_pass_banner', 'missions_tab', 'missions_daily', 'mission_row', 'mission_row',
                      'missions_weekly', 'missions_seasonal', 'battle_pass_tab', 'battle_pass_claim_all',
                      'confirm_rewards_acquired', 'pass_back']
    assert pressed[0][1] == list(pages.HOME_BANNER) and pressed[3][1] == [600, 425, 380, 80]
    assert result['passed'] and result['reason'] == 'pass_rewards_claimed'
    assert result['claimed'] == dict(missions=2, battle_pass=1, confirms=1)
    assert DailyLedger(tmp_path / daily_tasks.LEDGER).summary(dict(rewards=True), NOW)['items'][0]['done'] == 1
    assert '任务 2 条' in daily_tasks.say(result)


def test_nothing_to_claim_is_a_pass_and_a_row_that_stays_lit_stops(monkeypatch, tmp_path):
    nothing, pressed = play(monkeypatch, tmp_path, 'claim', [
        ('HOME', MAIN), ('UNKNOWN', BATTLE_PASS), ('UNKNOWN', MISSIONS), ('UNKNOWN', MISSIONS), ('UNKNOWN', MISSIONS),
        ('UNKNOWN', MISSIONS), ('UNKNOWN', BATTLE_PASS), ('HOME', MAIN)])
    assert nothing['passed'] and nothing['reason'] == 'nothing_to_claim_on_the_pass'
    assert [label for label, _ in pressed][-1] == 'pass_back'
    stuck, _ = play(monkeypatch, tmp_path, 'claim', [('UNKNOWN', MISSIONS, lit(1))] * 8)
    assert not stuck['passed'] and stuck['reason'] == 'a_lit_mission_row_stayed_lit_after_two_presses'


def test_mail_is_claimed_when_there_is_some_and_the_box_is_closed(monkeypatch, tmp_path):
    empty, pressed = play(monkeypatch, tmp_path, 'mail', [('HOME', MAIN), ('HOME', MAILBOX + [NO_MAIL]), ('HOME', MAIN)])
    assert [label for label, _ in pressed] == ['mail_icon', 'mail_close']
    assert empty['passed'] and empty['reason'] == 'no_mail_in_storage' and pressed[0][1] == list(pages.MAIL_ICON)
    some, pressed = play(monkeypatch, tmp_path, 'mail', [
        ('HOME', MAIN), ('HOME', MAILBOX), ('HOME', ACQUIRED), ('HOME', MAILBOX + [NO_MAIL]), ('HOME', MAIN)])
    assert [label for label, _ in pressed] == ['mail_icon', 'mail_claim_all', 'confirm_rewards_acquired', 'mail_close']
    assert some['passed'] and some['reason'] == 'mail_claimed'


def test_enkephalin_becomes_modules_only_when_there_is_enough(monkeypatch, tmp_path):
    few = BAR + [('15/147', (544, 990, 80, 36), .988)]
    low, pressed = play(monkeypatch, tmp_path, 'stamina', [('HOME', few)])
    assert low['passed'] and low['reason'] == 'not_enough_enkephalin_to_assemble' and pressed == []
    rich = BAR + [('63/147', (542, 990, 82, 36), .988)]
    spent = BAR + [('3/147', (542, 990, 82, 36), .988)]
    made, pressed = play(monkeypatch, tmp_path, 'stamina', [
        ('DRIVE', rich), ('DRIVE', rich + CHARGE[len(MAIN):]), ('DRIVE', rich + CHARGE[len(MAIN):]),
        ('DRIVE', rich + CHARGE[len(MAIN):]), ('DRIVE', spent)])
    assert [label for label, _ in pressed] == ['enkephalin_bar', 'charge_modules_tab', 'charge_most', 'charge_confirm']
    assert pressed[2][1] == list(pages.CHARGE_MAX)
    assert made['passed'] and made['reason'] == 'modules_assembled' and made['modules'] == 3
    assert '兑换了 3 个模块' in daily_tasks.say(made)


def test_inside_an_unfinished_mirror_run_a_daily_does_nothing_and_has_not_failed(monkeypatch, tmp_path):
    # live 2026-12-01 (pi-20261201-041854): the module exchange found the dungeon's
    # fusion panel, failed with daily_page_not_recognised, and "after a task fails:
    # stop" skipped the Mirror task that would have finished the run.
    import json
    shop = [('Fuse E.G.O Gift', (786, 131, 348, 47), 1.0), ('Leave', (1628, 958, 142, 34), .99)]
    for task in ('stamina', 'claim', 'mail'):
        failed, pressed = play(monkeypatch, tmp_path, task, [('FUSION', shop)])
        assert not failed['passed'] and failed['reason'] == 'daily_page_not_recognised' and pressed == []
    (tmp_path / pages.RUN_LEDGER).write_text(json.dumps(dict(active=dict(id='run', team=2))), encoding='utf-8')
    for task in ('stamina', 'claim', 'mail'):
        left, pressed = play(monkeypatch, tmp_path, task, [('FUSION', shop)])
        assert left['passed'] and left['reason'] == pages.MIRROR_RUN_OPEN and pressed == []
        assert left['page'] == 'FUSION' and not left['input_sent']
        assert '没打完的镜牢' in daily_tasks.say(left)
    assert all(not item['done'] for item in DailyLedger(tmp_path / daily_tasks.LEDGER).summary(
        dict(rewards=True, stamina=True), NOW)['items'])
    # From the main screen the same tasks run as always, whatever the run ledger says.
    low, pressed = play(monkeypatch, tmp_path, 'stamina', [('HOME', BAR + [('15/147', (544, 990, 80, 36), .988)])])
    assert low['reason'] == 'not_enough_enkephalin_to_assemble'


def test_a_daily_that_cannot_start_restarts_the_game_once_and_then_does_its_work(monkeypatch, tmp_path):
    # 2026-12-02: with the Mirror schedule on "not today" nothing finishes the open
    # run, and every start of the list skipped the exchange, the EXP stage and the
    # Thread stage again. The game keeps the run; a restart shows the main screen.
    import json
    shop = [('Fuse E.G.O Gift', (786, 131, 348, 47), 1.0), ('Leave', (1628, 958, 142, 34), .99)]
    low = ('HOME', BAR + [('15/147', (544, 990, 80, 36), .988)])
    calls = []

    def restart(queue):
        calls.append(len(queue))
        queue.pop(0)
        return True
    (tmp_path / pages.RUN_LEDGER).write_text(json.dumps(dict(active=dict(id='run', team=2))), encoding='utf-8')
    done, pressed = play(monkeypatch, tmp_path, 'stamina', [('FUSION', shop), low], restart)
    assert calls == [2] and pressed == []
    assert done['passed'] and done['reason'] == 'not_enough_enkephalin_to_assemble'
    # The same without a run in the ledger: an unknown page is restarted out of as well.
    (tmp_path / pages.RUN_LEDGER).write_text(json.dumps(dict(active=None)), encoding='utf-8')
    calls.clear()
    done, _ = play(monkeypatch, tmp_path, 'stamina', [('FUSION', shop), low], restart)
    assert calls == [2] and done['reason'] == 'not_enough_enkephalin_to_assemble'


def test_the_restart_is_used_once_and_never_after_a_press(monkeypatch, tmp_path):
    import json
    shop = [('Fuse E.G.O Gift', (786, 131, 348, 47), 1.0), ('Leave', (1628, 958, 142, 34), .99)]
    calls = []

    def same_page(queue):
        calls.append('restart')
        return True
    # The page after the restart is still not one the task knows: no second restart,
    # and the old endings stand (a failure, or the deferral with a Mirror run open).
    failed, pressed = play(monkeypatch, tmp_path, 'mail', [('FUSION', shop)], same_page)
    assert calls == ['restart'] and pressed == []
    assert not failed['passed'] and failed['reason'] == 'daily_page_not_recognised'
    (tmp_path / pages.RUN_LEDGER).write_text(json.dumps(dict(active=dict(id='run', team=2))), encoding='utf-8')
    calls.clear()
    left, _ = play(monkeypatch, tmp_path, 'mail', [('FUSION', shop)], same_page)
    assert calls == ['restart'] and left['passed'] and left['reason'] == pages.MIRROR_RUN_OPEN
    # A restart that did not bring the game back ends the same way.
    calls.clear()
    left, _ = play(monkeypatch, tmp_path, 'claim', [('FUSION', shop)], lambda queue: calls.append('no') or False)
    assert calls == ['no'] and left['passed'] and left['reason'] == pages.MIRROR_RUN_OPEN
    # A page the task reached by a press on its own page is its own failure: the game is
    # not restarted. (The press that opens the task's page from the main screen is not
    # such a press: a page that never opens is one the game was left on.)
    (tmp_path / pages.RUN_LEDGER).write_text(json.dumps(dict(active=None)), encoding='utf-8')
    calls.clear()
    failed, pressed = play(monkeypatch, tmp_path, 'mail', [('HOME', MAIN), ('HOME', MAILBOX), ('FUSION', shop)],
                           same_page)
    assert [label for label, _ in pressed] == ['mail_icon', 'mail_claim_all'] and calls == []
    assert not failed['passed'] and failed['reason'] == 'daily_page_not_recognised' and failed['input_sent']


def test_the_tab_badge_is_read_by_its_own_red():
    # pi-20261202-183735: 1,072 to 1,135 px of this red with rows to claim, 0 without.
    assert not any(pages.tab_lit(lit(0, 1, 2, 3, 4), SIZE, name) for name in pages.TAB_DOTS)
    marked = dot(lit(), 'weekly')
    assert pages.tab_lit(marked, SIZE, 'weekly')
    assert not pages.tab_lit(marked, SIZE, 'daily') and not pages.tab_lit(marked, SIZE, 'seasonal')
    speck = lit()
    speck[500:510, 400:410] = (12, 10, 205)                 # 100 px: not a badge
    assert not pages.tab_lit(speck, SIZE, 'weekly')
    # The lit rows' own orange is not the badge's red.
    orange = lit()
    x, y, w, h = pages.TAB_DOTS['daily']
    orange[y:y + h, x:x + w] = (20, 150, 255)
    assert not pages.tab_lit(orange, SIZE, 'daily')


def test_a_list_longer_than_five_rows_is_dragged_up_while_its_tab_keeps_the_badge(monkeypatch, tmp_path):
    # The Seasonal list is longer than the five rows in view; another Limbus assistant
    # (AALC) drags it up one page of five rows and claims again.
    more = lambda *rows: ('UNKNOWN', MISSIONS, dot(lit(*rows), 'weekly'))
    result, pressed = play(monkeypatch, tmp_path, 'claim', [
        ('HOME', MAIN), ('UNKNOWN', BATTLE_PASS), ('UNKNOWN', MISSIONS, lit()), ('UNKNOWN', MISSIONS, lit()),
        more(0, 1, 2, 3, 4), more(1, 2, 3, 4), more(2, 3, 4), more(3, 4), more(4), more(),
        more(0, 1), more(1), ('UNKNOWN', MISSIONS, lit()), ('UNKNOWN', MISSIONS, lit()),
        ('UNKNOWN', BATTLE_PASS), ('HOME', MAIN)])
    labels = [label for label, _ in pressed]
    assert labels == (['season_pass_banner', 'missions_tab', 'missions_daily', 'missions_weekly'] + ['mission_row'] * 5
                      + ['missions_scroll'] + ['mission_row'] * 2 + ['missions_seasonal', 'battle_pass_tab', 'pass_back'])
    drag = pressed[9][1]
    assert drag[:4] == [750, 900, 750, 248] and drag[1] - drag[3] == 652
    assert result['passed'] and result['claimed'] == dict(missions=7, battle_pass=0, confirms=0)


def test_a_badge_that_outlasts_the_dragging_is_reported_and_the_task_goes_on(monkeypatch, tmp_path):
    stuck = ('UNKNOWN', MISSIONS, dot(lit(), 'seasonal'))
    result, pressed = play(monkeypatch, tmp_path, 'claim', [
        ('HOME', MAIN), ('UNKNOWN', BATTLE_PASS), ('UNKNOWN', MISSIONS, lit()), ('UNKNOWN', MISSIONS, lit()),
        ('UNKNOWN', MISSIONS, lit()), stuck, stuck, stuck, stuck, ('UNKNOWN', BATTLE_PASS), ('HOME', MAIN)])
    labels = [label for label, _ in pressed]
    assert sum(1 for label in labels if label.startswith('missions_scroll')) == daily_tasks.MISSION_SCROLLS
    assert labels[-2:] == ['battle_pass_tab', 'pass_back']
    assert result['passed'] and result['claimed']['tabs_left_lit'] == ['seasonal']
    assert '赛季' in daily_tasks.say(result) and '红点' in daily_tasks.say(result)


def test_the_notice_after_claim_all_is_confirmed_whatever_its_title(monkeypatch, tmp_path):
    # Not seen live yet (the mailbox was empty on every run up to 2026-12-02). The
    # title below is a stand-in: the rule is the one Confirm with no Cancel beside it.
    received = MAIN + [('Mail Claimed', (810, 300, 300, 40), 1.0), ('Confirm', (902, 842, 118, 36), .999)]
    assert pages.lone_confirm(texts(received), SIZE) == [902, 842, 118, 36]
    assert pages.lone_confirm(texts(received + [('Cancel', (702, 842, 118, 36), .999)]), SIZE) is None
    assert pages.lone_confirm(texts(MAILBOX), SIZE) is None
    some, pressed = play(monkeypatch, tmp_path, 'mail', [
        ('HOME', MAIN), ('HOME', MAILBOX), ('HOME', received), ('HOME', MAILBOX + [NO_MAIL]), ('HOME', MAIN)])
    assert [label for label, _ in pressed] == ['mail_icon', 'mail_claim_all', 'confirm_mail_claimed', 'mail_close']
    assert some['passed'] and some['reason'] == 'mail_claimed'
    # Before "Claim All" was pressed a Confirm on the page is not this task's to press.
    stray, pressed = play(monkeypatch, tmp_path, 'mail', [('UNKNOWN', received)])
    assert 'confirm_mail_claimed' not in [label for label, _ in pressed] and not stray['passed']


def test_a_page_the_homeward_presses_do_not_leave_is_restarted_out_of(monkeypatch, tmp_path):
    # A notice lying over the main screen: the bar behind it still reads, the "Window"
    # tab is pressed and nothing changes. Before this the task pressed it until its
    # step bound; now four presses are enough to call the page one it cannot leave.
    covered = ('UNKNOWN', MAIN + [('Notice', (880, 120, 160, 44), 1.0)])
    low = ('HOME', BAR + [('15/147', (544, 990, 80, 36), .988)])
    calls = []

    def restart(queue):
        calls.append(len(queue))
        while len(queue) > 1:
            queue.pop(0)
        return True
    # The module exchange reads the Enkephalin on the bar behind the notice and presses
    # it; the dialog never opens.
    done, pressed = play(monkeypatch, tmp_path, 'stamina', [covered] * 12 + [low], restart)
    labels = [label for label, _ in pressed]
    assert labels == ['enkephalin_bar'] * daily_tasks.HOMEWARD_PRESSES and len(calls) == 1
    assert done['passed'] and done['reason'] == 'not_enough_enkephalin_to_assemble'
    # Collect mail does not see the main screen and presses the "Window" tab.
    calls.clear()
    done, pressed = play(monkeypatch, tmp_path, 'mail', [covered] * 12 + [
        ('HOME', MAIN), ('HOME', MAILBOX + [NO_MAIL]), ('HOME', MAIN)], lambda queue: (
            calls.append(1), [queue.pop(0) for _ in range(len(queue) - 3)]) and True)
    assert [label for label, _ in pressed] == ['window_tab'] * daily_tasks.HOMEWARD_PRESSES + ['mail_icon', 'mail_close']
    assert calls == [1] and done['passed'] and done['reason'] == 'no_mail_in_storage'
    # Without a way to restart, the same page ends as a page not recognised, soon.
    failed, pressed = play(monkeypatch, tmp_path, 'mail', [covered] * 12)
    assert len(pressed) == daily_tasks.HOMEWARD_PRESSES
    assert not failed['passed'] and failed['reason'] == 'daily_page_not_recognised'


def test_after_the_restart_the_task_works_through_a_fresh_observer_and_device(monkeypatch, tmp_path):
    # live pi-20261203-033405: the press on "TOUCH TO START" after the restart went
    # through the pair made before it and raised "access violation".
    shop = [('Fuse E.G.O Gift', (786, 131, 348, 47), 1.0), ('Leave', (1628, 958, 142, 34), .99)]
    queue = [('FUSION', shop), ('HOME', MAIN), ('HOME', MAILBOX + [NO_MAIL]), ('HOME', MAIN)]
    used = []

    def page():
        scene, rows = queue[0]
        return dict(scene=scene, size=list(SIZE), ocr=[dict(text=t, box=list(b), score=s) for t, b, s in rows])
    patch_loop(monkeypatch, 'observe', lambda observer, deadline=None, **kw: used.append(('look', observer)) or page())

    def click(device, observer, box, label=None, **kw):
        used.append(('press', observer, device))
        queue.pop(0)
        return dict(passed=True, settled=page())
    patch_loop(monkeypatch, 'one_shot_click', click)
    monkeypatch.setattr(daily_tasks.time, 'sleep', lambda seconds: None)
    folder = tmp_path / 'pi-test'
    folder.mkdir()
    done = daily_tasks.collect_mail(tmp_path, folder, 'old observer', 'old device', Journal(), now=NOW,
                                    restart=lambda: queue.pop(0) is not None,
                                    rebind=lambda: ('new observer', 'new device'))
    assert done['passed'] and done['reason'] == 'no_mail_in_storage'
    presses = [row for row in used if row[0] == 'press']
    assert presses and all(row[1:] == ('new observer', 'new device') for row in presses)
    assert ('look', 'old observer') in used and used[-1][1] == 'new observer'
