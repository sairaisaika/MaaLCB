"""After a restart, what the previous session of the same run left open is settled at once.

From 2026-11-26 to 11-29 six of sixteen stops were a record the previous session left
open that no page would answer: a battle owed after the game was closed in it (three
times), a team page the game had emptied, a skill purchase whose question was never
answered, and a native step that failed while the game was still loading. Each module
found its stale record on its own and stopped the run. `session_resume` applies one table
on the first pages of the next session; see its docstring.
"""
import json
from types import SimpleNamespace

import pytest

from maalimbus.mirror import session_resume
from maalimbus.team.deployment_transaction import DeploymentTransaction
from maalimbus.mirror.grace_transaction import GraceTransaction
from maalimbus.gifts.initial_transaction import InitialTransaction
from maalimbus.common.storage import write_json
from maalimbus.mirror.theme_transaction import ThemeTransaction

from test_shop_skill_question import CHOOSER, QUESTION, confirmed  # noqa: F401  (fixture)
from maalimbus.mirror.whole_source import whole_file

ORDER = [3, 4, 9, 1, 7, 2, 12, 5, 8, 10, 11, 6]


def loop_with(**records):
    fields = dict(shop_transaction=None, deployment_transaction=None, grace_transaction=None,
                  initial_transaction=None, theme_transaction=None)
    fields.update(records)
    return SimpleNamespace(run_id='scope', state={'session_resume': dict(previous_page=None, hold=False,
                                                                        battle_may_be_owed=False)}, **fields)


def page_frame(capture, index, scene):
    return capture(index, [['Exploring Floor 4', [56, 127, 346, 53], .99]], scene)


def test_a_shop_step_that_could_not_have_spent_is_retired_on_home(confirmed):
    tx, capture = confirmed                      # the chooser's Confirm: nothing paid yet
    loop = loop_with(shop_transaction=tx)
    actions = session_resume.reconcile(loop, 'HOME', page_frame(capture, 4, 'HOME'))
    assert actions == [dict(record='shop', stage='skill_replacement/skill_confirm_intent',
                            outcome='not_bought', page='HOME')]
    assert tx.data['pending'] is None and tx.data['visits']['1']['retired_after_restart'][-1]['spent'] is False
    assert loop.state['session_resume']['hold'] is False      # HOME does not end the check


def test_a_shop_step_that_may_have_spent_waits_outside_and_is_unknown_inside(confirmed):
    tx, capture = confirmed
    tx.reserve_skill_question_confirm('scope', '1', capture(4, QUESTION), [1158, 794, 124, 35])
    loop = loop_with(shop_transaction=tx)
    assert session_resume.reconcile(loop, 'HOME', page_frame(capture, 5, 'HOME')) == []
    assert loop.state['session_resume']['hold'] is True and tx.data['pending']['stage'] == 'skill_question_intent'
    actions = session_resume.reconcile(loop, 'MAP', page_frame(capture, 6, 'MAP'))
    assert actions[0]['outcome'] == 'unknown' and tx.data['pending'] is None
    assert 'coins_proven' not in tx.data                       # the next shelf is read afresh
    assert loop.state['session_resume'] is None                # the first page inside settles it


def test_a_shop_page_is_left_to_the_shop(confirmed):
    tx, capture = confirmed
    loop = loop_with(shop_transaction=tx)
    assert session_resume.reconcile(loop, 'SHOP', page_frame(capture, 4, 'SHOP')) == []
    assert tx.data['pending']['stage'] == 'skill_confirm_intent'


def test_unsubmitted_team_picks_are_reset_away_from_the_team_page(tmp_path):
    team = DeploymentTransaction(tmp_path / 'deployment.json')
    team.prepare('scope', ORDER, (0, 12))
    for index, card in enumerate(ORDER[:7]):
        team.intent('card', (index, 12), card)
        team.observe((index + 1, 12))
    loop = loop_with(deployment_transaction=team)
    assert session_resume.reconcile(loop, 'PRE_BATTLE_TEAM', None) == []      # its own page
    loop.state['session_resume'] = dict(previous_page=None, hold=False, battle_may_be_owed=False)
    actions = session_resume.reconcile(loop, 'MAP', None)
    assert actions == [dict(record='deployment', stage='picks', outcome='reset', page='MAP')]
    saved = DeploymentTransaction(tmp_path / 'deployment.json').data
    assert saved['sequence'] == [] and saved['dropped_sequences'][-1] == ORDER[:7]


