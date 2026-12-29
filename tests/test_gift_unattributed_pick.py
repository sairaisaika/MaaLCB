"""A floor gift pick this run never made is cleared by pressing it again (2026-12-10).

Live pi-20261210-204830 21:42: a stray press selected the third of four cards, and the
next run met that page with "Select 1/2" and stopped on the unattributed pick.  The
picked card is named by its orange outline (both sides lit; a neighbour lights one).
"""
import numpy as np

from maalimbus.gifts import floor_gifts
from maalimbus.mirror import window
from maalimbus.gifts.floor_gift_transaction import UNATTRIBUTED_PICK


class _Offer:
    def __init__(self, title, x):
        self.title = title
        self.box = (x, 252, 240, 200)


OFFERS = [_Offer('a', 241), _Offer('b', 638), _Offer('c', 1032), _Offer('d', 1431)]
ORANGE = (0, 110, 255)  # BGR, hue ~13


def _page(picked=()):
    image = np.zeros((1080, 1920, 3), np.uint8)
    for offer in OFFERS:
        if offer.title in picked:
            centre = offer.box[0] + offer.box[2] // 2
            image[290:810, centre - 192:centre - 182] = ORANGE
            image[290:810, centre + 182:centre + 192] = ORANGE
    return image


def test_the_outline_names_the_picked_card():
    assert [o.title for o in floor_gifts.picked_by_outline(_page({'c'}), OFFERS)] == ['c']
    assert floor_gifts.picked_by_outline(_page(), OFFERS) == []
    assert [o.title for o in floor_gifts.picked_by_outline(_page({'a', 'd'}), OFFERS)] == ['a', 'd']


def test_a_half_lit_card_names_nothing():
    image = _page()
    centre = OFFERS[1].box[0] + OFFERS[1].box[2] // 2
    image[290:810, centre + 182:centre + 192] = ORANGE
    assert floor_gifts.picked_by_outline(image, OFFERS) is None


def test_only_the_four_card_round_is_read():
    assert floor_gifts.picked_by_outline(_page({'c'}), OFFERS[:3]) is None
    assert floor_gifts.picked_by_outline(None, OFFERS) is None


def test_the_planner_presses_the_unattributed_card_before_anything_else():
    plan = window.plan_step('GIFT_PICK', controls={}, gift={'chosen': 1, 'required': 2,
                                                            'clear': [1032, 252, 240, 200]})
    assert plan['reason'] == 'an_unattributed_gift_pick_is_pressed_again_to_clear_it'
    assert plan['target'] == [1032, 252, 240, 200]
    assert plan['expect'] == ['GIFT_PICK']


def test_the_stop_name_is_unchanged():
    assert UNATTRIBUTED_PICK == 'floor_gift_selected_without_scoped_evidence'
