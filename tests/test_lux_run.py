"""One Luxcavation clear a day: what is pressed on each page, and when the day is booked.

The walk was done by hand on 2026-12-01 (EXP stage 10, team 2): stage list -> Enter ->
team page -> battle -> Victory, Confirm -> the stage list again with 3 modules taken.
The pages below are the OCR of that day's screenshots (tests/test_lux_pages.py).
"""
from datetime import datetime, timezone
from types import SimpleNamespace

from maalimbus.daily import lux_run
from maalimbus.mirror import runner
from maalimbus.daily.daily_ledger import DailyLedger
from test_lux_pages import EXP, LEVELS, SIZE, THREAD
from patching import patch_loop

NOW = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)
BUILD = SimpleNamespace(slot=2)
TEAM_PAGE = [('TEAMS #2', (334, 170, 118, 28), .99), ('TEAMS#1', (152, 454, 88, 22), .99),
             ('TEAMS#2', (148, 506, 94, 28), 1.0), ('TEAMS#3', (148, 557, 92, 28), 1.0),
             ('Clear Selection', (1632, 704, 198, 26), .99), ('Battle!', (1670, 857, 148, 48), 1.0)]


class Journal:
    def __init__(self):
        self.rows = []

    def record(self, event, **fields):
        self.rows.append((event, fields))


def record(scene, texts):
    return dict(scene=scene, size=list(SIZE), ocr=[dict(text=t.text, box=list(t.box), score=t.score) for t in texts])


def rows(triples):
    from maalimbus.screen.vision import Text
    return [Text(*row) for row in triples]


def walk(monkeypatch, tmp_path, pages, task='experience', battle=None, build=BUILD, restart=None):
    """Run the task over a list of (scene, texts) pages; returns (result, pressed boxes, journal).

    `restart`, when given, is called with the page queue in place of a game restart.
    """
    queue = list(pages)
    pressed = []
    patch_loop(monkeypatch, 'observe', lambda observer, deadline=None, **kw: record(*queue[0]))

    def click(device, observer, box, **kw):
        pressed.append(list(box))
        if len(queue) > 1:
            queue.pop(0)
        return dict(passed=True, settled=record(*queue[0]))
    patch_loop(monkeypatch, 'one_shot_click', click)

    def swipe(device, observer, parts, **kw):
        pressed.append(('drag', list(parts[:4])))
        if len(queue) > 1:
            queue.pop(0)
        return dict(passed=True, settled=record(*queue[0]))
    patch_loop(monkeypatch, 'one_shot_swipe', swipe)
    monkeypatch.setattr(lux_run.time, 'sleep', lambda seconds: None)
    journal = Journal()
    folder = tmp_path / 'pi-test'
    folder.mkdir(exist_ok=True)
    result = lux_run.run(tmp_path, folder, None, None, journal, task, build,
                         battle or (lambda slot: dict(reason='stop_page_reached', clicks_sent=9, steps=[
                             dict(page_before='PRE_BATTLE_TEAM'), dict(page_before='BATTLE_VICTORY')])),
                         now=NOW, restart=None if restart is None else (lambda: restart(queue)))
    return result, pressed, journal


def test_the_highest_exp_stage_is_entered_and_a_won_fight_books_the_day(monkeypatch, tmp_path):
    result, pressed, journal = walk(monkeypatch, tmp_path, [
        ('LUXCAVATION', EXP), ('PRE_BATTLE_TEAM', rows(TEAM_PAGE))])
    # Stage 10's Enter (the rightmost card), and after the win the back arrow to Drive.
    assert pressed == [[1594, 700, 78, 36], list(lux_run.BACK)]
    assert result['passed'] and result['reason'] == 'lux_stage_cleared' and result['done_today'] == 1
    assert result['stage'] == dict(level=63, cost=3, modules=23) and result['clicks_sent'] == 11
    assert lux_run.owed(tmp_path, 'experience', 1, NOW) == 0
    # The same day again: nothing is pressed, and that is a pass.
    again, pressed, _ = walk(monkeypatch, tmp_path, [('LUXCAVATION', EXP)])
    assert again['passed'] and again['reason'] == 'lux_done_today' and pressed == []


