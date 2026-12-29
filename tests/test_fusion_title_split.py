"""The fusion panel is still the fusion panel when its title is read in two words.

Words and boxes from live pi-20261203-211049 frames 0339 and 0341 (no images).
"""
from maalimbus.gifts.fusion_vision import page
from maalimbus.screen.vision import Text

SIZE = (1920, 1080)
COMMON = [('Wishmaking', (464, 740, 150, 32)), ('X Close', (672, 853, 132, 46)), ('Recipes', (962, 228, 84, 22)),
          ('Fuse', (1162, 857, 86, 42)), ('Fusion Guide', (1372, 230, 136, 22)), ('E.G.O GIFT', (1492, 621, 136, 42))]


def texts(rows):
    return [Text(text, box, .99) for text, box in rows]


def test_the_whole_title_and_the_split_title_are_both_the_fusion_panel():
    assert page(texts(COMMON + [('Fuse E.G.O Gift', (784, 131, 352, 53))]), SIZE) == 'FUSION'
    assert page(texts(COMMON + [('Fuse', (784, 133, 134, 49)), ('E.G.O Gift', (894, 133, 242, 47))]), SIZE) == 'FUSION'


def test_two_words_that_are_not_one_title_line_do_not_make_the_page():
    # The words in the wrong order, or on different rows, or far apart.
    assert page(texts(COMMON + [('E.G.O Gift', (784, 133, 242, 47)), ('Fuse', (1040, 133, 90, 49))]), SIZE) is None
    assert page(texts(COMMON + [('Fuse', (784, 110, 134, 40)), ('E.G.O Gift', (894, 170, 242, 40))]), SIZE) is None
    assert page(texts(COMMON + [('Fuse', (740, 133, 60, 49)), ('E.G.O Gift', (1000, 133, 180, 47))]), SIZE) is None
    assert page(texts(COMMON), SIZE) is None
