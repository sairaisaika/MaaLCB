"""Theme pack choice by the team's keywords and the game's own difficulty flags.

Until 2026-11-29 every pack scored a neutral 10 and the leftmost card won (live
pi-20261129-035351: all seven choices `neutral_default`). These are that run's real
offers, scored for team 2 written as 烧充震 (Burn > Charge > Tremor).
"""
from pathlib import Path
from types import SimpleNamespace

from maalimbus.mirror import pack_strategy
from maalimbus.mirror.theme_vision import PackCandidate, recommend_pack

ROOT = Path(__file__).resolve().parents[1]
FACTS = pack_strategy.load(ROOT / 'assets/resource/base')
TEAM = SimpleNamespace(pack_weights=(), keyword_order=('Burn', 'Charge', 'Tremor'))


def best(names, team=TEAM, **kw):
    cards = [PackCandidate(name, (100 + 300 * i, 280, 255, 495)) for i, name in enumerate(names)]
    return recommend_pack(cards, team, FACTS, **kw)[0]['name']


def test_the_leftmost_card_no_longer_wins_by_default():
    assert best(['Tearful Things', 'Abnormal Seismi Zone', 'Murder on the WARP Express']) == 'Murder on the WARP Express'
    assert best(['The Wedge in the Wake of Dawnbreak', 'Nocturnal Sweeping', 'Tangling Lust',
                 'The Heartbreaking']) != 'The Wedge in the Wake of Dawnbreak'


def test_railway_and_difficult_packs_cost_points():
    points, parts = pack_strategy.score('Line 4 Section#3', TEAM, FACTS)
    assert parts['difficult'] < 0 and parts['railway'] < 0
    assert best(['Line 4 Section#3', 'The Dusk of Amber']) == 'The Dusk of Amber'


def test_a_pack_of_the_first_keyword_beats_one_of_the_third():
    burn_first = SimpleNamespace(pack_weights=(), keyword_order=('Charge', 'Tremor'))
    tremor_first = SimpleNamespace(pack_weights=(), keyword_order=('Tremor', 'Charge'))
    charge, tremor = 'Thunder and Lightning', 'Abnormal Seismi Zone'
    assert best([tremor, charge], burn_first) == charge
    assert best([charge, tremor], tremor_first) == tremor


def test_the_cards_lv_bonus_earns_points_and_player_weights_still_rule():
    plain = pack_strategy.score('Lake World', TEAM, FACTS)[0]
    assert abs(pack_strategy.score('Lake World', TEAM, FACTS, level=3)[0] - (plain + 3 * pack_strategy.PER_LEVEL)) < 1e-6
    named = SimpleNamespace(pack_weights=(('Lake World', 0),), keyword_order=('Burn',))
    assert best(['Lake World', 'The Forgotten'], named) == 'The Forgotten'


def test_without_facts_the_old_behaviour_stays():
    cards = [PackCandidate('A', (400, 0, 10, 10)), PackCandidate('B', (100, 0, 10, 10))]
    chosen, ranking = recommend_pack(cards, SimpleNamespace(pack_weights=(), keyword_order=()))
    assert chosen['name'] == 'B' and {r['reason'] for r in ranking} == {'neutral_default'}


def test_unrecorded_packs_count_only_with_interstellar_travel_and_three_times():
    """Interstellar Travel: an unrecorded pack raises every identity by 3 levels, up to 9."""
    assert pack_strategy.unrecorded_bonus([1, 5], 0) == 0
    assert pack_strategy.unrecorded_bonus([3], 0) == pack_strategy.UNRECORDED_BONUS
    assert pack_strategy.unrecorded_bonus([3], 3) == 0
    cards = [PackCandidate('Lake World', (100, 280, 255, 495)),
             PackCandidate('The Forgotten', (400, 280, 255, 495), new=True)]
    assert recommend_pack(cards, TEAM, FACTS)[0]['name'] == 'Lake World'          # NEW is skipped
    chosen, ranking = recommend_pack(cards, TEAM, FACTS, unrecorded_bonus=30)
    assert chosen['name'] == 'The Forgotten' and chosen['new'] and chosen['components']['unrecorded'] == 30


def test_the_theme_record_counts_unrecorded_packs(tmp_path):
    from maalimbus.mirror.theme_transaction import ThemeTransaction
    tx = ThemeTransaction(tmp_path / 'theme.json')
    tx.intent('run', 1, 'The Forgotten', 'f1', unrecorded=True)
    assert tx.unrecorded_taken('run') == 0           # not proven on the map yet
    tx.data['selected'].append(dict(tx.data['pending'], map_proof='m1')); tx.data['pending'] = None
    assert tx.unrecorded_taken('run') == 1 and tx.unrecorded_taken('other') == 0


def test_a_printed_lv_bonus_is_read_off_the_card_it_sits_on():
    from maalimbus.mirror.pack_levels import assign
    from maalimbus.screen.vision import Text
    cards = [PackCandidate('Lake World', (674, 283, 255, 495)), PackCandidate('The Outcast', (1306, 284, 255, 495), new=True)]
    levels = assign(cards, [Text('+3', (1520, 750, 30, 26), .9), Text('LV', (1000, 300, 20, 20), .9)])
    assert levels == {'The Outcast': 3}
    chosen, _ = recommend_pack(cards, TEAM, FACTS, levels=levels)
    assert chosen['name'] == 'The Outcast' and chosen['components']['identity_levels'] == 3 * pack_strategy.PER_LEVEL