def test_grace_initial_and_theme_records_follow_the_table(tmp_path):
    write_json(tmp_path / 'grace.json', dict(scope='scope', requested=['1'], budget=60, selected=[], spent=0,
                                             available=60, pending=dict(card='1', cost=30), proofs=[]))
    write_json(tmp_path / 'initial.json', dict(scope='scope', keyword='Charge', selected=[], proofs=[],
                                               pending=dict(row=1, title='x', before=0, capacity=1)))
    write_json(tmp_path / 'theme.json', dict(scope='scope', selected=[], pending=dict(floor=2, name='x', proof='p')))
    grace = GraceTransaction(tmp_path / 'grace.json')
    initial = InitialTransaction(tmp_path / 'initial.json')
    theme = ThemeTransaction(tmp_path / 'theme.json')
    loop = loop_with(grace_transaction=grace, initial_transaction=initial, theme_transaction=theme)
    # The starlight page itself is the grace's own; the pack page retires the theme choice.
    actions = session_resume.reconcile(loop, 'THEME_PACKS', None)
    assert {(a['record'], a['outcome']) for a in actions} == {
        ('grace', 'unknown'), ('initial_gift', 'retired'), ('theme_pack', 'retired')}
    assert grace.data['pending'] is None and grace.data['available'] is None
    assert initial.data['pending'] is None and theme.data['pending'] is None
    # Another run's records are never touched.
    write_json(tmp_path / 'theme.json', dict(scope='other', selected=[], pending=dict(floor=2, name='x', proof='p')))
    loop = loop_with(theme_transaction=ThemeTransaction(tmp_path / 'theme.json'))
    assert session_resume.reconcile(loop, 'THEME_PACKS', None) == []


def test_a_previous_session_that_ended_in_a_battle_owes_it_on_the_first_map(tmp_path):
    runtime = tmp_path / 'runtime'
    old, other, current = runtime / 'pi-20261129-010000', runtime / 'pi-20261129-011000', runtime / 'pi-20261129-020000'
    for folder in (old, other, current):
        folder.mkdir(parents=True)
    write_json(old / 'agent-result.json', dict(run_ledger=dict(run='scope'),
                                               last_page_observation=dict(page='BATTLE_HUD')))
    # A later folder of another task (close game) has no run ledger and is skipped.
    write_json(other / 'agent-result.json', dict(reason='game_closed'))
    assert session_resume.previous_page(current, 'scope') == 'BATTLE_HUD'
    # A killed session with no result: the journal's last observed scene.
    killed = runtime / 'pi-20261129-015000'
    killed.mkdir()
    (killed / 'events.jsonl').write_text('\n'.join(json.dumps(row) for row in (
        dict(event='mirror_loop_start', run_scope='scope'), dict(event='map_observed', scene='MAP'),
        dict(event='map_observed', scene='PRE_BATTLE_TEAM'))) + '\n', encoding='utf-8')
    assert session_resume.previous_page(current, 'scope') == 'PRE_BATTLE_TEAM'
    store = SimpleNamespace(data=dict(active=dict(id='scope')))
    loop = SimpleNamespace(store=store, run_id='scope', directory=current, state={})
    armed = session_resume.arm(loop)
    assert armed['battle_may_be_owed'] is True
    loop.state['session_resume'] = armed
    for name in ('shop_transaction', 'deployment_transaction', 'grace_transaction',
                 'initial_transaction', 'theme_transaction'):
        setattr(loop, name, None)
    session_resume.reconcile(loop, 'HOME', None)
    assert 'battle_may_be_owed' not in loop.state                 # not before the dungeon
    session_resume.reconcile(loop, 'MAP', None)
    assert loop.state['battle_may_be_owed'] is True and loop.state['session_resume'] is None
    # No open run of this scope: nothing to settle.
    assert session_resume.arm(SimpleNamespace(store=SimpleNamespace(data=dict(active=None)), run_id='scope',
                                              directory=current, state={})) is None


def test_the_runner_arms_once_and_the_map_offers_the_owed_node():
    from pathlib import Path
    source = whole_file(Path(__file__).resolve().parents[1] / 'src/maalimbus/mirror/runner.py')
    assert source.count('arm_session_resume(self)') == 1 and "_session_resume_armed" in source
    assert "after='the_previous_session_ended_in_a_battle'" in source
    assert 'not resume_hold' in source