def test_thread_opens_its_tab_then_the_days_card_then_the_highest_level(monkeypatch, tmp_path):
    result, pressed, _ = walk(monkeypatch, tmp_path, [
        ('LUXCAVATION', EXP), ('LUXCAVATION', THREAD), ('LUX_LEVEL_SELECT', LEVELS),
        ('PRE_BATTLE_TEAM', rows(TEAM_PAGE))], task='thread')
    assert pressed == [[194, 474, 116, 42], [512, 702, 96, 36], [1178, 676, 94, 40], list(lux_run.BACK)]
    assert result['passed'] and result['stage']['level'] == 60 and result['stage']['cost'] == 2


def test_a_fight_that_was_not_won_books_nothing_and_counts_as_a_failure(monkeypatch, tmp_path):
    lost = lambda slot: dict(reason='battle_progress_stalled', clicks_sent=4, steps=[dict(page_before='BATTLE_HUD')])
    result, _, _ = walk(monkeypatch, tmp_path, [('LUXCAVATION', EXP), ('PRE_BATTLE_TEAM', rows(TEAM_PAGE))], battle=lost)
    assert not result['passed'] and result['reason'] == 'battle_progress_stalled'
    assert lux_run.owed(tmp_path, 'experience', 1, NOW) == 1
    assert DailyLedger(tmp_path / lux_run.LEDGER).summary({'experience': 1}, NOW)['items'][0]['failed'] == 1
    # What the live loop returned for a won stage (pi-20261201-022339): every step passed,
    # so the reason is window_steps_passed and the handoff is on the last step.
    live = dict(reason='window_steps_passed', passed=True, steps=[
        dict(page_before='BATTLE_HUD'), dict(page_before='BATTLE_VICTORY'),
        dict(page_before='BATTLE_VICTORY', stopped='stop_page_reached', handoff=True, page_after='LUXCAVATION')])
    assert lux_run.won(live)
    assert not lux_run.won(dict(reason='window_steps_passed', passed=True, steps=[dict(page_before='BATTLE_VICTORY')]))
    # The list coming back without a Victory page is not a clear either.
    assert not lux_run.won(dict(reason='stop_page_reached', steps=[dict(page_before='BATTLE_HUD')]))


def test_the_saved_teams_row_is_pressed_when_the_page_shows_another_team(monkeypatch, tmp_path):
    other = [('TEAMS #1', (334, 170, 118, 28), .99)] + TEAM_PAGE[1:]
    result, pressed, _ = walk(monkeypatch, tmp_path, [
        ('PRE_BATTLE_TEAM', rows(other)), ('PRE_BATTLE_TEAM', rows(TEAM_PAGE))])
    assert pressed == [[148, 506, 94, 28], list(lux_run.BACK)] and result['passed']
    # A team whose row never comes into view is not guessed at: the list is dragged both
    # ways, and when it stops moving the task ends without pressing any row.
    far, pressed, _ = walk(monkeypatch, tmp_path / 'b', [('PRE_BATTLE_TEAM', rows(TEAM_PAGE))],
                           build=SimpleNamespace(slot=9), task='thread') if (tmp_path / 'b').mkdir() is None else None
    assert not far['passed'] and far['reason'] == 'lux_saved_team_not_reachable_on_the_team_page'
    assert far['search'] == 'team_list_search_stalled'
    assert pressed and all(step[0] == 'drag' for step in pressed)
    assert {tuple(step[1]) for step in pressed} == {(185, 716, 185, 488), (185, 488, 185, 716)}


