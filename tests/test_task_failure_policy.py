"""After a task fails, the rest of the list continues or is skipped, as the user chose.

Asked for on 2026-11-29: the task list kept running "close game" and "close emulator"
after every failed Mirror run, so each fix began from a cold restart. With "stop", later
tasks of this program skip without touching the game; the client's own special tasks
(ending its own process, say) are not this program's and still run.
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'agent'))
import recognition  # noqa: E402


def nodes(mode):
    return lambda name: {'attach': {'mode': mode}} if name == 'Global_global_task_failure' else {}


def test_the_policy_reads_the_setting_and_defaults_to_continue():
    assert recognition.task_failure_policy(nodes('stop')) == 'stop'
    assert recognition.task_failure_policy(nodes('continue')) == 'continue'
    def missing(name):
        raise KeyError(name)
    assert recognition.task_failure_policy(missing) == 'continue'
    with pytest.raises(ValueError):
        recognition.task_failure_policy(nodes('retry'))


@pytest.mark.parametrize('mode,skipped', [('stop', True), ('continue', False)])
def test_a_later_task_skips_only_when_the_list_stops(tmp_path, monkeypatch, mode, skipped):
    monkeypatch.setitem(recognition._TASK_LIST, 'failed', None)
    ran = []
    action = recognition.MainTaskAction(SimpleNamespace(journal=None))
    def body(self, context, argv):
        task = json.loads(argv.custom_action_param)['task']
        if recognition._TASK_LIST['failed'] and recognition.task_failure_policy(context.get_node_data) == 'stop':
            return False
        ran.append(task)
        return task != 'mirror'
    monkeypatch.setattr(recognition.MainTaskAction, '_run', body)
    context = SimpleNamespace(get_node_data=nodes(mode))
    argv = lambda task: SimpleNamespace(custom_action_param=json.dumps(dict(task=task, directory=str(tmp_path))),
                                        node_name=task)
    assert action.run(context, argv('open_game')) is True
    assert action.run(context, argv('mirror')) is False
    assert recognition._TASK_LIST['failed'] == 'mirror'
    action.run(context, argv('close_game'))
    assert ('close_game' in ran) is (not skipped)


def test_the_skip_writes_its_reason_and_sends_nothing(tmp_path, monkeypatch):
    monkeypatch.setitem(recognition._TASK_LIST, 'failed', 'mirror')
    action = recognition.MainTaskAction(SimpleNamespace(journal=None))
    argv = SimpleNamespace(custom_action_param=json.dumps(dict(task='close_game', directory=str(tmp_path / 'run'))),
                           node_name='close_game')
    assert action.run(SimpleNamespace(get_node_data=nodes('stop')), argv) is False
    result = json.loads((tmp_path / 'run' / 'agent-result.json').read_text(encoding='utf-8'))
    assert result['reason'] == 'an_earlier_task_in_the_list_failed' and result['input_sent'] is False
    assert result['failed_task'] == 'mirror'


def test_the_setting_is_offered_first_in_the_global_settings():
    pi = json.loads((ROOT / 'assets/interface.json').read_text(encoding='utf-8'))
    assert pi['global_option'][0] == 'global_task_failure'
    assert pi['setting'][0]['option'] == ['global_task_failure', 'global_task_log']
    option = pi['option']['global_task_failure']
    assert [case['name'] for case in option['cases']] == ['continue', 'stop'] and option['default_case'] == 'continue'
