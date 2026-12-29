"""A dim Select under the post-fight fade does not stop the run.

Live pi-20261210-090140 frame-0936 (2026-12-10, floor 5): the single free gift Burial
Curse right after a fight, the page still under the fade. OCR read the title, the
description and Refuse Gift but not the dim Select, and the run stopped with
single_free_gift_identity_or_controls_missing. The rows are retyped from that frame.
"""
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from maalimbus.gifts.floor_gifts import observe
from maalimbus.screen.vision import Text

ROOT = Path(__file__).resolve().parents[1]
SIZE = (1920, 1080)
SELECT_BOX = (1620, 851, 100, 36)
ROWS = [('[Effects apply only to #6', [800, 448, 300, 26]), ('Deployed Identity]', [846, 478, 160, 26]),
        ('When winning a Clash with a', [846, 535, 250, 26]), ('Blunt Skill, gain 1Haste next', [846, 563, 260, 26]),
        ('Burial Curse', [884, 270, 144, 30]), ('Acquire E.G.O Gift', [976, 228, 150, 28]),
        ('Refuse Gift', [1348, 851, 154, 34])]
CATALOG = SimpleNamespace(text_identity=lambda text: 'Burial Curse' if text == 'Burial Curse' else None,
                          entries={'Burial Curse': {'keywords': ['Blunt']}})


def records(rows):
    return [Text(text, tuple(box), .98) for text, box in rows]


def test_the_configured_select_stands_in_for_an_unread_dim_one():
    image = np.full((1080, 1920, 3), 12, np.uint8)
    offers, count = observe(records(ROWS), SIZE, CATALOG, image=image, select_box=SELECT_BOX)
    assert [o.title for o in offers] == ['Burial Curse'] and count == dict(chosen=0, required=1)


def test_without_refuse_or_with_a_box_outside_the_band_it_still_refuses():
    image = np.full((1080, 1920, 3), 12, np.uint8)
    with pytest.raises(ValueError, match='identity_or_controls_missing'):
        observe(records(ROWS[:-1]), SIZE, CATALOG, image=image, select_box=SELECT_BOX)
    with pytest.raises(ValueError, match='identity_or_controls_missing'):
        observe(records(ROWS), SIZE, CATALOG, image=image, select_box=(900, 500, 100, 36))


def test_the_runner_rereads_the_gift_page_before_refusing_it():
    source = (ROOT / 'src/maalimbus/mirror/runner.py').read_text(encoding='utf-8')
    assert "if str(error) in GIFT_PAGE_REREADABLE:" in source
    assert "'single_free_gift_identity_or_controls_missing'" in source
