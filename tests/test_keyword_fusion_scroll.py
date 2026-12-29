"""Keyword fusion on a list longer than its window: tap, put the description away, scroll.

A live probe of the Fuse panel (2026-11-30, floor 2 shop of pi-20261130-161929) showed
what the first version had assumed wrong:

* a tapped gift goes into the ring and stays in the list with an orange outline; a
  second tap takes it out again;
* its description box opens over the list and stays until the next touch; a touch on
  the panel title puts it away and does nothing else;
* a slow drag moves the list, whose rows keep a 138 px pitch at any height;
* an empty ring slot is black, a loaded one shows the gift in its hazard frame (the
  old reading called a dark gift on its slot empty);
* two gifts forecast the keyword at 60%, three at 90%.

Twice before (pi-20261129-214443, -225552) the visit found nothing to fuse because only
the cells in view were considered. The readings below are made up to those rules; the
images are drawn, not captured.
"""
import numpy as np

from maalimbus.gifts import fusion_grid
from maalimbus.gifts.fusion_vision import next_input
from maalimbus.mirror.whole_source import whole_file

TEAM = ['Burn', 'Charge', 'Tremor']
TITLE = [790, 138, 340, 48]
SCROLL = [[1265, 640, 80, 40], [1265, 433, 80, 40]]


def cell(col, row, tier, keyword, selected=False, top=394):
    return dict(box=[970 + 145 * col, top + 138 * row, 90, 90], tier=tier, keyword=keyword, selected=selected)


def loose(tier, keyword, selected=False):
    return dict(tier=tier, keyword=keyword, selected=selected, box=[0, 0, 1, 1])


def reading(grid, ring=0, forecast=None, tooltip=False):
    return dict(keyword_needed=False, available=None, forecast=forecast, grid=grid, ring=ring, wish_empty=True,
                tooltip=tooltip, title=TITLE, scroll=SCROLL,
                centre=[510, 477, 80, 80], fuse=[1164, 857, 82, 40], close=[674, 855, 132, 42])


def full_rows(first, second):
    return [cell(i, 0, *first[i]) for i in range(5)] + [cell(i, 1, *second[i]) for i in range(5)]


def step(grid, memory, **kw):
    return next_input('FUSION', reading(grid, **kw), memory, ['BURN'])


def test_the_description_is_put_away_before_anything_else():
    memory = dict(keyword_fusion=True, team_keywords=TEAM)
    grid = [cell(0, 0, 2, 'Bleed'), cell(1, 0, 2, 'Poise'), cell(2, 0, 2, 'Sinking')]
    first = step(grid, memory)
    assert first['reason'] == 'loading_a_gift_of_another_keyword_into_the_fusion'
    tip = step(grid, memory, ring=1, tooltip=True)
    assert tip['reason'] == 'the_gift_description_is_put_away_on_the_panel_title' and tip['target'] == TITLE


def test_a_loaded_gift_stays_in_the_list_and_is_not_tapped_again():
    memory = dict(keyword_fusion=True, team_keywords=TEAM)
    grid = [cell(0, 0, 2, 'Bleed'), cell(1, 0, 2, 'Poise'), cell(2, 0, 2, 'Sinking')]
    taps = []
    for ring in range(3):
        answer = step(grid, memory, ring=ring)
        taps.append(answer['target'])
        next(c for c in grid if c['box'] == answer['target'])['selected'] = True
    assert len({tuple(t) for t in taps}) == 3
    assert step(grid, memory, ring=3, forecast=60.0)['reason'] == 'the_keyword_forecast_did_not_read_90_percent_or_more'


