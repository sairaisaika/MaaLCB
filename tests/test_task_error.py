"""An error inside one task is that task's ending, not a silent end of the whole list.

Until 2026-12-20 an exception nothing expected latched the Agent: the task left no result,
its history row had no reason, and every later task of the list was refused without a word.
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'agent'))
import recognition  # noqa: E402
from maalimbus.report import run_history  # noqa: E402
from maalimbus.mirror.mirror_schedule import LEDGER  # noqa: E402


@pytest.fixture
def agent(tmp_path, monkeypatch):
    import maalimbus.common.controller_lease as leases
    monkeypatch.setattr(leases, 'lease_path', lambda path: tmp_path / 'unit.lock')
    monkeypatch.setattr(recognition, 'data_directory', lambda *a: tmp_path / 'config')
    monkeypatch.setattr(recognition.InputPreflight, 'run', lambda *a: True)
    monkeypatch.setattr(recognition, 'finish_task', lambda directory, task: None)
    monkeypatch.setitem(recognition._TASK_LIST, 'failed', None)
    monkeypatch.setitem(recognition._STOP, 'tasker', None)
    return recognition.MainTaskAction(SimpleNamespace(callback_failure=None, journal=None))


def context(mode='continue', stopping=False, nodes=None):
    values = {'Global_global_task_failure': {'attach': {'mode': mode}}, **(nodes or {})}
    return SimpleNamespace(get_node_data=lambda name: values[name],
                           tasker=SimpleNamespace(stopping=stopping, controller=SimpleNamespace(info={'type': 'adb'})))


def argv(task, directory):
    return SimpleNamespace(custom_action_param=json.dumps(dict(task=task, directory=str(directory))), node_name=task)


def saved(directory):
    return json.loads((directory / 'agent-result.json').read_text(encoding='utf-8'))


def events(directory):
    return [json.loads(line) for line in (directory / 'events.jsonl').read_text(encoding='utf-8').splitlines()]


def break_open_game(monkeypatch):
    from maalimbus.device import game_launch
    def broken(*args, **kwargs):
        raise AttributeError("'NoneType' object has no attribute 'get'\nsecond line")
    monkeypatch.setattr(game_launch, 'open_game', broken)


def test_the_error_becomes_the_written_result_and_the_history_reason(agent, tmp_path, monkeypatch):
    break_open_game(monkeypatch)
    assert agent.run(context(), argv('open_game', tmp_path / 'one')) is False
    result = saved(tmp_path / 'one')
    assert result['reason'] == 'task_stopped_by_an_error' and result['error_type'] == 'AttributeError'
    assert result['error'] == "'NoneType' object has no attribute 'get'"
    assert '程序自己出错' in result['user_message'] and 'stopped_on_request' not in result
    # What went out before the error is unknown: the result claims neither yes nor no.
    assert result['input_sent'] is None and 'clicks_sent' not in result
    rows = events(tmp_path / 'one')
    assert 'in broken' in next(row for row in rows if row['event'] == 'callback_failed')['traceback']
    assert (tmp_path / 'one' / 'run.log').is_file()
    assert run_history.summary('one', rows, task='open_game', result=result)['reason'] == 'task_stopped_by_an_error'
    assert agent.recognition.callback_failure is None


@pytest.mark.parametrize('mode,reason', [('continue', 'game_closed'), ('stop', 'an_earlier_task_in_the_list_failed')])
def test_the_rest_of_the_list_follows_the_users_setting(agent, tmp_path, monkeypatch, mode, reason):
    from maalimbus.device import device_tasks
    break_open_game(monkeypatch)
    monkeypatch.setattr(device_tasks, 'run', lambda *a, **k: dict(passed=True, reason='game_closed', input_sent=True))
    agent.run(context(mode), argv('open_game', tmp_path / 'one'))
    assert agent.run(context(mode), argv('close_game', tmp_path / 'two')) is (mode == 'continue')
    assert saved(tmp_path / 'two')['reason'] == reason


def test_a_failure_latched_in_one_task_does_not_refuse_the_next(agent, tmp_path, monkeypatch):
    from maalimbus.device import device_tasks
    monkeypatch.setattr(device_tasks, 'run', lambda *a, **k: dict(passed=True, reason='game_closed', input_sent=True))
    agent.recognition.callback_failure = dict(callback='MapObservation', error_type='KeyError', error="'floor'")
    assert agent.run(context(), argv('close_game', tmp_path / 'next')) is True
    cleared = next(row for row in events(tmp_path / 'next') if row['event'] == 'earlier_callback_failure_cleared')
    assert cleared['callback'] == 'MapObservation' and cleared['error_type'] == 'KeyError'
    assert agent.recognition.callback_failure is None


def test_an_error_while_stop_is_pressed_says_the_player_stopped_it(agent, tmp_path, monkeypatch):
    break_open_game(monkeypatch)
    assert agent.run(context(stopping=True), argv('open_game', tmp_path / 'one')) is False
    result = saved(tmp_path / 'one')
    assert result['stopped_on_request'] and '停止请求' in result['user_message']
    assert result['reason'] == 'task_stopped_by_an_error' and result['error_type'] == 'AttributeError'


def mirror_nodes():
    return {
        'MirrorLoop': {'action': {'param': {'custom_action_param': {}}}},
        **{name: {'attach': {field: 'saved'}} for name, field in (
            ('MirrorShopPolicy', 'shop_policy'), ('MirrorShopRefreshLimit', 'shop_refreshes'),
            ('MirrorShopCoinReserve', 'shop_reserve_coins'))}}


@pytest.fixture
def mirror(agent, monkeypatch):
    """The Mirror branch with its settings already in place; the loop itself is the test's."""
    from maalimbus.settings import mirror_preferences, mirror_task_options
    from maalimbus.mirror import mirror_starlight
    from maalimbus import team_gift_keyword
    monkeypatch.setattr(recognition.GlobalSettingsAction, 'apply', lambda *a, **k: None)
    monkeypatch.setattr(mirror_preferences, 'collect', lambda get: None)
    monkeypatch.setattr(mirror_starlight, 'collect', lambda get: (None, None))
    monkeypatch.setattr(mirror_starlight, 'apply', lambda *a: None)
    monkeypatch.setattr(mirror_task_options, 'collect', lambda get: {})
    monkeypatch.setattr(team_gift_keyword, 'systems', lambda directory: [])
    return agent


