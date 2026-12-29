"""A long gift description is the gift's own text down to its last line.

Live pi-20261129-111303 frame-0446 (2026-11-29): the single free gift White Gossypium
prints eleven lines; its eighth, "x4)/2 Offense Level Down" (centre y .560), fell just
below the description block that ended at .56, and the page was refused as priced
(single_free_gift_trial_or_cost_present). The rows are retyped from that frame.
"""
from types import SimpleNamespace

from maalimbus.gifts.floor_gifts import single_free_page_is_priced
from maalimbus.screen.vision import Text

ROWS = [('White Gossypium', [850, 266, 214, 33]), ('Turn Start: If there are', [844, 450, 194, 26]),
        ('(8 + StaggerLV x 4)Bleed', [844, 536, 250, 25]), ('x4)/2 Offense Level Down', [840, 591, 254, 28]),
        ('enemies that do not recover', [840, 736, 254, 26]), ('Acquire E.G.O Gift', [976, 228, 150, 28]),
        ('Refuse Gift', [1348, 851, 154, 34]), ('Select', [1652, 847, 110, 42])]
CATALOG = SimpleNamespace(text_identity=lambda text: 'White Gossypium' if text == 'White Gossypium' else None)


def records(rows):
    return [Text(text, tuple(box), .98) for text, box in rows]


def test_the_live_page_is_a_free_gift():
    assert single_free_page_is_priced(records(ROWS), (1920, 1080), CATALOG) is False


def test_a_trial_with_a_number_or_trial_words_still_refuses():
    assert single_free_page_is_priced(records(ROWS + [('Offense Level +1', [900, 700, 200, 26])]), (1920, 1080), CATALOG)
    assert single_free_page_is_priced(records(ROWS + [('Mounting Trials', [900, 640, 140, 22])]), (1920, 1080), CATALOG)
    assert single_free_page_is_priced(records(ROWS), (1920, 1080), None)   # an unknown title keeps the old rule
