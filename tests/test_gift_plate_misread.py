"""A misread "Acquire E.G.O Gift" plate still marks its card.

Live pi-20261129-090027 frame-0687 (2026-11-29): a Hard boss page with four cards and
"Select 0/2". OCR read the third plate as "Acquire E.G.D GIf", so only three cards were
found, the middle card's trial band held two cards' rows, and the run stopped on
floor_gift_enemy_trial_not_unique. The rows below are retyped from that frame.
"""
from maalimbus.reward.reward_vision import PLATE, gift_cards
from maalimbus.screen.vision import Text

PLATES = [('Acquire E.G.O Gift', [380, 232, 152, 28]), ('Acqulre E.G.O Gift', [780, 232, 146, 28]),
          ('Acquire E.G.D GIf', [1174, 230, 142, 30]), ('Acquire E.G.O Gift', [1574, 232, 144, 28])]


def test_the_live_misreading_is_a_plate():
    for text in ('Acquire E.G.D GIf', 'Acquire E.G.0 Gift', 'AcquireE.G.O Gift', 'Acquire E.G.O. G1ft'):
        assert PLATE.match(text), text
    for text in ('Acquire', 'Refuse Gift', 'E.G.O Gift GET!'):
        assert not PLATE.match(text), text


def test_all_four_cards_are_found():
    records = [Text(text, tuple(box), .95) for text, box in PLATES]
    boxes = gift_cards(records, (1920, 1080))
    assert len(boxes) == 4 and [b[0] for b in boxes] == sorted(b[0] for b in boxes)
