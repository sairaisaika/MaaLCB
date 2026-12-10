"""An unrecognised gift is learned after three reads, two alike (player, 2026-12-10)."""
from pathlib import Path

from maalimbus import learned_gifts
from maalimbus.gift_facts import GiftFacts

ROOT = Path(__file__).resolve().parents[1]


def feed(memory, *reads, identified=False):
    result = None
    for text in reads:
        result = learned_gifts.observe(memory, 's1', dict(text=text, keyword='Burn', tier=3), identified)
    return result


def test_three_failed_reads_with_two_alike_are_learned():
    memory = {}
    learned = feed(memory, 'Cinder Bloom', 'Cinder Blcom', 'Cinder Bloom')
    assert learned['name'] == 'Cinder Bloom' and learned['badge'] == 'Burn' and learned['tier'] == 3
    assert 's1' not in memory


def test_fewer_reads_or_no_two_alike_or_a_recognised_read_learn_nothing():
    memory = {}
    assert feed(memory, 'Cinder Bloom', 'Cinder Bloom') is None
    assert feed({}, 'Ash A', 'Ash B', 'Ash C') is None
    memory = {}
    feed(memory, 'Cinder Bloom', 'Cinder Bloom')
    assert feed(memory, 'Cinder Bloom', identified=True) is None and 's1' not in memory


def test_a_learned_gift_joins_its_system_and_is_sorted_by_tier(tmp_path):
    learned = dict(name='Cinder Bloom', badge='Burn', tier=3, reads=['Cinder Bloom'] * 3)
    assert learned_gifts.record(tmp_path, learned) and not learned_gifts.record(tmp_path, learned)
    facts = GiftFacts(ROOT / 'assets/resource/base')
    assert facts.of('Cinder Bloom') is None
    assert learned_gifts.add_to_facts(facts, learned_gifts.load(tmp_path)) == ['Cinder Bloom']
    assert facts.relation('Cinder Bloom', ['Burn']) == 'own'
    assert facts.worth('Cinder Bloom', ['Burn'])['value'] > facts.worth('Cinder Bloom', ['Sinking'])['value']
    assert 'Cinder Bloom' in facts.filed_under(['Burn'])


def test_the_tan_damage_badge_is_kept_out_of_keyword_buying():
    row = learned_gifts.fact_row(dict(name='X', badge='Damage', tier=2))
    assert row['keyword'] is None and row['restricted']


def test_the_shop_counts_unrecognised_offers():
    source = (ROOT / 'src/maalimbus/runner.py').read_text(encoding='utf-8')
    assert 'self._learn_unknown_offers(shop,catalog,gift_facts,directory,state)' in source
    assert "self.note('unknown_gift_learned'" in source