def test_the_list_is_dragged_when_nothing_in_view_fits_and_the_fusion_finishes_below():
    memory = dict(keyword_fusion=True, team_keywords=TEAM)
    own = (2, 'Burn')
    top = full_rows([own, own, (2, 'Poise'), own, (2, 'Bleed')], [own] * 5)
    assert step(top, memory)['keyword'] in ('Poise', 'Bleed')
    top[2]['selected'] = True
    assert step(top, memory, ring=1)['keyword'] == 'Bleed'
    top[4]['selected'] = True
    drag = step(top, memory, ring=2)
    assert drag['action'] == 'swipe' and [drag['target'], drag['to']] == SCROLL
    below = [dict(c, box=[c['box'][0], c['box'][1] - 207, 90, 90]) for c in top[5:]] + [
        cell(0, 1, 1, 'Rupture', top=325), cell(1, 1, 2, 'Sinking', top=325)] + [
        cell(i, 1, 1, 'Burn', top=325) for i in (2, 3, 4)]
    last = step(below, memory, ring=2)
    assert last['keyword'] == 'Sinking'            # the tier I gift is never loaded
    below[6]['selected'] = True
    fuse = step(below, memory, ring=3, forecast=90.0)
    assert fuse['reason'] == 'the_keyword_fusion_is_loaded_and_its_forecast_reads_90_percent_or_more'


def test_a_drag_that_moved_nothing_or_a_short_list_ends_the_visit():
    own = (2, 'Burn')
    rows = full_rows([own] * 5, [own] * 5)
    memory = dict(keyword_fusion=True, team_keywords=TEAM)
    assert step(rows, memory)['action'] == 'swipe'
    assert step(rows, memory)['reason'] == 'no_gifts_of_other_keywords_make_an_upgrade' and memory['done']
    short = dict(keyword_fusion=True, team_keywords=TEAM)
    assert step(rows[:7], short)['reason'] == 'no_gifts_of_other_keywords_make_an_upgrade'


def test_only_gifts_that_can_still_make_a_higher_tier_are_loaded():
    cells = [loose(3, 'Bleed'), loose(2, 'Poise'), loose(2, 'Sinking')]
    # One tier III alone starts nothing: the tier II gifts are collected instead.
    assert fusion_grid.next_cell(cells, [], TEAM)['tier'] == 2
    assert fusion_grid.next_cell(cells, [2, 2], TEAM)['tier'] == 2
    pair = cells + [loose(3, 'Rupture')]
    assert fusion_grid.next_cell(pair, [], TEAM)['tier'] == 3
    assert fusion_grid.next_cell(pair, [3, 3], TEAM)['tier'] == 2      # the cheaper gift completes a IV
    assert fusion_grid.next_cell([loose(2, 'Poise')], [3, 2], TEAM) is None
    # After a tier II only tier II gifts go in (live floor 4 shop: a III was loaded after a II).
    assert fusion_grid.next_cell([loose(3, 'Sinking'), loose(2, 'Sinking')], [2], TEAM)['tier'] == 2
    assert fusion_grid.next_cell([loose(3, 'Sinking')], [2], TEAM) is None
    assert fusion_grid.next_cell([loose(2, 'Sinking'), loose(3, 'Bleed')], [3], TEAM)['tier'] == 3
    assert fusion_grid.next_cell([loose(2, 'Sinking')], [3], TEAM) is None
    assert fusion_grid.next_cell([loose(2, 'Sinking'), loose(3, 'Bleed')], [3, 3], TEAM)['tier'] == 2
    assert fusion_grid.next_cell([loose(1, 'Bleed')], [], TEAM) is None
    assert fusion_grid.next_cell([loose(2, 'Bleed', selected=True)], [], TEAM) is None
    assert fusion_grid.next_cell([loose(2, 'Charge'), loose(2, 'none'), loose(2, None)], [], TEAM) is None


def test_the_drag_reaches_the_plan_as_a_swipe_between_its_two_bound_boxes():
    from maalimbus.gifts.fusion_vision import bind
    from maalimbus.mirror.window import CLICK, SWIPE, plan_step
    drag = plan_step('FUSION', controls={'fusion.scroll_from': SCROLL[0], 'fusion.scroll_to': SCROLL[1]})
    assert drag['action'] == SWIPE and drag['target'] == SCROLL[0] and drag['to'] == [1305, 453]
    assert drag['duration_ms'] == 1500 and 'FUSION' in drag['expect']
    # One end alone is no drag: the row's own control answers, or the page is refused.
    click = plan_step('FUSION', controls={'fusion.scroll_from': SCROLL[0], 'fusion.next': [1, 2, 3, 4]})
    assert click['action'] == CLICK
    assert plan_step('FUSION_KEYWORD', controls={'fusion.scroll_from': SCROLL[0], 'fusion.scroll_to': SCROLL[1],
                                                 'fusion.next': [1, 2, 3, 4]})['action'] == CLICK
    assert bind('MAP', {}, None, {}) == (None, None)