def test_an_error_after_a_finished_mirror_loop_keeps_the_finished_result(mirror, tmp_path, monkeypatch, capsys):
    """The loop was inside the settings' own try: a broken day ledger read as rejected settings."""
    def loop(self, context, args):
        directory = json.loads(args.custom_action_param)['directory']
        recognition.write_loop_result(directory, dict(passed=True, reason='mirror_runs_completed', clicks_sent=812,
                                                      verified_runs=dict(completed=1, target=1)))
        (tmp_path / 'config').mkdir(exist_ok=True)
        (tmp_path / 'config' / LEDGER).write_text('[]', encoding='utf-8')
        return True
    monkeypatch.setattr(recognition.MirrorLoopAction, 'run', loop)
    assert mirror.run(context(nodes=mirror_nodes()), argv('mirror', tmp_path / 'run')) is True
    result = saved(tmp_path / 'run')
    assert result['passed'] and result['reason'] == 'mirror_runs_completed' and result['clicks_sent'] == 812
    names = [row['event'] for row in events(tmp_path / 'run')]
    assert 'mirror_day_not_booked' in names and 'main_task_stopped' not in names
    assert '不影响已经打完的结果' in capsys.readouterr().out


def test_a_mirror_loop_that_broke_before_writing_leaves_a_result(mirror, tmp_path, monkeypatch):
    def broken(params):
        raise ValueError('Unknown shop policy')
    monkeypatch.setattr(recognition, 'loop_parameters', broken)
    assert mirror.run(context(nodes=mirror_nodes()), argv('mirror', tmp_path / 'run')) is False
    result = saved(tmp_path / 'run')
    assert result['reason'] == 'task_stopped_by_an_error' and result['error'] == 'Unknown shop policy'
    assert 'callback_failed' in [row['event'] for row in events(tmp_path / 'run')]
