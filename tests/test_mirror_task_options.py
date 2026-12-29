import pytest
from maalimbus.settings.mirror_task_options import collect


def nodes(keyword='saved', search='saved', steps='saved', battle='saved', runs='saved', skill=None):
    data={'MirrorInitialKeyword': {'attach': {'keyword': keyword}},
          'MirrorGiftSearch': {'attach': {'mode': search}},
          'MirrorRunBounds': {'attach': {'steps': steps}},
          'MirrorRunCount': {'attach': {'run_count': runs}},
          'MirrorBattleAssignment':{'attach':{'mode':battle}}}
    if skill is not None:
        data['MirrorShopSkillMode']={'attach':{'mode':skill}}
    return data.__getitem__


def test_saved_options_preserve_existing_launch_and_loop_defaults():
    assert collect(nodes()) == {}


def test_distinct_nodes_keep_all_three_runtime_preferences():
    assert collect(nodes('poise', 'refuse', 120)) == dict(
        gift_keyword='poise', gift_search='refuse', steps=120)


def test_the_named_run_count_is_kept_apart_from_the_step_bound():
    """Two independent settings: the step bound is one window, the count is whole runs."""
    assert collect(nodes(steps=120, runs=3)) == dict(steps=120, run_count=3)


def test_no_named_run_count_is_not_a_zero_count():
    """'saved' leaves the launch's own setting alone; the window is not told 'stop at 0'."""
    assert collect(nodes(runs='saved')) == {}


def test_a_run_count_without_a_step_bound_still_travels():
    assert collect(nodes(runs=2)) == dict(run_count=2)


@pytest.mark.parametrize('args', [('unknown','saved','saved'),
    ('saved','select','saved'), ('saved','saved',True),
    ('saved','saved',0), ('saved','saved',2001)])
def test_invalid_or_paid_search_options_stop(args):
    with pytest.raises(ValueError):
        collect(nodes(*args))


@pytest.mark.parametrize('runs', [True, False, -1, 51, 'many', 1.0])
def test_invalid_run_counts_stop(runs):
    with pytest.raises(ValueError):
        collect(nodes(runs=runs))


@pytest.mark.parametrize('mode',['win_rate','damage','observe'])
def test_battle_mode_survives_other_independent_options(mode):
    assert collect(nodes('poise','refuse',120,mode))==dict(
        gift_keyword='poise',gift_search='refuse',steps=120,battle_assignment=mode)


def test_unknown_battle_mode_is_rejected():
    with pytest.raises(ValueError):collect(nodes(battle='unknown'))


def test_the_skill_replacement_is_off_unless_the_player_chooses_it():
    # Offered as "Skill Replacement Check" until 2026-11-23 (it selected and cancelled,
    # never bought) and back since 2026-11-27 as a purchase, Confirm and receipt included.
    import json
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]/'assets'
    pi=json.loads((root/'interface.json').read_bytes())
    assert pi['option']['mirror_shop_skill_mode']['default_case']=='off'
    pipeline=json.loads((root/'resource/base/pipeline/mirror.json').read_bytes())
    assert pipeline['MirrorShopSkillMode']['attach']['mode']=='off'
    for mode in ('off','keep_one_each','keep_one_s2','front_keep_s2','all_keep_none'):
        assert collect(nodes(steps=120,skill=mode))==dict(steps=120,shop_skill_mode=mode)
    # The switch on: whose skills and the two "keep one" boxes name the mode.
    def on(who=None,keep=None):
        data=nodes(steps=120,skill='on')
        get=lambda name:{'MirrorShopSkillWho':{'attach':{} if who is None else {'who':who}},
                         'MirrorShopSkillKeep':{'attach':keep or {}}}.get(name) or data(name)
        return collect(get)['shop_skill_mode']
    assert on()=='front_keep_none'
    assert on('front',{'keep_s2':True})=='front_keep_s2'
    assert on('all',{'keep_s1':True,'keep_s2':True})=='all_keep_s1s2'
    assert on('all',{'keep_s1':True})=='all_keep_s1'
    with pytest.raises(ValueError,match='Unknown shop skill policy'):
        on('backups_only')
    with pytest.raises(ValueError,match='Unknown shop skill policy'):
        collect(nodes(skill='unlimited'))
