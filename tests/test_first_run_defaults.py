"""A new player's first start, on an empty data folder, with the settings the interface shows.

Until 2026-12-20 seven of these eight starts failed before they played anything: only a team
whose settings were changed had a saved record, and every task asked for one. The ninth case
is a tab saved by an older version, which keeps "use the saved rotation" although nothing
was ever saved.
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'agent'), str(ROOT / 'tools')]
import recognition
from maalimbus.daily import lux_run
from maalimbus.mirror import mirror_schedule
from maalimbus.common.policies import Team
from maalimbus.common.storage import ProfileStore, read_json
from mxu_choices import resolve_options

PI = json.loads((ROOT / 'assets/interface.json').read_text(encoding='utf-8'))
PIPELINE = json.loads((ROOT / 'assets/resource/base/pipeline/mirror.json').read_text(encoding='utf-8'))


def case(name):
    return {'type': 'select', 'caseName': name}


def nodes(task, chosen):
    """What the agent reads from the pipeline after the client applied these choices."""
    effective = {name: dict(node) for name, node in PIPELINE.items()}
    own = next(t for t in PI['task'] if t['name'] == task).get('option') or []
    for names in (PI['global_option'], own):
        for node, changed in resolve_options(PI, names, chosen).items():
            held = effective.setdefault(node, {})
            held['attach'] = dict(held.get('attach') or {}, **changed.get('attach', {}))
    # The client hands the agent the node in its parsed form (v2).
    loop = effective['MirrorLoop']
    effective['MirrorLoop'] = dict(loop, action=dict(type='Custom', param=dict(
        custom_action_param=loop['custom_action_param'])))
    return effective


@pytest.fixture
def start(tmp_path, monkeypatch, capsys):
    """Start one task from the list; returns the record of the team that goes on to play."""
    import maalimbus.common.controller_lease as leases
    data = tmp_path / 'data'
    data.mkdir()
    monkeypatch.setenv('MAALIMBUS_DATA_PATH', str(data))
    monkeypatch.setattr(leases, 'lease_path', lambda path: tmp_path / 'first-run.lock')
    monkeypatch.setattr(recognition.InputPreflight, 'run', lambda *a: True)
    monkeypatch.setattr(recognition.runner, 'local_device', lambda *a, **k: object())
    monkeypatch.setattr(mirror_schedule, 'book_result', lambda *a, **k: None)
    played = []

    def loop(self, context, args):
        params = json.loads(args.custom_action_param)
        store, _ = recognition.loop_store(recognition.loop_parameters(params)[0], self.recognition.journal)
        played.append(ProfileStore(store.path.parent / 'user-team-profiles.json').team(store.team_slot))
        return True

    def stage(data, directory, observer, device, journal, task, build, *a, **k):
        played.append(build)
        return dict(passed=True, reason='lux_cleared', battles=1, input_sent=False, clicks_sent=0)

    monkeypatch.setattr(recognition.MirrorLoopAction, 'run', loop)
    monkeypatch.setattr(lux_run, 'run', stage)

    def run(task, chosen=None):
        owner = SimpleNamespace(
            callback_failure=None, journal=None,
            gift_catalog=lambda: recognition.GiftCatalog(ROOT / 'assets/resource/base'),
            theme_catalog=lambda: recognition.ThemeCatalog(ROOT / 'assets/resource/base'))
        context = SimpleNamespace(tasker=SimpleNamespace(controller=SimpleNamespace(info={'type': 'adb'})),
                                  get_node_data=nodes(task, chosen or {}).__getitem__)
        if task == 'mirror_loop':
            owner.gift_catalog()  # without the game's pictures this raises, and conftest skips the test by name
        entry = {'mirror_loop': 'mirror'}.get(task, task)
        args = SimpleNamespace(custom_action_param=json.dumps(dict(task=entry, directory=str(tmp_path / 'run'))),
                               node_name='MainTask')
        passed = recognition.MainTaskAction(owner).run(context, args)
        result = tmp_path / 'run/agent-result.json'
        return SimpleNamespace(passed=passed, team=played[-1] if played else None, data=data,
                               said=capsys.readouterr().out,
                               result=read_json(result) if result.exists() else {})
    return run


@pytest.mark.parametrize('task, chosen, team', [
    ('experience', {}, 1),
    ('thread', {}, 1),
    ('mirror_loop', {}, 1),
    ('mirror_loop', {'mirror_team_mode': case('single'), 'mirror_single_team': case('3')}, 3),
    ('mirror_loop', {'mirror_team_mode': case('rotation')}, 1),
    ('experience', {'global_team_2_systems': case('choose')}, 1),
    ('mirror_loop', {'mirror_team_mode': case('single'), 'mirror_single_team': case('1'),
                     'global_team_1_order': case('game')}, 1),
    ('mirror_loop', {'mirror_team_mode': case('rotation'), 'global_team_1_systems': case('choose'),
                     'global_team_1_keywords': {'type': 'checkbox', 'caseNames': ['Burn']}}, 1),
    ('mirror_loop', {'mirror_team_mode': case('saved')}, 1),
], ids=['exp', 'thread', 'mirror', 'mirror-single-3', 'mirror-rotation', 'exp-1-after-only-2-was-set-up',
        'mirror-1-follows-the-game', 'mirror-rotation-after-only-1-was-set-up', 'mirror-saved-with-nothing-saved'])
def test_a_first_start_plays(start, task, chosen, team):
    done = start(task, chosen)
    assert done.passed, done.result
    assert done.team.slot == team and done.team.deployment == ()


def test_every_team_of_a_rotation_can_take_its_turn(start):
    done = start('mirror_loop', {'mirror_team_mode': case('rotation')})
    assert [t.slot for t in ProfileStore(done.data / 'user-team-profiles.json').load()] == [1, 2, 3, 4, 5]
    assert '队伍 1、2、3、4、5 还没有设置' in done.said


@pytest.mark.parametrize('task, option', [('mirror_loop', 'mirror_single_team'), ('experience', 'experience_team')])
def test_a_team_with_settings_keeps_them_and_is_not_announced(start, tmp_path, task, option):
    mine = Team(2, frozenset({'Charge'}), allow=frozenset({'Golden Urn'}), keyword_order=('Charge',))
    store = ProfileStore(tmp_path / 'data/user-team-profiles.json')
    store.save([mine])
    before = store.path.read_bytes()
    done = start(task, {option: case('2')})
    assert done.passed and done.team == mine and store.path.read_bytes() == before
    assert '还没有设置' not in done.said


def test_editing_the_preferences_of_a_team_without_a_record_starts(start):
    done = start('mirror_loop', {'mirror_preferences': case('edit'), 'mirror_preference_slot': case('7'),
                                 'mirror_preference_allow': case('Awe')})
    assert done.passed, done.result
    assert ProfileStore(done.data / 'user-team-profiles.json').team(7).allow == {'Awe'}


def test_a_damaged_team_file_is_reported_in_words_and_left_alone(start, tmp_path):
    path = tmp_path / 'data/user-team-profiles.json'
    path.write_text('{"version": 1, "teams"', encoding='utf-8')
    done = start('experience')
    assert not done.passed and done.result['reason'] == 'lux_saved_team_not_found'
    assert '本次没有操作游戏' in done.result['user_message'] and not done.result['input_sent']
    assert path.read_text(encoding='utf-8') == '{"version": 1, "teams"'