def test_a_team_list_left_scrolled_away_is_dragged_back_to_the_saved_team(monkeypatch, tmp_path):
    # Live pi-20261210-044528 frame-0013: the page showed team 7 and the rows #7..#10
    # (the order reader had just walked ten teams); team 2 was wanted.
    away = [('TEAMS #7', (334, 170, 116, 28), .99), ('TEAMS#7', (148, 460, 90, 22), .93),
            ('TEAMS#9', (150, 518, 90, 20), 1.0), ('TEAMS #8', (152, 569, 88, 22), .95),
            ('TEAMS#10', (146, 625, 98, 22), 1.0)] + TEAM_PAGE[4:]
    nearer = [('TEAMS #7', (334, 170, 116, 28), .99), ('TEAMS#3', (148, 460, 90, 22), .99),
              ('TEAMS#4', (150, 518, 90, 20), 1.0), ('TEAMS#5', (152, 569, 88, 22), .99),
              ('TEAMS#6', (146, 625, 98, 22), 1.0)] + TEAM_PAGE[4:]
    there = [('TEAMS #7', (334, 170, 116, 28), .99)] + TEAM_PAGE[1:]
    result, pressed, journal = walk(monkeypatch, tmp_path, [
        ('PRE_BATTLE_TEAM', rows(away)), ('PRE_BATTLE_TEAM', rows(nearer)), ('PRE_BATTLE_TEAM', rows(there)),
        ('PRE_BATTLE_TEAM', rows(TEAM_PAGE))])
    assert result['passed']
    # Two drags towards the top of the list (finger moves down), then the row, then the way out.
    assert pressed == [('drag', [185, 488, 185, 716]), ('drag', [185, 488, 185, 716]), [148, 506, 94, 28],
                       list(lux_run.BACK)]
    assert [fields['direction'] for event, fields in journal.rows
            if event == 'lux_intent' and fields.get('label') == 'team_list_drag'] == ['up', 'up']


def test_too_few_modules_stops_before_enter_is_pressed(monkeypatch, tmp_path):
    from maalimbus.screen.vision import Text
    poor = [t for t in EXP if t.text != '23'] + [Text('2', (450, 946, 34, 28), 1.0)]
    result, pressed, _ = walk(monkeypatch, tmp_path, [('LUXCAVATION', poor)])
    assert not result['passed'] and result['reason'] == 'not_enough_enkephalin_modules_for_the_stage'
    assert pressed == [] and result['modules'] == 2 and result['cost'] == 3


def test_drive_is_left_through_the_enlarged_caption_and_other_pages_stop(monkeypatch, tmp_path):
    drive = rows([('Luxcavationf', (587, 167, 146, 34), .965), ('Dungeons', (604, 323, 109, 29), .999)])
    result, pressed, _ = walk(monkeypatch, tmp_path, [
        ('DRIVE', drive), ('LUXCAVATION', EXP), ('PRE_BATTLE_TEAM', rows(TEAM_PAGE))])
    assert pressed[0] == [587, 167, 146, 34] and result['passed']
    stray, pressed, _ = walk(monkeypatch, tmp_path / 'c', [('SHOP', [])]) if (tmp_path / 'c').mkdir() is None else None
    assert not stray['passed'] and stray['reason'] == 'lux_unexpected_page' and pressed == []


def test_inside_an_unfinished_mirror_run_the_stage_is_left_alone(monkeypatch, tmp_path):
    # live 2026-12-01: a Mirror task had stopped on floor 2 and the next start of the
    # list ran the dailies first, with the game still inside the dungeon.
    import json
    fought = []
    battle = lambda slot: fought.append(slot)
    (tmp_path / 'user-run-ledger.json').write_text(json.dumps(dict(active=dict(id='run', team=2))), encoding='utf-8')
    # The team page of a Mirror battle is not this task's own: no row is pressed and
    # the fight is not handed over as a Luxcavation clear.
    result, pressed, journal = walk(monkeypatch, tmp_path, [('PRE_BATTLE_TEAM', rows(TEAM_PAGE))], battle=battle)
    assert result['passed'] and result['reason'] == 'left_for_the_mirror_run_in_progress'
    assert pressed == [] and fought == [] and not result['input_sent'] and result['page'] == 'PRE_BATTLE_TEAM'
    assert lux_run.owed(tmp_path, 'experience', 1, NOW) == 1
    for scene in ('SHOP', 'FUSION', 'MAP', 'BATTLE_HUD', 'UNKNOWN'):
        result, pressed, _ = walk(monkeypatch, tmp_path, [(scene, [])], battle=battle)
        assert result['passed'] and result['reason'] == 'left_for_the_mirror_run_in_progress' and pressed == [], scene
    # With no run open the same pages are what they were: a team page is the stage's
    # own, and a page the task does not know is a failure.
    (tmp_path / 'user-run-ledger.json').write_text(json.dumps(dict(active=None)), encoding='utf-8')
    result, _, _ = walk(monkeypatch, tmp_path, [('SHOP', [])], battle=battle)
    assert not result['passed'] and result['reason'] == 'lux_unexpected_page'
    result, _, _ = walk(monkeypatch, tmp_path, [('PRE_BATTLE_TEAM', rows(TEAM_PAGE))])
    assert result['passed'] and result['reason'] == 'lux_stage_cleared'


