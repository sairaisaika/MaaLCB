"""A daily started while the game is still coming up waits for the main screen.

The pages are retyped from the OCR of live pi-20261201-110019 (words and boxes only;
the title screen's account line is left out).
"""
from datetime import datetime, timezone

from maalimbus.daily import daily_tasks, lux_run
from maalimbus.mirror import runner
from maalimbus.device import startup_wait
from maalimbus.screen.vision import Text
from test_daily_tasks import BAR, Journal, SIZE
from patching import patch_loop

NOW = datetime(2026, 12, 1, 16, 0, tzinfo=timezone.utc)
LOGO = [('PROJECT MOON', (760, 500, 400, 60), .99)]
WARNING = [('TRIGGERWARNING', (700, 120, 520, 60), .98), ('This game is a work of fiction.', (600, 300, 700, 40), .99)]
TITLE_LOADING = [('fmod', (40, 990, 90, 40), .99), ('Change Aecount', (1560, 40, 250, 40), .97),
                 ('Clear all caches', (1560, 100, 250, 40), .99), ('FACE THE SIN, SAVE THE E.G.O', (560, 760, 800, 50), .99),
                 ('v.1.120.0', (1700, 1020, 160, 30), .99)]
TOUCH = ('TOUCH TOSTART', (760, 880, 400, 48), .98)
TITLE = TITLE_LOADING + [TOUCH]
FEW = BAR + [('15/147', (544, 990, 80, 36), .988)]


def texts(rows):
    return [Text(*row) for row in rows]


def test_the_startup_pages_are_told_from_everything_else():
    assert startup_wait.state(texts(LOGO), SIZE) == dict(kind='wait')
    assert startup_wait.state(texts(WARNING), SIZE) == dict(kind='wait')
    assert startup_wait.state(texts(TITLE_LOADING), SIZE) == dict(kind='wait')
    assert startup_wait.state(texts(TITLE), SIZE) == dict(kind='title', box=[760, 880, 400, 48])
    assert startup_wait.state(texts(FEW), SIZE) is None and startup_wait.state([], SIZE) is None


def stage(monkeypatch, script):
    """Play `script`: (scene, rows) pages; a press or a sleep moves on to the next one."""
    queue = list(script)
    pressed = []

    def page():
        scene, rows = queue[0]
        return dict(scene=scene, size=list(SIZE), ocr=[dict(text=t, box=list(b), score=s) for t, b, s in rows])

    def advance(*args, **kwargs):
        if len(queue) > 1:
            queue.pop(0)
    patch_loop(monkeypatch, 'observe', lambda observer, deadline=None, **kw: page())

    def click(device, observer, box, label=None, **kw):
        pressed.append((label, list(box)))
        advance()
        return dict(passed=True, settled=page())
    patch_loop(monkeypatch, 'one_shot_click', click)
    monkeypatch.setattr(startup_wait.time, 'sleep', advance)
    return pressed


def test_the_title_is_pressed_once_and_the_wait_ends_on_the_main_screen(monkeypatch):
    pressed = stage(monkeypatch, [('UNKNOWN', LOGO), ('UNKNOWN', WARNING), ('UNKNOWN', TITLE_LOADING), ('TITLE', TITLE),
                                  ('LOADING', []), ('UNKNOWN', []), ('HOME', FEW)])
    journal = Journal()
    result = startup_wait.wait(None, None, journal, 'stamina')
    assert pressed == [('startup_touch_to_start', [760, 880, 400, 48])]
    assert result['page'] == 'HOME' and result['presses'] == 1 and result['looks'] == 7
    assert [name for name, _ in journal.rows] == ['startup_intent', 'startup_waited']
    # The line of the title screen that names the account is in no row of the journal.
    assert 'mail' not in str(journal.rows).lower()


def test_a_title_that_never_answers_is_pressed_three_times_and_no_more(monkeypatch):
    pressed = stage(monkeypatch, [('TITLE', TITLE)])
    clock = [0.0]
    monkeypatch.setattr(startup_wait.time, 'monotonic', lambda: clock.__setitem__(0, clock[0] + 10.0) or clock[0])
    result = startup_wait.wait(None, None, Journal(), 'mail', seconds=200.0)
    assert len(pressed) == 3 and result['presses'] == 3 and result['page'] == 'TITLE'


