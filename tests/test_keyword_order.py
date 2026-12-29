"""The team's keyword priority text (keyword_order.py)."""
from types import SimpleNamespace

import pytest

from maalimbus.gifts import keyword_order


@pytest.mark.parametrize('text', ['烧伤 充能 震颤', '烧充震', 'Burn > Charge > Tremor', 'burn,charge，震颤', '烧伤、充、Tremor'])
def test_every_way_of_writing_it_reads_the_same(text):
    assert keyword_order.parse(text) == ('Burn', 'Charge', 'Tremor')


def test_empty_keeps_the_listed_order_and_bad_text_is_named():
    assert keyword_order.parse('') == ()
    assert keyword_order.ordered(['Charge', 'Burn']) == ('Burn', 'Charge')
    with pytest.raises(ValueError, match='not a keyword'):
        keyword_order.parse('烧伤 火焰')
    with pytest.raises(ValueError, match='twice'):
        keyword_order.parse('烧 烧伤')


def test_a_written_keyword_that_was_not_ticked_is_left_out():
    # Live 2026-12-11: team 2 ticked 充 and 震 and still had 烧充震 written below.
    assert keyword_order.ordered(['Tremor', 'Charge'], '烧充震') == ('Charge', 'Tremor')
    assert keyword_order.ordered(['Tremor'], '充能') == ('Tremor',)


def test_priority_prefers_the_saved_order():
    assert keyword_order.priority(SimpleNamespace(keyword_order=('Burn', 'Charge'))) == ('Burn', 'Charge')
    old = SimpleNamespace(keyword_order=(), formation_keywords=frozenset({'Tremor', 'Charge'}))
    assert keyword_order.priority(old) == ('Charge', 'Tremor')