def test_the_back_press_after_the_fight_uses_a_fresh_device_and_its_own_clock(monkeypatch, tmp_path):
    # live 2026-12-01: EXP and Thread were both cleared and booked, and the back arrow
    # was not pressed either time ("access violation" from the device bound before the
    # fight). The Mirror task after them found the stage list and stopped.
    queue = [('LUXCAVATION', EXP), ('PRE_BATTLE_TEAM', rows(TEAM_PAGE)), ('DRIVE', [])]
    patch_loop(monkeypatch, 'observe', lambda observer, deadline=None, **kw: record(*queue[0]))
    used = []

    def click(device, observer, box, deadline=None, **kw):
        used.append((device, observer, list(box), deadline))
        if device == 'old device' and len(used) > 1:
            raise OSError('exception: access violation reading 0xFFFFFFFFFFFFFFFF')
        if len(queue) > 1:
            queue.pop(0)
        return dict(passed=True, settled=record(*queue[0]))
    patch_loop(monkeypatch, 'one_shot_click', click)
    monkeypatch.setattr(lux_run.time, 'sleep', lambda seconds: None)
    clock = [1000.0]
    monkeypatch.setattr(lux_run.time, 'monotonic', lambda: clock[0])

    def fight(slot):
        clock[0] += 400.0                      # longer than the walk's own 150 s
        return dict(reason='stop_page_reached', clicks_sent=9, steps=[dict(page_before='BATTLE_VICTORY')])
    folder = tmp_path / 'pi-test'
    folder.mkdir()
    result = lux_run.run(tmp_path, folder, 'old observer', 'old device', Journal(), 'experience', BUILD, fight,
                         now=NOW, rebind=lambda: ('new observer', 'new device'))
    assert result['passed'] and result['page_after'] == 'DRIVE'
    device, observer, box, deadline = used[-1]
    assert (device, observer, box) == ('new device', 'new observer', list(lux_run.BACK))
    assert deadline == clock[0] + 45.0


def test_a_stage_that_cannot_start_restarts_the_game_once(monkeypatch, tmp_path):
    # With the Mirror schedule on "not today" nothing finishes the open run; the stage
    # is owed every day until something leaves the dungeon. The game keeps the run.
    import json
    drive = rows([('Luxcavationf', (587, 167, 146, 34), .965), ('Dungeons', (604, 323, 109, 29), .999)])
    after = [('DRIVE', drive), ('LUXCAVATION', EXP), ('PRE_BATTLE_TEAM', rows(TEAM_PAGE))]
    calls = []

    def restart(queue):
        calls.append(queue[0][0])
        queue.pop(0)
        return True
    (tmp_path / 'user-run-ledger.json').write_text(json.dumps(dict(active=dict(id='run', team=2))), encoding='utf-8')
    for scene in ('PRE_BATTLE_TEAM', 'SHOP', 'UNKNOWN'):
        calls.clear()
        folder = tmp_path / scene
        folder.mkdir()
        (folder / 'user-run-ledger.json').write_text(json.dumps(dict(active=dict(id='run', team=2))), encoding='utf-8')
        first = (scene, rows(TEAM_PAGE) if scene == 'PRE_BATTLE_TEAM' else [])
        result, pressed, journal = walk(monkeypatch, folder, [first] + after, restart=restart)
        assert calls == [scene], scene
        assert result['passed'] and result['reason'] == 'lux_stage_cleared', (scene, result)
        assert pressed[0] == [587, 167, 146, 34]
        assert [fields['page'] for event, fields in journal.rows if event == 'lux_restart_intent'] == [scene]
    # Once: a page still unknown after the restart ends as it did before.
    calls.clear()
    result, pressed, _ = walk(monkeypatch, tmp_path, [('SHOP', [])], restart=lambda queue: calls.append(1) or True)
    assert calls == [1] and pressed == []
    assert result['passed'] and result['reason'] == 'left_for_the_mirror_run_in_progress'
    # A restart that did not bring the game back: the same.
    result, _, _ = walk(monkeypatch, tmp_path, [('SHOP', [])], restart=lambda queue: False)
    assert result['passed'] and result['reason'] == 'left_for_the_mirror_run_in_progress'