YELLOW = (0, 200, 255)       # BGR
ORANGE = (20, 140, 255)


def draw(offset=0, selected=()):
    """A drawn list: 5 x 3 cells with one tier bar each, shifted up by `offset` pixels."""
    image = np.zeros((1080, 1920, 3), np.uint8)
    for r in range(3):
        for c, x in enumerate(fusion_grid.COLUMNS):
            y = 439 + 138 * r - offset
            image[y - 62:y - 54, x - 62:x + 62] = YELLOW          # hazard frame, top and bottom
            image[y + 54:y + 62, x - 62:x + 62] = YELLOW
            image[y - 50:y - 17, x - 46:x - 40] = YELLOW          # one tier bar
            if (r, c) in selected:
                for x0, x1, y0, y1 in ((x - 60, x - 50, y - 40, y + 40), (x + 50, x + 60, y - 40, y + 40),
                                       (x - 40, x + 40, y - 60, y - 50), (x - 40, x + 40, y + 50, y + 60)):
                    image[y0:y1, x0:x1] = ORANGE
    return image


def test_rows_are_found_wherever_the_list_was_scrolled_to():
    assert fusion_grid.row_centres(draw()) == [439, 577]            # the third row's badge is cut off
    assert fusion_grid.row_centres(draw(offset=49)) == [390, 528, 666]
    cells = fusion_grid.read(draw(offset=49, selected={(0, 3)}))
    assert len(cells) == 15 and [c['selected'] for c in cells].count(True) == 1 and cells[3]['selected']
    assert cells[3]['box'][1] == 390 - 45


def test_a_dark_gift_in_the_ring_counts_as_loaded():
    image = np.zeros((1080, 1920, 3), np.uint8)
    assert fusion_grid.ring_loaded(image) == 0
    x, y = fusion_grid.RING[2]
    image[y - 58:y - 50, x - 58:x + 58] = YELLOW
    image[y + 50:y + 58, x - 58:x + 58] = YELLOW
    image[y - 30:y + 30, x - 30:x + 30] = (30, 30, 30)              # a dark gift (Stone Tomb read as empty)
    assert fusion_grid.ring_loaded(image) == 1


def test_the_description_header_is_known_with_a_zero_for_its_o():
    import re
    from maalimbus.gifts.fusion_vision import TOOLTIP
    for printed in ('E.G.O GIFT', 'E.G.0 GIFT', 'E.G.OGIFT', 'EGO GIFT'):
        assert re.match(TOOLTIP, printed, re.I), printed
    assert not re.match(TOOLTIP, 'E.G.O Gifts Owned', re.I)


def test_a_listed_recipe_is_fused_on_its_outline_and_filled_ring_without_a_percentage():
    # Live pi-20261130-173854 frame-1026/1027 (floor 5): a tier IV recipe under "Fusion
    # Available". One tap loaded it: two materials in the ring, the entry outlined, and
    # the forecast read "IV Guaranteed" with a dash, no "100%". The old rule waited for
    # the percentage, tapped again (which unloaded it) and gave up.
    listed = dict(reading([]), available=[972, 395, 90, 90])
    memory = dict(keyword_fusion=True, team_keywords=TEAM)
    tap = next_input('FUSION', dict(listed, entry_selected=False), memory, ['BURN'])
    assert tap['reason'] == 'loading_the_recipe_the_game_lists_as_available'
    fuse = next_input('FUSION', dict(listed, entry_selected=True, ring=2), memory, ['BURN'])
    assert fuse['reason'] == 'the_listed_recipe_is_outlined_and_its_materials_are_in_the_ring'
    assert fuse['target'] == listed['fuse'] and memory['armed']
    confirm = next_input('FUSION_CONFIRM', dict(confirm=[1100, 800, 100, 40], cancel=[700, 800, 100, 40]), memory, ['BURN'])
    assert confirm['reason'] == 'confirming_the_recipe_fusion_whose_forecast_read_100_percent'
    # An outline alone, or a filled ring alone, is not a loaded recipe.
    for partial in (dict(entry_selected=True, ring=1), dict(entry_selected=False, ring=2)):
        again = next_input('FUSION', dict(listed, **partial), dict(keyword_fusion=True, team_keywords=TEAM), ['BURN'])
        assert again['reason'] == 'loading_the_recipe_the_game_lists_as_available'
    # A ticked Wishmaking box still stops it.
    wish = next_input('FUSION', dict(listed, entry_selected=True, ring=2, wish_empty=False),
                      dict(keyword_fusion=True, team_keywords=TEAM), ['BURN'])
    assert wish['reason'] == 'wishmaking_box_not_seen_empty_so_fuse_is_not_pressed'


