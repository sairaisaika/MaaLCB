"""The small pictures the program cuts from the player's own game when it first meets them.

No game picture is used here. Every frame is drawn in the test: noise for the places
that are only copied, plain shapes for the places whose look is checked (a stroke in a
tick box, an arrow, letters of a caption's colour).
"""
import json
import struct

import cv2
import numpy as np
import pytest

from maalimbus.release import asset_fetch, local_assets, own_capture
from maalimbus.mirror.theme_vision import ThemeCatalog
from maalimbus.screen.vision import Text
from maalimbus.mirror.whole_source import whole_function

SIZE = (1920, 1080)
REWARD_PAGE = [('Exploration Reward', (800, 150, 320, 40)), ('Floor 5', (480, 620, 90, 28)),
               ('[HARD]', (480, 652, 90, 28)), ('4/4', (500, 690, 60, 40)), ('To Window', (880, 798, 150, 35)),
               ('Claim', (1220, 798, 100, 35)), ('Weekly', (450, 330, 100, 30)), ('Bonuses', (450, 370, 110, 30))]


def frame(seed=7):
    """A 1920x1080 frame of dim noise: every cut from it is unlike every other."""
    return np.random.default_rng(seed).integers(0, 90, (1080, 1920, 3), dtype=np.uint8)


def words(rows, score=.99):
    return [Text(text, box, score) for text, box in rows]


def saved(root, path):
    return cv2.imread(str(root / 'assets/resource/base' / path))


def piece(image, rect):
    x, y, w, h = rect
    return image[y:y + h, x:x + w]


def test_the_reward_cost_is_cut_at_the_place_its_digits_put_it(tmp_path):
    image = frame()
    one = words(REWARD_PAGE + [('-5', (1440, 800, 50, 40))])
    written = own_capture.offer(tmp_path / 'one', one, image)
    assert [row['path'] for row in written] == ['image/reward/module-currency.png', 'image/reward/deduction-sign.png']
    assert np.array_equal(saved(tmp_path / 'one', 'image/reward/module-currency.png'), piece(image, (1374, 790, 57, 55)))
    assert np.array_equal(saved(tmp_path / 'one', 'image/reward/deduction-sign.png'), piece(image, (1431, 807, 17, 26)))
    two = words(REWARD_PAGE + [('-18', (1432, 800, 60, 40))])
    written = own_capture.offer(tmp_path / 'two', two, image)
    assert [row['path'] for row in written] == ['image/reward/module-currency-two-digit.png',
                                                'image/reward/deduction-sign-two-digit.png']
    assert written[0]['rect'] == [1368, 790, 57, 55] and written[0]['page'] == 'reward dialog'


def test_nothing_is_cut_from_a_page_that_is_not_the_reward_dialog_or_has_no_single_cost(tmp_path):
    image = frame()
    # One of the dialog's own lines is missing: another page that happens to print "-5".
    assert own_capture.offer(tmp_path, words(REWARD_PAGE[:-1] + [('-5', (1440, 800, 50, 40))]), image) == []
    assert own_capture.offer(tmp_path, words(REWARD_PAGE), image) == []
    twice = words(REWARD_PAGE + [('-5', (1440, 800, 50, 40)), ('-6', (1440, 820, 50, 30))])
    assert own_capture.offer(tmp_path, twice, image) == []
    assert not (tmp_path / 'assets').exists()


def test_a_frame_of_another_size_is_left_alone(tmp_path):
    small = np.zeros((720, 1280, 3), np.uint8)
    assert own_capture.offer(tmp_path, words(REWARD_PAGE + [('-5', (1440, 800, 50, 40))]), small) == []
    assert own_capture.offer(tmp_path, [], None) == []


def test_a_picture_that_is_already_there_is_never_replaced(tmp_path):
    image = frame()
    mine = tmp_path / 'assets/resource/base/image/reward/module-currency.png'
    mine.parent.mkdir(parents=True)
    mine.write_bytes(b'the player cut this one by hand')
    written = own_capture.offer(tmp_path, words(REWARD_PAGE + [('-5', (1440, 800, 50, 40))]), image)
    assert [row['path'] for row in written] == ['image/reward/deduction-sign.png']
    assert mine.read_bytes() == b'the player cut this one by hand'
    # A second look at the same page has nothing left to do there.
    assert own_capture.offer(tmp_path, words(REWARD_PAGE + [('-5', (1440, 800, 50, 40))]), image) == []
    assert not list(tmp_path.rglob('*.part'))


