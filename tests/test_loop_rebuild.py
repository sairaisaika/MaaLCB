"""A Mirror loop built again inside its task goes on with that task.

The agent builds the loop again after an error (2026-12-10). Until 2026-12-20 the new loop
counted the requested runs from the moment it was built, so three runs asked for became
three more, and it was told the last page of an earlier task instead of the broken loop's.
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'agent'))

import recognition  # noqa: E402
from maalimbus.mirror import runner, session_resume  # noqa: E402
from maalimbus.common.storage import write_json  # noqa: E402
from recognition import Journal, LimbusRecognition, MirrorLoopAction  # noqa: E402


class Controller:
    info = dict(type='adb', adb_path='fake-adb', adb_serial='test-device')

    def set_screenshot_target_long_side(self, value):
        pass


@pytest.fixture
def task(tmp_path, monkeypatch):
    """`start(script)`: one Mirror loop action whose loops run `script[0]`, `script[1]`, ..."""
    data = tmp_path / 'config'
    data.mkdir()
    monkeypatch.setattr(recognition, 'data_directory', lambda *a: data)
    monkeypatch.setattr(recognition, 'RESUME_PAUSE', 0.0)
    monkeypatch.setitem(recognition._STOP, 'tasker', None)
    (data / 'user-run-ledger.json').write_text(json.dumps(dict(
        version=1, team_slots=[3], rotation=0, completed_runs=7, receipts=[],
        active=None)), encoding='utf-8')
    directory = tmp_path / 'run'

    def start(script, **params):
        loops = []

        def run(self, **kwargs):
            loops.append(self)
            return script[min(len(loops), len(script)) - 1](self)
        monkeypatch.setattr(runner.MirrorRunner, 'run', run)
        context = SimpleNamespace(tasker=SimpleNamespace(controller=Controller(), stopping=False))
        reader = LimbusRecognition('en', Journal(directory))
        argv = SimpleNamespace(node_name='MirrorLoop', custom_action_param=json.dumps(dict(
            directory=str(directory), run_store=str(data / 'user-run-ledger.json'), **params)))
        returned = MirrorLoopAction(reader).run(context, argv)
        result = json.loads((directory / 'agent-result.json').read_text(encoding='utf-8'))
        rows = [json.loads(line) for line in (directory / 'events.jsonl').read_text(encoding='utf-8').splitlines()]
        return SimpleNamespace(returned=returned, result=result, rows=rows, loops=loops, recognition=reader,
                               named=lambda event: [row for row in rows if row['event'] == event])
    return start


def finished(loop):
    """The broken loop delivered one complete run, was in a battle, and had sent 41 inputs."""
    loop.store.data['completed_runs'] += 1
    write_json(loop.store.path, loop.store.data)
    loop.state['last_named_page'] = 'BATTLE_HUD'
    loop.artifacts['clicks_sent'] = 41
    raise KeyError('floor')


def test_the_runs_asked_for_are_counted_from_the_start_of_the_task(task):
    def second(loop):
        assert loop._verified_runs() == 1
        assert loop._run_count_reached() is None
        loop.store.data['completed_runs'] += 1
        assert loop._run_count_reached() == dict(target=2, completed=2)
        return loop.summary()
    done = task([finished, second], run_count=2)
    assert len(done.loops) == 2 and done.result['verified_runs']['completed'] == 2
    assert done.result['clicks_sent'] == 41            # the broken loop's inputs are not forgotten


def test_the_rebuilt_loop_is_told_where_the_broken_one_was(task):
    armed = []
    def second(loop):
        armed.append(session_resume.arm(loop))
        return loop.summary()
    task([finished, second], run_count=2)
    assert armed == [dict(previous_page='BATTLE_HUD', battle_may_be_owed=True, hold=False)]


@pytest.mark.parametrize('state,expected', [
    (dict(last_named_page='SHOP'), dict(previous_page='SHOP', battle_may_be_owed=False)),
    # Broken on the way in: what the session was armed with has not been answered yet.
    (dict(last_named_page='MIRROR_ENTRY', session_resume=dict(previous_page='BATTLE_HUD', hold=False)),
     dict(previous_page='BATTLE_HUD', battle_may_be_owed=True)),
    (dict(last_named_page='MIRROR_ENTRY'), dict(previous_page='MIRROR_ENTRY', battle_may_be_owed=False)),
    # Settled on the map, the owed node not pressed yet.
    (dict(last_named_page='MAP', session_resume=None, battle_may_be_owed=True),
     dict(previous_page='MAP', battle_may_be_owed=True)),
    ({}, dict(previous_page=None, battle_may_be_owed=False))])
def test_what_a_broken_loop_hands_on(state, expected):
    assert session_resume.carry(SimpleNamespace(state=state)) == expected


def stuck(loop):
    """The loop returned a stop the rescue table lets the task get out of."""
    loop.state['last_named_page'] = 'BATTLE_HUD'
    return dict(loop.summary(), passed=False, reason='the_battle_stayed_unreadable')


def test_a_stop_the_table_names_restarts_the_game_and_goes_on(task, monkeypatch, capsys):
    restarts = []
    monkeypatch.setattr(recognition, 'restart_game', lambda *a: restarts.append(a[2]) or True)
    done = task([stuck, lambda loop: loop.summary()], run_count=1)
    assert restarts == ['mirror'] and len(done.loops) == 2 and not done.named('mirror_loop_error')
    row, = done.named('mirror_stop_recovery_started')
    assert row['action'] == 'restart_game' and row['page_before'] == 'BATTLE_HUD' and row['unread'] is True


def test_the_rescue_ends_after_its_limit_and_says_when_the_game_did_not_come_back(task, monkeypatch):
    restarts = []
    monkeypatch.setattr(recognition, 'restart_game', lambda *a: restarts.append(1) or True)
    done = task([stuck], run_count=1)
    assert len(restarts) == 2 and done.result['reason'] == 'the_battle_stayed_unreadable'
    monkeypatch.setattr(recognition, 'restart_game', lambda *a: False)
    done = task([stuck], run_count=1)
    assert done.result['restart_failed'] is True and done.result['reason'] == 'the_battle_stayed_unreadable'


def test_a_crash_after_stop_builds_no_other_loop(task, monkeypatch):
    monkeypatch.setattr(recognition, 'stop_requested', lambda: True)
    done = task([finished], run_count=2)
    assert len(done.loops) == 1 and not done.named('mirror_loop_resumed')


def test_a_latched_callback_failure_does_not_reach_the_next_loop(task):
    seen = []
    def broken(loop):
        reader.append(1)
        raise RuntimeError('callback')
    reader = []
    def second(loop):
        seen.append(True)
        return loop.summary()
    done = task([broken, second], run_count=1)
    assert seen and done.recognition.callback_failure is None