def glyph(widths, gap=3):
    """A drawn tier numeral: yellow runs of these widths at a cell's top-left."""
    image = np.zeros((1080, 1920, 3), np.uint8)
    x, y = fusion_grid.COLUMNS[0], fusion_grid.ROWS[0]
    left = x - 51
    for width in widths:
        image[y - 50:y - 27, left:left + width] = YELLOW
        left += width + gap
    return fusion_grid.tier_of(image, x, y, (1920, 1080))


def test_tier_iv_is_a_bar_and_a_wide_v_and_is_never_fodder():
    # Live pi-20261210-061439 frame-1528: the V of IV is ~15 px wide and counted as a
    # second bar, so a tier IV was loaded into a keyword fusion as a tier II.
    assert [glyph([6]), glyph([6, 6]), glyph([6, 6, 6]), glyph([6, 15])] == [1, 2, 3, 4]
    assert glyph([15]) is None and glyph([15, 6]) is None
    cells = [loose(4, 'Damage'), loose(4, 'Sinking'), loose(4, 'Bleed')]
    assert fusion_grid.next_cell(cells, [], TEAM) is None


def test_all_five_ring_slots_are_counted():
    # The game fills lower right, upper right, top, upper left, lower left. Counting
    # three slots missed the second and the fourth gift, and five were loaded.
    image = np.zeros((1080, 1920, 3), np.uint8)
    assert len(fusion_grid.RING) == 5
    for loaded, (x, y) in enumerate((fusion_grid.RING[i] for i in (4, 2, 0, 1, 3)), start=1):
        image[y - 58:y - 50, x - 58:x + 58] = YELLOW
        image[y + 50:y + 58, x - 58:x + 58] = YELLOW
        assert fusion_grid.ring_loaded(image) == loaded


def test_economic_gifts_fall_under_the_cut_line_on_the_final_floor():
    # Player, 2026-12-10: one score, one cut line. Economic gifts (no badge) weigh most
    # until the last floor, then drop under the line and are spent; an unsure badge
    # scores None and is never spent.
    from maalimbus.gifts import gift_score
    from pathlib import Path
    policy = gift_score.load(Path(__file__).resolve().parents[1] / 'assets/resource/base')
    cells = [loose(2, 'none'), loose(2, 'none'), loose(2, 'none'), loose(2, None)]
    assert fusion_grid.next_cell(cells, [], TEAM, policy=policy) is None
    assert fusion_grid.next_cell(cells, [], TEAM, final_floor=True, policy=policy)['keyword'] == 'none'
    assert len(fusion_grid.spare(cells, TEAM, final_floor=True, policy=policy)) == 3
    assert gift_score.of_cell(loose(3, 'Burn'), TEAM, policy=policy) > gift_score.of_cell(loose(2, 'Burn'), TEAM, policy=policy)
    assert not gift_score.is_fodder(loose(1, 'Burn'), TEAM, final_floor=True, policy=policy)
    assert gift_score.is_fodder(loose(3, 'Sinking'), TEAM, policy=policy)


def test_the_runner_passes_the_final_floor_to_the_fusion():
    from pathlib import Path
    source = whole_file(Path(__file__).resolve().parents[1] / 'src/maalimbus/mirror/runner.py')
    assert 'final_floor=self._final_floor_shop(state),' in source and 'score_policy=_gift_score_policy(),' in source