def test_a_daily_started_on_the_logo_waits_and_then_does_its_work(monkeypatch, tmp_path):
    # live pi-20261201-110019: the module exchange failed on the logo after seven seconds
    # and the rest of the list was skipped.
    pressed = stage(monkeypatch, [('UNKNOWN', LOGO), ('UNKNOWN', WARNING), ('TITLE', TITLE), ('LOADING', []), ('HOME', FEW)])
    folder = tmp_path / 'pi-test'
    folder.mkdir()
    result = daily_tasks.RUNNERS['stamina'](tmp_path, folder, None, None, Journal(), now=NOW)
    assert result['passed'] and result['reason'] == 'not_enough_enkephalin_to_assemble'
    assert pressed == [('startup_touch_to_start', [760, 880, 400, 48])]


def test_the_luxcavation_task_waits_out_the_startup_too(monkeypatch, tmp_path):
    from types import SimpleNamespace
    pressed = stage(monkeypatch, [('UNKNOWN', LOGO), ('TITLE', TITLE), ('LOADING', []), ('SHOP', [])])
    folder = tmp_path / 'pi-test'
    folder.mkdir()
    result = lux_run.run(tmp_path, folder, None, None, Journal(), 'experience', SimpleNamespace(slot=2),
                         lambda slot: {}, now=NOW)
    # The startup was waited out (one press on the title); what came after it is judged as always.
    assert pressed == [('startup_touch_to_start', [760, 880, 400, 48])]
    assert not result['passed'] and result['reason'] == 'lux_unexpected_page'


#: Live 2026-12-02 21:40 local, during the game's Thursday maintenance: the title
#: screen after "TOUCH TO START", read by the installed OCR from an adb screenshot.
#: Words and boxes only; the account line is left out.
MAINTENANCE = [('fmod', (64, 35, 128, 50), .968), ('Change Account', (78, 966, 170, 28), .999),
               ('Clear all caches', (300, 968, 168, 28), .999),
               ('You will be able to login after 12:00 (KST)', (678, 508, 560, 28), .982),
               ('Server is under Scheduled Maintenance.', (684, 468, 544, 30), .997),
               ('Close', (912, 680, 90, 36), 1.0), ('v.1.120.0', (1674, 952, 92, 36), .926)]


def test_a_maintenance_notice_over_the_title_screen_is_not_waited_out(monkeypatch):
    assert startup_wait.state(texts(MAINTENANCE), SIZE) == dict(kind='service', notice='scheduled_maintenance')
    journal, pressed = Journal(), stage(monkeypatch, [('TITLE', TITLE), ('TITLE', MAINTENANCE)])
    waited = startup_wait.wait(None, None, journal, 'stamina')
    # One press on "TOUCH TO START", the notice answers, and the wait ends at once.
    assert len(pressed) == 1 and waited['service'] == 'scheduled_maintenance' and waited['seconds'] < 5


def test_under_maintenance_every_daily_ends_with_the_games_own_line_and_presses_nothing(monkeypatch, tmp_path):
    from test_daily_tasks import play
    for task in ('stamina', 'claim', 'mail'):
        ended, pressed = play(monkeypatch, tmp_path, task, [('TITLE', MAINTENANCE)])
        assert pressed == [] and not ended['passed'] and ended['reason'] == 'server_scheduled_maintenance', task
        assert ended['notice'] == 'scheduled_maintenance' and not ended['input_sent']
        line = daily_tasks.say(ended)
        assert '例行维护' in line and '12:00 (KST)' in line
    # After "TOUCH TO START": the press is the startup wait's, the ending is the same.
    ended, pressed = play(monkeypatch, tmp_path, 'mail', [('TITLE', TITLE), ('TITLE', MAINTENANCE)])
    assert not ended['passed'] and ended['reason'] == 'server_scheduled_maintenance'