def caption(image, slot, hue, saturation):
    """Letters of one colour in an event caption's place (OpenCV hue 0..179)."""
    x = int(round(own_capture.ODDS_X0 + own_capture.ODDS_STEP * slot))
    patch = np.zeros((35, 100, 3), np.uint8)
    patch[8:27, 10:90:4] = (hue, saturation, 230)
    patch[8:27, 11:91:4] = (hue, saturation, 230)
    image[own_capture.ODDS_Y:own_capture.ODDS_Y + 35, x:x + 100] = cv2.cvtColor(patch, cv2.COLOR_HSV2BGR)


def test_event_captions_are_named_by_their_colour_and_an_unknown_colour_is_not_saved(tmp_path):
    image = np.zeros((1080, 1920, 3), np.uint8)
    caption(image, 0, 22, 244)    # Very High
    caption(image, 1, 21, 156)    # High
    caption(image, 3, 16, 91)     # Normal
    caption(image, 5, 1, 242)     # Very Low
    caption(image, 6, 22, 244)    # a second Very High: the first one is kept
    caption(image, 8, 60, 200)    # a caption of a colour no tier has
    assert own_capture.offer(tmp_path / 'elsewhere', [], image, scene='MAP') == []
    written = own_capture.offer(tmp_path, [], image, scene='EVENT_CHECK')
    assert sorted(row['path'] for row in written) == ['image/event/odds_%s.png' % tier
                                                      for tier in ('high', 'normal', 'very_high', 'very_low')]
    high = [row for row in written if row['path'].endswith('very_high.png')][0]
    assert high['rect'] == [69, 897, 100, 35] and saved(tmp_path, high['path']).shape == (35, 100, 3)
    assert own_capture.odds_tier(piece(image, (int(round(69 + 103.6 * 8)), 897, 100, 35))) is None
    assert own_capture.odds_tier(np.zeros((35, 100, 3), np.uint8)) is None


THEME_PAGE = [('SELECT FLOOR 2 THEME PACK', (760, 160, 400, 40)), ('Refresh', (1560, 40, 120, 40)),
              ('Pack Search', (220, 40, 150, 40))]


def clip(image, index, seed=3):
    x, y, w, h = own_capture.THEME_CLIPS[index]
    # A smooth picture, as the game's clip is: it survives being stored at 1280 and scaled back.
    noise = np.random.default_rng(seed).integers(40, 255, (h, w, 3), dtype=np.uint8)
    image[y:y + h, x:x + w] = cv2.GaussianBlur(noise, (0, 0), 1.2)


def test_the_theme_clip_is_cut_only_when_the_cards_have_settled(tmp_path):
    sliding = np.zeros((1080, 1920, 3), np.uint8)
    clip(sliding, 0)
    assert own_capture.offer(tmp_path, words(THEME_PAGE), sliding) == []
    settled = np.zeros((1080, 1920, 3), np.uint8)
    for index in range(3):
        clip(settled, index)
    assert own_capture.offer(tmp_path, [], settled) == []          # not the theme page
    written = own_capture.offer(tmp_path, words(THEME_PAGE), settled)
    assert [row['path'] for row in written] == [own_capture.THEME_CLIP] and written[0]['rect'] == [475, 254, 23, 53]
    assert saved(tmp_path, own_capture.THEME_CLIP).shape == (35, 15, 3)


