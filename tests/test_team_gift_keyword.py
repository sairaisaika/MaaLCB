"""The starting gifts follow the team that plays the run, not a constant and not a file.

`mirror_initial_keyword` is `saved` unless the player names a system. The run then used the
constant `bleed` (D32), and later one lookup per task in the client's settings file. The
player, 2026-12-20: team 2 was set to Charge and Tremor and still picked gifts by another
team's systems. A rotation kept the first team's systems for every run of the task, the
first tab's team counted for every tab, and an old installation's file was read too.
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import maalimbus.mirror.runner as runner
from maalimbus.report import decision_log
from maalimbus.common.policies import Team
from maalimbus.mirror.run_wiring import start_run_state
from maalimbus.common.storage import ProfileStore, RunStore

#: The system headers of the starting-gift page, as it prints them in two rows of four.
COLUMNS = {name: [288 + 224 * (n % 4), 250 + 295 * (n // 4), 76, 30] for n, name in enumerate(
    ('Burn', 'Bleed', 'Tremor', 'Rupture', 'Sinking', 'Poise', 'Charge', 'Slash'))}
TEAMS = (Team(1, frozenset({'Bleed'})),
         Team(2, frozenset({'Charge', 'Tremor'}), keyword_order=('Tremor', 'Charge')),
         Team(3, frozenset()), Team(4, frozenset({'Pierce'})))


class Notes:
    def __init__(self):
        self.rows = []

    def record(self, event, **fields):
        self.rows.append((event, fields))

    def named(self, event):
        return [fields for name, fields in self.rows if name == event]


class GiftPage:
    """The starting-gift page with nothing chosen yet, read afresh each time."""

    def __init__(self, directory):
        self.directory, self.reads = directory, 0

    def observe(self, deadline=None):
        self.reads += 1
        ocr = [dict(text=name, box=box, score=.99) for name, box in COLUMNS.items()]
        ocr += [dict(text='Selected E.G.O Gift', box=[1176, 220, 330, 42], score=.99),
                dict(text='Refuse Gift', box=[1256, 865, 150, 28], score=.99),
                dict(text='0/2', box=[1678, 847, 74, 60], score=.99)]
        return dict(scene='INITIAL_GIFTS', image_sha256='page-%d' % self.reads, size=[1920, 1080],
                    frame=None, ocr=ocr)


def opened(loop, notes):
    """Play one step on the page; the system whose column it opened."""
    before = len(notes.named('initial_gift_preview_requested'))
    loop.step()
    asked = notes.named('initial_gift_preview_requested')
    assert len(asked) == before + 1
    x, y = [fields for event, fields in notes.rows if event == 'window_intent'][-1]['point'][:2]
    return next(name for name, (left, top, w, h) in COLUMNS.items()
                if left <= x <= left + w and top <= y <= top + h)


def played(tmp_path, monkeypatch, slots, settings):
    monkeypatch.setattr(runner.time, 'sleep', lambda *a, **k: None)
    ProfileStore(tmp_path / 'user-team-profiles.json').save(TEAMS)
    store = RunStore(tmp_path / 'user-run-ledger.json', [SimpleNamespace(slot=slot) for slot in slots])
    notes = Notes()
    loop = runner.MirrorRunner(runner.FakeDevice(), settings=dict(settings, rounds=1, interval=0, recovery_tries=0),
                               directory=tmp_path, journal=notes, store=store, run_id=store.start())
    loop.observer = GiftPage(tmp_path)
    return loop, store, notes


def next_run(loop, store):
    """What the loop does when a run is settled and the next one opens."""
    store.data = dict(store.data, active=None, rotation=(store.data['rotation'] + 1) % len(store.slots))
    loop.run_id = store.start()
    start_run_state(loop.state)


def test_each_run_of_one_task_opens_its_own_teams_column(tmp_path, monkeypatch):
    loop, store, notes = played(tmp_path, monkeypatch, [1, 2], dict(gift_from_team=True))
    assert opened(loop, notes) == 'Bleed'
    next_run(loop, store)
    assert opened(loop, notes) == 'Tremor'      # the player's first keyword, not the alphabet
    next_run(loop, store)
    assert opened(loop, notes) == 'Bleed'
    said = notes.named('starting_gift_systems')
    assert [(row['team'], row['keyword']) for row in said] == [(1, 'bleed'), (2, 'tremor+charge'), (1, 'bleed')]
    assert decision_log.lines('starting_gift_systems', said[1]) == [
        '队伍 2 的初始藏品按它的体系选：震颤 Tremor > 充能 Charge。']


def test_no_settings_file_of_any_installation_is_read(tmp_path, monkeypatch):
    # The reading this replaced: the first tab of the first client file found, also under
    # the data folder's neighbour dist/MaaLimbus/config of an old installation.
    def client(slot):
        return json.dumps({'instances': [{'tasks': [{'optionValues': {
            'mirror_team_mode': {'type': 'select', 'caseName': 'single'},
            'mirror_single_team': {'type': 'select', 'caseName': slot}}}]}]})
    data = tmp_path / 'config'
    old = tmp_path / 'dist/MaaLimbus/config'
    for place in (data, old):
        place.mkdir(parents=True)
        (place / 'mxu-MaaLimbus.json').write_text(client('1'), encoding='utf-8')
    loop, _, notes = played(data, monkeypatch, [2], dict(gift_from_team=True))
    assert opened(loop, notes) == 'Tremor'


def test_the_players_own_choice_holds_for_every_team(tmp_path, monkeypatch):
    loop, store, notes = played(tmp_path, monkeypatch, [1, 2], dict(gift_keyword='poise'))
    assert opened(loop, notes) == 'Poise'
    next_run(loop, store)
    assert opened(loop, notes) == 'Poise' and not notes.named('starting_gift_systems')


@pytest.mark.parametrize('slot,why', [(3, '没有选体系'), (4, '选的体系没有初始藏品'), (9, '没有选体系')])
def test_a_team_without_a_usable_system_keeps_the_fallback_and_says_so(tmp_path, monkeypatch, slot, why):
    loop, _, notes = played(tmp_path, monkeypatch, [slot], dict(gift_from_team=True))
    assert opened(loop, notes) == 'Bleed'
    said, = notes.named('starting_gift_systems')
    assert decision_log.lines('starting_gift_systems', said) == [
        '队伍 %d %s，初始藏品按 流血 Bleed 选。可以在「设置」里给这支队伍改体系。' % (slot, why)]


def test_a_changed_record_counts_at_the_next_look(tmp_path, monkeypatch):
    """Settings applied between two runs, or before a resume, are what the page is played by."""
    loop, _, notes = played(tmp_path, monkeypatch, [1], dict(gift_from_team=True))
    ProfileStore(tmp_path / 'user-team-profiles.json').save([Team(1, frozenset({'Sinking'}))])
    assert opened(loop, notes) == 'Sinking'


@pytest.mark.parametrize('chosen,expected', [('saved', dict(gift_from_team=True)), ('poise', dict(gift_keyword='poise'))])
def test_the_mirror_task_hands_the_choice_to_the_run(tmp_path, monkeypatch, chosen, expected):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'agent'))
    import recognition
    import maalimbus.common.controller_lease as leases
    nodes = json.loads((recognition.ROOT / 'assets/resource/base/pipeline/mirror.json').read_text(encoding='utf-8'))
    nodes['MirrorInitialKeyword']['attach']['keyword'] = chosen
    nodes['MirrorLoop'] = dict(action=dict(param=dict(custom_action_param=nodes['MirrorLoop']['custom_action_param'])))
    monkeypatch.setattr(leases, 'lease_path', lambda path: tmp_path / 'unit.lock')
    monkeypatch.setattr(recognition, 'data_directory', lambda *a: tmp_path)
    monkeypatch.setattr(recognition.InputPreflight, 'run', lambda *a: True)
    monkeypatch.setattr(recognition.GlobalSettingsAction, 'apply', lambda *a, **k: True)
    seen = []
    monkeypatch.setattr(recognition.MirrorLoopAction, 'run',
                        lambda self, context, args: seen.append(json.loads(args.custom_action_param)) or True)
    context = SimpleNamespace(tasker=SimpleNamespace(controller=SimpleNamespace()), get_node_data=nodes.__getitem__)
    args = SimpleNamespace(custom_action_param=json.dumps(dict(task='mirror', directory=str(tmp_path))), node_name='MirrorTask')
    assert recognition.MainTaskAction(SimpleNamespace(callback_failure=None, journal=None)).run(context, args)
    assert {key: value for key, value in seen[0].items() if key.startswith('gift_') and key not in ('gift_plan', 'gift_search')} == expected
