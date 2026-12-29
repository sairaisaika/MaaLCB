"""Keyword fusion: other keywords' gifts in, one gift of the team's first keyword out.

The grid is read from pixels (fusion_grid); the reading below is the live lit list of
pi-20261129-111303 frame-0216 (Charge II, Burn II, Tremor I, Charge I), whose gifts are
all of the team's keywords, plus made-up spares for the fusing path.
"""
from maalimbus.gifts import fusion_grid
from maalimbus.gifts.fusion_vision import next_input

TEAM = ['Burn', 'Charge', 'Tremor']
LIVE = [dict(box=[970, 394, 90, 90], tier=2, keyword='Charge'), dict(box=[1115, 394, 90, 90], tier=2, keyword='Burn'),
        dict(box=[1260, 394, 90, 90], tier=1, keyword='Tremor'), dict(box=[1405, 394, 90, 90], tier=1, keyword='Charge')]


def cell(i, tier, keyword):
    return dict(box=[970 + 145 * i, 394, 90, 90], tier=tier, keyword=keyword)


def reading(grid, ring=0, forecast=None):
    return dict(keyword_needed=False, available=None, forecast=forecast, grid=grid, ring=ring, wish_empty=True,
                centre=[510, 477, 80, 80], fuse=[1164, 857, 82, 40], close=[674, 855, 132, 42])


def test_the_plan_only_upgrades_with_other_keywords():
    assert fusion_grid.plan(LIVE, TEAM) is None
    spares = [cell(0, 2, 'Bleed'), cell(1, 2, 'Sinking'), cell(2, 2, 'Poise'), cell(3, 1, 'Rupture'), cell(4, 3, 'none')]
    made = fusion_grid.plan(spares, TEAM)
    assert made['result_tier'] == 3 and sorted(c['keyword'] for c in made['cells']) == ['Bleed', 'Poise', 'Sinking']
    assert fusion_grid.plan([cell(0, 3, 'Bleed'), cell(1, 3, 'Sinking'), cell(2, 2, 'Poise')], TEAM)['result_tier'] == 4
    assert fusion_grid.plan([cell(0, 1, 'Bleed'), cell(1, 1, 'Sinking'), cell(2, 1, 'Poise')], TEAM) is None
    assert fusion_grid.plan([cell(0, 2, None), cell(1, 2, 'Sinking'), cell(2, 2, 'Poise')], TEAM) is None


def test_nothing_to_fuse_leaves_through_close():
    memory = dict(keyword_fusion=True, team_keywords=TEAM)
    answer = next_input('FUSION', reading(LIVE), memory, ['BURN'])
    assert answer['reason'] == 'no_gifts_of_other_keywords_make_an_upgrade' and memory['done']


def test_gifts_are_loaded_one_tap_at_a_time_then_fuse_on_a_90_percent_forecast():
    grid = [cell(0, 2, 'Bleed'), cell(1, 2, 'Sinking'), cell(2, 2, 'Poise'), cell(3, 2, 'Charge')]
    memory = dict(keyword_fusion=True, team_keywords=TEAM)
    taps = []
    for ring in range(3):
        answer = next_input('FUSION', reading(grid, ring=ring), memory, ['BURN'])
        assert answer['reason'] == 'loading_a_gift_of_another_keyword_into_the_fusion'
        taps.append(answer['keyword'])
        grid = [c for c in grid if c['keyword'] != answer['keyword']]
    assert sorted(taps) == ['Bleed', 'Poise', 'Sinking']
    low = next_input('FUSION', reading(grid, ring=3, forecast=60.0), dict(memory), ['BURN'])
    assert low['reason'] == 'the_keyword_forecast_did_not_read_90_percent_or_more'
    fuse = next_input('FUSION', reading(grid, ring=3, forecast=90.0), memory, ['BURN'])
    assert fuse['reason'] == 'the_keyword_fusion_is_loaded_and_its_forecast_reads_90_percent_or_more' and memory['armed']
    confirm = next_input('FUSION_CONFIRM', dict(confirm=[1100, 800, 100, 40], cancel=[700, 800, 100, 40]), memory, ['BURN'])
    assert confirm['reason'] == 'confirming_the_keyword_fusion_whose_forecast_read_90_percent_or_more' and memory['done']


def test_a_tap_that_does_not_load_stops_trying():
    grid = [cell(0, 2, 'Bleed'), cell(1, 2, 'Sinking'), cell(2, 2, 'Poise')]
    memory = dict(keyword_fusion=True, team_keywords=TEAM)
    answers = [next_input('FUSION', reading(grid, ring=0), memory, ['BURN'])['reason'] for _ in range(7)]
    assert answers[-1] == 'a_gift_tapped_for_the_keyword_fusion_did_not_load'


def test_the_tan_damage_badge_is_spare_only_without_damage_keywords():
    cells = [cell(0, 2, 'Damage'), cell(1, 2, 'Bleed'), cell(2, 2, 'Sinking')]
    assert fusion_grid.plan(cells, TEAM)['result_tier'] == 3
    assert fusion_grid.plan(cells, TEAM + ['Slash']) is None
