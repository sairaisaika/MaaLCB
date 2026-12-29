"""With TURN unread, the dial the Win Rate caption places wins over a free gold ring.

Live pi-20261210-184035 frame-0523 (2026-12-10, seven sinners): no START word, TURN
unread, Win/Rate/Damage read. The free ring was the seventh sinner's portrait frame at
(1290,944), START was pressed there 212 times and the run stopped on
the_exempt_input_repeated_without_progress; the caption placed the dial at (1385,822).
"""
import json
from pathlib import Path

import numpy as np
import pytest

from maalimbus.battle import battle_vision as bv
from maalimbus.screen.vision import Text

ROOT = Path(__file__).resolve().parents[1]
SIZE = (1920, 1080)
# Retyped from that frame's OCR: no START, no TURN caption.
ROWS = [Text('5/25', (58, 33, 84, 38), .99),
        Text('MAX', (1638, 44, 54, 28), .99), Text('Win', (1490, 796, 40, 21), 1.0),
        Text('Rate', (1486, 815, 46, 22), 1.0), Text('Damage', (1474, 865, 72, 22), 1.0)]
PORTRAIT_RING = [1246, 909, 88, 71]
BESIDE_CAPTION = (1324, 745, 123, 155)


def test_the_caption_placed_dial_is_chosen_before_a_free_ring(monkeypatch):
    image = np.zeros((1080, 1920, 3), np.uint8)
    monkeypatch.setattr(bv, 'dial_control', lambda *a, **k: None)
    monkeypatch.setattr(bv, 'submit_dial', lambda image: PORTRAIT_RING)
    monkeypatch.setattr(bv, 'dial_beside_caption', lambda records, size, image: BESIDE_CAPTION)
    assert bv.battle_hud(ROWS, SIZE)['turn'] is None
    assert bv.start_button(ROWS, SIZE, image) == BESIDE_CAPTION


def test_without_readable_captions_the_free_ring_is_still_tried(monkeypatch):
    image = np.zeros((1080, 1920, 3), np.uint8)
    rows = [r for r in ROWS if r.text not in ('Win', 'Rate', 'Damage')] + [
        Text('Status', (10, 10, 10, 10), .99)]
    monkeypatch.setattr(bv, 'dial_control', lambda *a, **k: None)
    monkeypatch.setattr(bv, 'submit_dial', lambda image: PORTRAIT_RING)
    monkeypatch.setattr(bv, 'battle_hud', lambda records, size: dict(turn=None))
    assert bv.start_button(rows, SIZE, image) == PORTRAIT_RING


def test_the_live_frame_when_it_is_still_on_this_machine():
    path = ROOT / 'dist/MaaLimbus/evidence/runtime/pi-20261210-184035/frame-0523'
    if not path.with_suffix('.png').exists():
        pytest.skip('Actual local battle frame unavailable')
    import cv2
    record = json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
    rows = [Text(x['text'], tuple(x['box']), x['score']) for x in record['ocr']]
    box = bv.start_button(rows, record['size'], cv2.imread(str(path.with_suffix('.png'))))
    cx, cy = box[0] + box[2] / 2, box[1] + box[3] / 2
    assert 1340 <= cx <= 1430 and 780 <= cy <= 870


def test_an_enemy_counter_read_with_its_label_still_names_the_battle():
    """Live pi-20261210-194218 frame-0037: "REMY 9/25" as one token, TURN unread."""
    rows = [Text('REMY 9/25', (28, 31, 116, 44), .8), Text('MAX', (1634, 37, 66, 44), .99),
            Text('Win', (1492, 796, 38, 21), .99), Text('Rate', (1486, 813, 46, 26), .99),
            Text('Damage', (1472, 861, 74, 26), .99)]
    hud = bv.battle_hud(rows, SIZE)
    assert hud is not None and hud['turn'] is None
    assert bv.battle_hud([Text('REMY 9/25', (28, 31, 116, 44), .8)], SIZE) is None


def test_the_four_hud_controls_name_the_board_without_any_corner_caption():
    """Live pi-20261210-200329 frame-0293: MAX, Win, Rate, Damage; no TURN, no counter."""
    rows = [Text('MAX', (1634, 37, 62, 42), .99), Text('Win', (1662, 796, 38, 21), .99),
            Text('Rate', (1658, 815, 42, 22), .99), Text('Damage', (1642, 861, 76, 26), .99)]
    hud = bv.battle_hud(rows, SIZE)
    assert hud is not None and hud['turn'] is None and hud['wave'] is None
    assert bv.battle_hud(rows[:3], SIZE) is None
