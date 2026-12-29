"""Two misreads of live pi-20261129-214443 (2026-11-29, team 2, floor 4 shop).

* The plain Refresh printed a cost of 0 (frame-0649). The two crops of the cost
  repair read nothing and "0" (.95), and the repair also refused 0 itself, so the cost
  was never read: on a 2,727-coin visit the shop never refreshed and the carry cap
  spent 700 coins on four gifts of other keywords.
* On the fusion panel (frame-0677) a tier II gift read as III: one tan pixel of its
  art beside the bars counted as a third bar.

The OCR answers below are the ones the native reader gave on that frame offline.
"""
from types import SimpleNamespace

import numpy as np

from maalimbus.gifts import fusion_grid
from maalimbus.shop import shop_native
from maalimbus.screen.vision import Text


def native_from(answers):
    """A stand-in for run_recognition_direct: (text, score) rows per ROI."""
    def run(kind, param, image):
        rows = [SimpleNamespace(text=text, score=score) for text, score in answers.get(tuple(param.roi), [])]
        strong = [r for r in rows if r.score >= param.threshold]
        return SimpleNamespace(hit=bool(strong), filtered_results=strong, all_results=rows)
    return run


IMAGE = np.zeros((1080, 1920, 3), np.uint8)
LABEL = [Text('Refresh', (1478, 168, 86, 28), .9999), Text('1', (1472, 218, 46, 34), .45)]
FREE = {(1489, 214, 39, 46): [('0', .673)], (1494, 215, 32, 42): [('0', .952)],
        (1498, 214, 26, 44): [('0', .852)], (1499, 219, 22, 34): [('0', .766)]}


def cost_of(records):
    return [t for t in records if t.text.isdigit() and 1480 <= t.box[0] <= 1530 and t.score >= .9]


def test_a_free_refresh_is_read_as_zero():
    records, proof = shop_native.repair_refresh_cost(native_from(FREE), IMAGE, LABEL)
    costs = cost_of(records)
    assert [t.text for t in costs] == ['0'] and costs[0].score >= .9
    assert any(p['purpose'] == 'shop_refresh_cost_free' for p in proof)


def test_a_wide_crop_reading_ten_is_not_free():
    answers = {**FREE, (1489, 214, 39, 46): [("10", .8)]}
    records, _ = shop_native.repair_refresh_cost(native_from(answers), IMAGE, LABEL)
    assert cost_of(records) == []


def test_one_tight_crop_reading_ninety_is_not_free():
    answers = {**FREE, (1498, 214, 26, 44): [("90", .83)]}
    records, _ = shop_native.repair_refresh_cost(native_from(answers), IMAGE, LABEL)
    assert cost_of(records) == []


def test_two_agreeing_crops_still_read_a_priced_refresh():
    answers = {(1489, 214, 39, 46): [('30', .95)], (1494, 215, 32, 42): [('30', .93)]}
    records, _ = shop_native.repair_refresh_cost(native_from(answers), IMAGE, LABEL)
    assert [t.text for t in cost_of(records)] == ['30']


def bars(count, speck=False):
    image = np.zeros((1080, 1920, 3), np.uint8)
    x, y = 1595, 577
    left, top = x - 52, y - 58
    for i in range(count):
        image[top + 6:top + 33, left + 2 + 9 * i:left + 8 + 9 * i] = (0, 200, 255)   # yellow bars (BGR)
    if speck:
        image[top + 20, left + 25] = (60, 200, 230)                                   # one tan pixel of art
    return fusion_grid.tier_of(image, x, y, (1920, 1080))


def test_a_speck_of_art_beside_the_bars_is_not_a_bar():
    assert bars(2) == 2
    assert bars(2, speck=True) == 2
    assert bars(3) == 3 and bars(1, speck=True) == 1
