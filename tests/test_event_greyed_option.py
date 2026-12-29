"""A greyed (already answered) event row is not pressed again.

Live pi-20261129-115300 (2026-11-29): the LCB Checkup boss's Hohenheim dialogue asks
several rounds and greys the rows already answered. The run pressed the greyed first row
every six seconds for over an hour; the event's own timer kept the frame changing, so no
repeat guard fired.
"""
import numpy as np

from maalimbus.mirror.event_vision import choose_live_option, option_greyed

OPTIONS = [([1096, 293, 584, 34], 'What if you do feel like what you did was'),
           ([1096, 534, 510, 33], "You're running away from something."),
           ([1096, 760, 560, 33], 'There is another side to that story')]


def picture(greyed_rows):
    image = np.zeros((1080, 1920, 3), np.uint8)
    for index, (box, _text) in enumerate(OPTIONS):
        x, y, w, h = box
        colour = (24, 24, 24) if index in greyed_rows else (17, 17, 40)   # grey, or dark red (BGR)
        image[y - 20:y + h + 20, 1040:1745] = colour
    return image


def test_a_greyed_row_is_skipped():
    image = picture({0})
    assert option_greyed(image, OPTIONS[0][0]) and not option_greyed(image, OPTIONS[1][0])
    assert choose_live_option(OPTIONS, 0, image, {}) == (1, 'the_preferred_row_is_greyed_out')


def test_without_a_picture_two_presses_move_on():
    presses = {}
    picks = [choose_live_option(OPTIONS, 0, None, presses)[0] for _ in range(5)]
    assert picks == [0, 0, 1, 1, 2]


def test_a_cut_off_live_card_below_greyed_rows_is_tapped():
    """pi-20261129-134121 frame-0060: both read cards greyed, the live one cut off below."""
    options = list(OPTIONS[:2])
    image = np.zeros((1080, 1920, 3), np.uint8)
    for box, _text in options:
        x, y, w, h = box
        image[y - 20:y + h + 20, 1040:1745] = (24, 24, 24)
    image[712:762, 1040:1745] = (17, 17, 60)          # the tinted top of the third card
    index, why = choose_live_option(options, 0, image, {})
    assert index == 2 and why == 'every_read_row_is_greyed_so_the_card_below_is_taken'
    assert 712 <= options[2][0][1] <= 762