def tick(image, rect, colour=(235, 235, 235)):
    x, y, w, h = rect
    cv2.line(image, (x + 5, y + h // 2), (x + w // 2 - 2, y + h - 7), colour, 6)
    cv2.line(image, (x + w // 2 - 2, y + h - 7), (x + w - 5, y + 6), colour, 6)


def test_the_ticked_conversion_box_is_cut_on_the_grace_confirmation_and_an_empty_one_is_not(tmp_path):
    empty = np.full((1080, 1920, 3), 45, np.uint8)
    assert own_capture.ticked_box(empty) is None
    assert own_capture.offer(tmp_path, [], empty, scene='STAR_CONFIRM') == []
    ticked = empty.copy()
    tick(ticked, (1080, 520, 36, 40))
    assert own_capture.offer(tmp_path, [], ticked, scene='STAR_GRACES') == []
    written = own_capture.offer(tmp_path, [], ticked, scene='STAR_CONFIRM')
    assert [row['path'] for row in written] == [own_capture.STAR_CHECKED] and written[0]['page'] == 'grace confirmation'
    x, y, w, h = written[0]['rect']
    # Inside the band the confirmation's reader searches, and the size the manifest records.
    assert (w, h) == (36, 36) and 1060 <= x and x + w <= 1116 and 516 <= y and y + h <= 581
    assert float((saved(tmp_path, own_capture.STAR_CHECKED).max(axis=2) > 170).mean()) > .10
    # A light page is not a stroke.
    assert own_capture.ticked_box(np.full((1080, 1920, 3), 240, np.uint8)) is None


def box(image, rect, ticked):
    x, y, w, h = rect
    cv2.rectangle(image, (x, y), (x + w - 1, y + h - 1), (150, 150, 150), 3)
    if ticked:
        tick(image, (x + 4, y + 4, w - 8, h - 8))


def test_the_inventory_filters_are_cut_only_in_the_state_the_pictures_are_named_for(tmp_path):
    page = words([('IDENTITIES: Owned', (200, 70, 320, 40))])
    right = np.full((1080, 1920, 3), 20, np.uint8)
    box(right, own_capture.OWNED[1], True)
    box(right, own_capture.ALL[1], False)
    both = right.copy()
    box(both, own_capture.ALL[1], True)
    assert own_capture.offer(tmp_path, page, both) == []
    assert own_capture.offer(tmp_path, [], right) == []
    written = own_capture.offer(tmp_path, page, right)
    assert [row['path'] for row in written] == [own_capture.OWNED[0], own_capture.ALL[0]]
    assert saved(tmp_path, own_capture.ALL[0]).shape == (29, 29, 3)


def arrow(image, rect):
    x, y, w, h = rect
    cv2.arrowedLine(image, (x + w - 4, y + h // 2), (x + 4, y + h // 2), (220, 220, 220), 9, tipLength=.3)


def test_back_arrows_are_cut_where_an_arrow_is_and_not_from_a_blank_corner(tmp_path):
    blank = np.full((1080, 1920, 3), 25, np.uint8)
    assert own_capture.offer(tmp_path, [], blank, scene='TUTORIAL') == []
    assert own_capture.offer(tmp_path, [], blank, scene='TEAM_LIBRARY') == []
    card = blank.copy()
    arrow(card, own_capture.TUTORIAL_BACK[1])
    written = own_capture.offer(tmp_path, [], card, scene='TUTORIAL')
    assert [row['path'] for row in written] == [own_capture.TUTORIAL_BACK[0]] and written[0]['rect'] == [111, 50, 64, 42]
    # The card's page triangle: gold, pointing right, where the window presses it.
    turning = blank.copy()
    cv2.fillPoly(turning, [np.array([(1787, 517), (1787, 561), (1826, 539)], np.int32)], (60, 170, 230))
    written = own_capture.offer(tmp_path, [], turning, scene='TUTORIAL')
    assert [row['path'] for row in written] == [own_capture.TUTORIAL_NEXT[0]]
    # Cut 76x52 around the triangle and stored at the registry's 1280 scale (51x35).
    assert written[0]['rect'] == [1782, 505, 76, 52]
    assert saved(tmp_path, own_capture.TUTORIAL_NEXT[0]).shape == (35, 51, 3)
    library = blank.copy()
    arrow(library, (100, 55, 60, 28))
    written = own_capture.offer(tmp_path, [], library, scene='TEAM_LIBRARY')
    assert [row['path'] for row in written] == [own_capture.LIBRARY_BACK[0]]
    x, y, w, h = written[0]['rect']
    assert (w, h) == (75, 38) and x <= 100 and x + w >= 160 and y <= 55 and y + h >= 83
    details = words([('Summary', (1100, 300, 120, 30)), ('Skill', (1250, 300, 80, 30)),
                     ('Sanity', (1380, 300, 100, 30)), ('Level Up', (1560, 330, 130, 30))])
    sheet = blank.copy()
    arrow(sheet, own_capture.DETAILS_BACK[1])
    assert own_capture.offer(tmp_path, details[:3], sheet) == []
    written = own_capture.offer(tmp_path, details, sheet)
    assert [row['path'] for row in written] == [own_capture.DETAILS_BACK[0]]


def png(width, height, salt=b''):
    return b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR' + struct.pack('>II', width, height) + b'\x08\x06\x00\x00\x00' + salt


def installation(tmp_path, rows):
    manifest = dict(version=1, root='assets/resource/base', files=rows,
                    groups={name: dict(feature=name, import_tool='tool') for name in {row['group'] for row in rows}})
    base = tmp_path / 'assets/resource/base'
    base.mkdir(parents=True, exist_ok=True)
    (base / 'local-assets.json').write_text(json.dumps(manifest), encoding='utf-8')
    return base


ROWS = [dict(path='image/gifts/a.png', origin='lix', group='gifts', sha256='1' * 64, size=[17, 16]),
        dict(path='image/reward/module-currency.png', origin='own-capture', group='reward', sha256='2' * 64, size=[57, 55]),
        dict(path='image/navigation/tutorial-back.png', origin='own-capture', group='navigation', sha256='3' * 64, size=[64, 42]),
        dict(path='image/navigation/star-convert-unchecked.png', origin='own-capture', group='navigation',
             sha256='4' * 64, size=[36, 36]),
        dict(path='image/map/node_badge.png', origin='own-capture', group='map', sha256='5' * 64, size=[23, 19])]


def test_the_check_before_a_task_asks_only_for_what_somebody_has_to_supply(tmp_path):
    base = installation(tmp_path, ROWS)
    assert len(local_assets.describe(local_assets.inventory(tmp_path))) == 4
    lines = own_capture.gate(tmp_path)
    assert len(lines) == 1 and lines[0].startswith('gifts: 1 of 1 missing')
    assert own_capture.to_cut(local_assets.inventory(tmp_path)) == 2
    (base / 'image/gifts').mkdir(parents=True)
    import hashlib
    data = png(17, 16)
    rows = [dict(ROWS[0], sha256=hashlib.sha256(data).hexdigest())] + ROWS[1:]
    installation(tmp_path, rows)
    (base / 'image/gifts/a.png').write_bytes(data)
    assert own_capture.gate(tmp_path) == []
    # A picture that is there with the wrong size is still named: nobody will cut over it.
    (base / 'image/reward').mkdir(parents=True)
    (base / 'image/reward/module-currency.png').write_bytes(png(10, 10))
    assert own_capture.gate(tmp_path)[0].startswith('reward: 0 of 1 missing, 1 invalid')


def test_a_cut_that_would_not_find_itself_at_its_readers_scale_is_not_written(tmp_path):
    image = frame()
    rect = (300, 300, 51, 35)
    piece_at_1920 = piece(image, rect)
    # Used at 1920 as cut: found again.
    assert own_capture.finds_itself('image/reward/deduction-sign.png', piece(image, (300, 300, 17, 26)),
                                    (300, 300, 17, 26), image)
    # The same 51x35 piece stored for a reader that scales it up from 1280 (the tutorial
    # arrow, 2026-12-03): scaled to 76x52 it no longer fits where it came from.
    assert not own_capture.finds_itself(own_capture.TUTORIAL_NEXT[0], piece_at_1920, rect, image)
    # Cut at 76x52 and stored at 51x35, as the rule does now: found again.
    big = (300, 300, 76, 52)
    smooth = cv2.GaussianBlur(image, (0, 0), 3)
    small = cv2.resize(piece(smooth, big), (51, 35), interpolation=cv2.INTER_AREA)
    assert own_capture.finds_itself(own_capture.TUTORIAL_NEXT[0], small, big, smooth)


def test_every_own_capture_of_the_real_manifest_is_cut_by_the_program_or_not_needed():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1]
    rows = [row for row in local_assets.load(root)['files'] if row['origin'] == 'own-capture']
    paths = {row['path'] for row in rows}
    assert paths == own_capture.AUTOMATIC | own_capture.OPTIONAL and not own_capture.AUTOMATIC & own_capture.OPTIONAL
    sizes = {row['path']: row['size'] for row in rows}
    fixed = dict([own_capture.OWNED, own_capture.ALL, own_capture.DETAILS_BACK, own_capture.TUTORIAL_BACK]
                 + [pair for pairs in own_capture.REWARD.values() for pair in pairs])
    for path, rect in fixed.items():
        assert list(rect[2:]) == sizes[path], path
    assert list(own_capture.STAR_SIZE) == sizes[own_capture.STAR_CHECKED]
    assert list(own_capture.THEME_CLIP_SIZE) == sizes[own_capture.THEME_CLIP]
    assert list(own_capture.LIBRARY_BACK[1]) == sizes[own_capture.LIBRARY_BACK[0]]
    assert list(own_capture.TUTORIAL_NEXT[1]) == sizes[own_capture.TUTORIAL_NEXT[0]]
    assert all(sizes['image/event/odds_%s.png' % tier] == list(own_capture.ODDS_SIZE)
               for tier in ('very_high', 'high', 'normal', 'very_low'))


def test_the_fetch_summary_says_the_rest_is_cut_by_the_program(tmp_path):
    installation(tmp_path, ROWS[1:4])
    summary = dict(repository='https://example.invalid/owner/name', commit='0' * 40, written=0, already=0, total=0,
                   refused=[], failed=[], interrupted=False)
    text = ' '.join(asset_fetch.say(summary, local_assets.inventory(tmp_path)))
    assert '镜牢可以运行了' in text and '还有 2 张小图' in text and '不用你准备' in text
    blocked = ' '.join(asset_fetch.say(summary, local_assets.inventory(installation(tmp_path / 'b', ROWS).parents[2])))
    assert '还缺：gifts（1 张）' in blocked and '镜牢不能运行' in blocked
    line = own_capture.say([dict(path='image/reward/module-currency.png', rect=[1, 2, 3, 4], page='reward dialog')])
    assert '1 张小图' in line and 'module-currency.png' in line and '镜牢领奖框' in line
    # Every page a cut can come from has a name the player reads.
    import inspect
    import re
    named = set(re.findall(r"keep\([^\n]*, '([a-z ]+)'\)", whole_function(own_capture.offer)))
    assert named == set(own_capture.PAGES)


def catalogue(tmp_path, clip_bytes=None):
    base = installation(tmp_path, [dict(path='image/navigation/theme-card-clip.png', origin='own-capture',
                                        group='navigation', sha256='6' * 64, size=[15, 35])])
    data = dict(version=1, reference_width=1280, reference_height=720, names=[dict(name='A Pack')], aliases={},
                glyphs=dict(theme_card_clip=dict(path='image/navigation/theme-card-clip.png', sha256='6' * 64)))
    (base / 'theme-catalog.json').write_text(json.dumps(data), encoding='utf-8')
    if clip_bytes is not None:
        (base / 'image/navigation').mkdir(parents=True, exist_ok=True)
        (base / 'image/navigation/theme-card-clip.png').write_bytes(clip_bytes)
    return base


def test_the_theme_catalogue_loads_without_the_clip_and_with_anybodys_own_cut(tmp_path):
    assert 'theme_card_clip' not in ThemeCatalog(catalogue(tmp_path / 'none')).glyphs
    ok, mine = cv2.imencode('.png', np.random.default_rng(1).integers(0, 255, (35, 15, 3), dtype=np.uint8))
    loaded = ThemeCatalog(catalogue(tmp_path / 'mine', mine.tobytes()))
    assert loaded.glyphs['theme_card_clip'].shape == (35, 15)
    ok, wrong = cv2.imencode('.png', np.zeros((30, 15, 3), np.uint8))
    with pytest.raises(ValueError, match='wrong size'):
        ThemeCatalog(catalogue(tmp_path / 'wrong', wrong.tobytes()))
