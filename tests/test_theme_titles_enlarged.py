"""Pack titles and LV badges the full-frame read misses are read again, enlarged.

Live ``pi-20261129-214443`` floor 4 (``frame-0208``, 2026-11-29): four cards, two
named. "Miracle in District 20 BokGak" was not read at all and "Mountain of Corpses,
Sea of Blood" came back in pieces, so neither was offered; the first prints a Burn
icon and LV +3, and team 2 (烧充震) took Treadwheel Sloth instead. The rows below are
retyped from that frame and from an offline enlarged read of it
(``theme_vision.read_titles``, ``pack_levels.read``); the frame itself is local
evidence.
"""
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from maalimbus.mirror import pack_levels, pack_strategy
from maalimbus.mirror.theme_vision import ThemeCatalog, _distinct, _named_cards, recommend_pack
from maalimbus.screen.vision import Text

ROOT = Path(__file__).resolve().parents[1]
CARDS = [(368, 276, 255, 495), (674, 283, 255, 495), (990, 284, 255, 495), (1306, 284, 255, 495)]
IMAGE = np.zeros((1080, 1920, 3), np.uint8)
TEAM = SimpleNamespace(pack_weights=(), keyword_order=('Burn', 'Charge', 'Tremor'))


def catalog():
    data = json.loads((ROOT / 'assets/resource/base/theme-catalog.json').read_text(encoding='utf-8'))
    cat = ThemeCatalog.__new__(ThemeCatalog)
    cat.root = ROOT / 'assets/resource/base'
    cat.names = tuple(entry['name'] for entry in data['names'])
    cat.aliases = dict(data.get('aliases') or {})
    cat._merge_near_duplicates()
    cat.glyphs = {}
    return cat


def texts(rows):
    return [Text(text, tuple(box), score) for text, box, score in rows]


FULL_FRAME = texts([
    ('eeee', (490, 649, 84, 20), .55), ('Mountain of', (686, 661, 132, 25), .999),
    ('Sea', (738, 688, 40, 16), .995), ('Df', (774, 686, 30, 18), .658),
    ('Blooc', (802, 682, 62, 26), .872), ('Cori', (822, 669, 42, 13), .875),
    ('Treadwheel Sloth', (998, 671, 236, 27), 1.0), ('Slicers & Dicers', (1312, 669, 240, 33), 1.0)])
# The enlarged slices overlap by half: a title is whole in one slice and cut in another.
ENLARGED = texts([
    ('Niracle in District 20', (370, 663, 231, 22), .947), ('InDistrict', (407, 626, 107, 20), .99),
    ('BokGak', (444, 684, 83, 22), 1.0), ('Mount', (684, 663, 75, 23), .998), ('Se', (731, 683, 28, 26), .974),
    ('Mountain of Corpses', (685, 661, 225, 25), .999), ('Sea of Blood', (732, 682, 138, 25), 1.0),
    ('ain of Corpses', (760, 661, 151, 26), .999), ('a of Blood', (760, 683, 111, 25), 1.0),
    ('Treadwheel Sloth', (998, 668, 233, 31), 1.0), ('Treadwheel Sloth', (998, 668, 236, 31), 1.0),
    ('Slicers &', (1313, 669, 154, 30), .999), ('Slicers & Dicers', (1311, 668, 240, 33), .999)])
BADGE = texts([('+3', (574, 749, 33, 27), .999)])


def named(records):
    return [card for card in _named_cards(IMAGE, records, catalog(), CARDS)]


def test_the_full_frame_read_alone_names_two_of_four():
    assert [c.name for c in named(FULL_FRAME)] == [None, None, 'Treadwheel Sloth', 'Slicers & Dicers']


def test_the_enlarged_read_names_every_card_once():
    cards = named(FULL_FRAME + ENLARGED)
    assert [c.name for c in cards][1:] == ['Mountain of Corpses, Sea of Blood', 'Treadwheel Sloth', 'Slicers & Dicers']
    assert cards[0].name is not None and 'Miracle in District 20' in cards[0].name


def test_a_cut_piece_or_a_second_reading_of_one_place_is_dropped():
    kept = [t.text for t in _distinct(ENLARGED + FULL_FRAME)]
    assert kept.count('Treadwheel Sloth') == 1
    for piece in ('Mount', 'Se', 'ain of Corpses', 'a of Blood', 'Slicers &', 'Mountain of', 'Sea', 'Blooc', 'Cori'):
        assert piece not in kept


def test_the_lv_three_burn_pack_now_wins_for_burn_first():
    records = FULL_FRAME + ENLARGED + BADGE
    cards = named(records)
    levels = pack_levels.assign(cards, records)
    assert levels == {cards[0].name: 3}
    chosen, ranking = recommend_pack(cards, TEAM, pack_strategy.load(ROOT / 'assets/resource/base'), levels=levels)
    assert chosen['name'] == cards[0].name
    assert chosen['components']['identity_levels'] == 3 * pack_strategy.PER_LEVEL
    assert len(ranking) == 4


def test_the_badge_is_read_on_a_yellow_plate():
    image = np.zeros((40, 60, 3), np.uint8)
    image[10:30, 10:20] = (0, 210, 240)      # the badge's yellow "+3" (BGR)
    image[10:30, 30:40] = (200, 180, 160)    # the pale figure icon beside it
    plate = pack_levels.yellow_plate(image)
    assert (plate[15, 15] == 0).all() and (plate[15, 35] == 255).all() and (plate[0, 0] == 255).all()
