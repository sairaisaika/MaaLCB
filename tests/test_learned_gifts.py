"""An unrecognised gift is learned after three reads, two alike (player, 2026-12-10)."""
from pathlib import Path

from maalimbus.gifts import learned_gifts
from maalimbus.gifts.gift_facts import GiftFacts
from maalimbus.mirror.whole_source import whole_file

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
    source = whole_file(ROOT / 'src/maalimbus/mirror/runner.py')
    assert 'self._learn_unknown_offers(shop,catalog,gift_facts,directory,state)' in source
    assert "self.note('unknown_gift_learned'" in source


def test_a_skill_service_is_never_learned():
    # Live pi-20261210-101921 frame-0085: "Replace Ryðshü's Skill" was learned as a gift.
    memory = {}
    for text in ("Replace Gregor's Skill", "Replace Ryðshü's Skill", "Replace Ryðshü's Skill"):
        assert learned_gifts.observe(memory, 's1', dict(text=text, keyword=None, tier=None), False) is None
    assert learned_gifts.is_service("Replace Ryðshü's Skill") and not learned_gifts.is_service('Cinder Bloom')


def test_a_row_with_no_tier_read_is_not_learned_and_old_bad_rows_are_ignored(tmp_path):
    memory = {}
    for _ in range(3):
        result = learned_gifts.observe(memory, 's1', dict(text='Cinder Bloom', keyword='Burn', tier=None), False)
    assert result is None
    (tmp_path / learned_gifts.FILE).write_text(
        '{"version": 1, "gifts": [{"name": "Replace Ryðshü\'s Skill", "badge": null, "tier": null}]}',
        encoding='utf-8')
    assert learned_gifts.load(tmp_path) == []


def test_the_runner_note_does_not_pass_name_and_learning_cannot_end_a_run():
    import ast
    source = whole_file(ROOT / 'src/maalimbus/mirror/runner.py')
    calls = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == 'note']
    assert not [n.lineno for n in calls if any(k.arg == 'name' for k in n.keywords)]
    assert "self.note('unknown_gift_learning_skipped'" in source
