"""The starting gift comes from the first keyword's tray when the plan names none.

Live pi-20261129-225552 (2026-11-30, team 2 written as 烧充震): the new run opened the
Burn column, whose tray showed three Burn gifts, and stopped with
configured_initial_gift_not_offered because the gift plan lists no Burn gift. The
player's rule: take as many as the counter allows from the priority keyword. The rows
are that frame's (frame-0546) tray titles as the reader printed them.
"""
from pathlib import Path
from types import SimpleNamespace

from maalimbus.gifts import gift_facts, initial_gifts
from maalimbus.gifts.keyword_order import priority

ROOT = Path(__file__).resolve().parents[1]
FACTS = gift_facts.load(ROOT / 'assets/resource/base')
BOX = (0, 0, 10, 10)
TRAY = [(BOX, "Hellterfly' 's Dream"), (BOX, 'Fiery Down'), (BOX, 'Pain of Stifled Rage')]


def test_rows_of_the_first_keyword_are_taken_top_first():
    assert initial_gifts.keyword_row(TRAY, (), 'burn+charge+tremor', FACTS) == "Hellterfly' 's Dream"
    assert initial_gifts.keyword_row(TRAY, {"Hellterfly' 's Dream"}, 'burn+charge+tremor', FACTS) == 'Fiery Down'
    assert initial_gifts.keyword_row(TRAY, {t for _, t in TRAY}, 'burn+charge+tremor', FACTS) is None


def test_a_tray_of_another_keyword_or_an_unread_row_is_left():
    assert initial_gifts.keyword_row(TRAY, (), 'sinking', FACTS) is None
    assert initial_gifts.keyword_row([None, (BOX, 'Not A Gift At All')], (), 'burn', FACTS) is None


def test_a_later_keyword_is_used_only_after_the_first():
    mixed = [(BOX, 'Employee Card'), (BOX, 'Fiery Down')]
    assert FACTS.of('Employee Card')['keyword'] == 'Charge'
    assert initial_gifts.keyword_row(mixed, (), 'burn+charge', FACTS) == 'Fiery Down'
    assert initial_gifts.keyword_row(mixed, {'Fiery Down'}, 'burn+charge', FACTS) == 'Employee Card'


def test_the_keyword_follows_the_players_order_not_the_alphabet():
    team = SimpleNamespace(keyword_order=('Tremor', 'Burn'), formation_keywords=('Burn', 'Tremor'), keywords=())
    assert priority(team) == ('Tremor', 'Burn')