def test_after_a_restart_the_walk_presses_with_a_pair_bound_after_the_title_screen(monkeypatch, tmp_path):
    # Live pi-20261210-050824: the pair bound right after the restart had a 60 s clock,
    # the title screen took 73 s, and the first press on HOME timed out at once.
    drive = rows([('Luxcavationf', (587, 167, 146, 34), .965), ('Dungeons', (604, 323, 109, 29), .999)])
    queue = [('SHOP', []), ('DRIVE', drive), ('LUXCAVATION', EXP), ('PRE_BATTLE_TEAM', rows(TEAM_PAGE))]
    patch_loop(monkeypatch, 'observe', lambda observer, deadline=None, **kw: record(*queue[0]))
    used, bound, waited = [], [], []

    def click(device, observer, box, **kw):
        used.append(device)
        if len(queue) > 1:
            queue.pop(0)
        return dict(passed=True, settled=record(*queue[0]))
    patch_loop(monkeypatch, 'one_shot_click', click)
    monkeypatch.setattr(lux_run.time, 'sleep', lambda seconds: None)
    monkeypatch.setattr(lux_run.startup_wait, 'wait', lambda observer, device, journal, task: waited.append(device))

    def rebind():
        bound.append('device %d' % (len(bound) + 1))
        return 'observer', bound[-1]
    folder = tmp_path / 'pi-test'
    folder.mkdir()
    result = lux_run.run(tmp_path, folder, 'observer', 'device 0', Journal(), 'experience', BUILD,
                         lambda slot: dict(reason='stop_page_reached', clicks_sent=9,
                                           steps=[dict(page_before='BATTLE_VICTORY')]),
                         now=NOW, rebind=rebind, restart=lambda: queue.pop(0) and True)
    assert result['passed'] and result['reason'] == 'lux_stage_cleared'
    # The title screen is waited out with the pair bound after the restart; the walk
    # then presses with a pair bound after that wait.
    assert waited == ['device 1'] and used[0] == 'device 2'


def test_the_agent_binds_the_lux_pair_with_a_clock_that_covers_a_restart():
    from pathlib import Path
    source = (Path(__file__).resolve().parents[1] / 'agent' / 'recognition.py').read_text(encoding='utf-8')
    block = source[source.index('def lux_rebind'):source.index('result=lux_run.run(')]
    assert 'lux_run.SECONDS+240' in block


def test_under_maintenance_the_stage_ends_with_the_games_own_line(monkeypatch, tmp_path):
    # Live 2026-12-02 21:40 local: the title screen under Thursday maintenance.
    notice = rows([('Change Account', (78, 966, 170, 28), .999), ('Clear all caches', (300, 968, 168, 28), .999),
                   ('You will be able to login after 12:00 (KST)', (678, 508, 560, 28), .982),
                   ('Server is under Scheduled Maintenance.', (684, 468, 544, 30), .997),
                   ('Close', (912, 680, 90, 36), 1.0)])
    result, pressed, _ = walk(monkeypatch, tmp_path, [('TITLE', notice)],
                              restart=lambda queue: (_ for _ in ()).throw(AssertionError('restarted')))
    assert pressed == [] and not result['passed'] and result['reason'] == 'server_scheduled_maintenance'
    assert result['resume'] == 'You will be able to login after 12:00 (KST)'
    assert lux_run.owed(tmp_path, 'experience', 1, NOW) == 1


def test_a_page_that_breaks_before_the_stage_is_entered_gets_the_one_restart(monkeypatch, tmp_path):
    """A press that only turned a page spends nothing, so the restart is still allowed."""
    calls = []
    drive = rows([('Luxcavationf', (587, 167, 146, 34), .965), ('Dungeons', (604, 323, 109, 29), .999)])
    walk(monkeypatch, tmp_path, [('DRIVE', drive), ('SHOP', [])], restart=lambda queue: calls.append(1) and False)
    assert calls == [1]
    # Once the stage is entered it is never restarted: the fight may have been paid for.
    walk(monkeypatch, tmp_path, [('LUXCAVATION', EXP), ('SHOP', [])], restart=lambda queue: calls.append(2) and False)
    assert calls == [1]
