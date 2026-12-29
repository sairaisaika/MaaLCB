"""Cut the small recognition pictures from the player's own game the first time they are on screen.

Nineteen of the bitmaps the program matches against are pieces of the game's interface:
a currency icon, a tick box, a back arrow, a caption. They cannot be shipped (the game's
art is not this project's to distribute) and until 2026-12-03 a player had to cut each
one by hand from a screenshot, with a Python tool the release package does not carry.

Each of them shows at a known place on a page that can be told from its text alone. So
when a page is read and one of its pictures is still missing, `offer` cuts it from that
very frame: the page is identified by evidence that does not need the picture, the
piece is cut at its place, and it is kept only if it looks like what it should be (a
ticked box has a tick, an empty one is empty, an arrow is an arrow). The file is written
once and never replaced; a player's own hand-cut file always stands.

Where the places come from: the manifest's recorded cut rectangles, and a scan of the
stored frames of 2026-12-01..03 with the hand-cut pictures as the reference: the reward
dialog's cost at (1374,790)/(1431,807) for one digit and (1368,790)/(1425,807) for two,
on 13 of 13 dialogs; the event captions on a grid of 103.6 px from x=69 at y=897, on
every caption found; the theme cards' clips at (475 + 315.67 * i, 254) once the cards
have settled, and elsewhere while they slide in.

The grace confirmation's "Convert Starlight to Cost" box is the one place where the
recorded rectangle was wrong for today's client: (1071,529) is the layout of 2026-10-08,
and on the dialog of 2026-12-02 the box is at x 1080..1115, y 520..559. Its empty state
needs no picture at all (grace_vision.conversion_state reads "unchecked" from the stored
frames with and without one), so only the ticked state is cut, where the tick's stroke is
found. No ticked dialog is among the stored frames: that one rule is untried on the game.

Nothing here presses anything, and nothing is cut on a frame that is not 1920x1080.
"""
from types import SimpleNamespace
from pathlib import Path

from . import local_assets
from ..screen.vision import find

SIZE = (1920, 1080)
EVERYWHERE = (0.0, 0.0, 1.0, 1.0)

#: (x, y, w, h) on the 1920x1080 frame.
REWARD = {1: (('image/reward/module-currency.png', (1374, 790, 57, 55)),
              ('image/reward/deduction-sign.png', (1431, 807, 17, 26))),
          2: (('image/reward/module-currency-two-digit.png', (1368, 790, 57, 55)),
              ('image/reward/deduction-sign-two-digit.png', (1425, 807, 17, 26)))}
#: Where grace_vision.conversion_state looks for the tick's stroke, and the picture's size.
STAR_BAND = (1060, 516, 56, 65)
STAR_SIZE = (36, 36)
STAR_WINDOW = 34
STAR_CHECKED = 'image/navigation/star-convert-checked.png'
OWNED = ('image/navigation/owned-filter-checked.png', (1697, 78, 29, 29))
ALL = ('image/navigation/all-filter-unchecked.png', (1777, 78, 29, 29))
DETAILS_BACK = ('image/navigation/identity-details-back.png', (98, 53, 68, 43))
TUTORIAL_BACK = ('image/navigation/tutorial-back.png', (111, 50, 64, 42))
#: The band every back arrow is looked for in (overlay_dismissal, the agent): x, y, w, h.
BACK_BAND = (75, 25, 135, 95)
LIBRARY_BACK = ('image/navigation/team-library-back.png', (75, 38))
#: The tutorial's page arrow is matched by the anchor registry, which scales its templates
#: from 1280 wide (anchors.json reference_width), so the picture is stored at that scale:
#: 76x52 on the 1920 frame, 5 px left of and 12 px above the triangle the window presses.
#: Measured on the live frame of 2026-12-03 18:36, where the hand-cut picture matched
#: there at 0.998; the first rule cut 51x35 at 1920 and was 0.537 alike.
TUTORIAL_NEXT = ('image/navigation/tutorial_next.png', (51, 35))
TUTORIAL_NEXT_CUT = (-5, -12, 76, 52)
#: The battle board's fixed buttons (battle_chrome): cut from a board whose TURN is read.
from ..battle.battle_chrome import GEAR as BATTLE_GEAR, MAX as BATTLE_MAX
ODDS_Y, ODDS_X0, ODDS_STEP, ODDS_SIZE = 897, 69.0, 103.6, (100, 35)
THEME_CLIP = 'image/navigation/theme-card-clip.png'
THEME_CLIPS = tuple((475 + round(315.67 * index), 254, 23, 53) for index in range(4))
#: The clip is stored at the 1280-wide scale the theme matcher was calibrated on.
THEME_CLIP_SIZE = (15, 35)

#: Pictures stored at the 1280-wide scale their reader scales up from (theme_vision's
#: catalogue and the anchor registry). Every other picture is used at 1920 as cut.
STORED_AT_1280 = frozenset([THEME_CLIP, TUTORIAL_NEXT[0]])
#: A cut is kept only when, scaled the way its reader scales it, it finds itself again on
#: the frame it came from at least this well (see `finds_itself`).
SELF_MATCH = .90

#: What `offer` can cut by itself; the check before a Mirror task does not ask for these.
AUTOMATIC = frozenset(
    [path for pair in REWARD.values() for path, _ in pair]
    + [STAR_CHECKED, OWNED[0], ALL[0], DETAILS_BACK[0], TUTORIAL_BACK[0], LIBRARY_BACK[0],
       TUTORIAL_NEXT[0], THEME_CLIP, BATTLE_GEAR[0], BATTLE_MAX[0]]
    + ['image/event/odds_%s.png' % tier for tier in ('very_high', 'high', 'normal', 'very_low')])
#: Pictures a task starts without. The two empty-box pictures only add a score to the
#: record: conversion_state decides "unchecked" from the ticked picture not matching and
#: no stroke being there. The map's node emblem is a different case: it is not required,
#: but it is used. On 21 sampled map frames of 2026-12-02/03 it matched on 6, and on
#: those the map reader offers more places to press with it than without (321 against
#: 306 over the 21); the other 15 are read the same. Whether a run walks its floors as
#: well without it has not been tried, and nothing cuts it yet.
OPTIONAL = frozenset(['image/map/node_badge.png', 'image/navigation/star-convert-unchecked.png',
                      'image/navigation/star-convert-unchecked-current.png'])


def _cut(image, rect):
    x, y, w, h = rect
    return image[y:y + h, x:x + w]


def _bright(crop, level=170, margin=6):
    """Fraction of bright pixels inside a box, its frame left out."""
    inner = crop[margin:-margin, margin:-margin].max(axis=2)
    return float((inner > level).mean()) if inner.size else 0.0


def _framed(crop):
    """An empty tick box: a lighter frame around a dark inside."""
    grey = crop.max(axis=2).astype('float32')
    inside = grey[6:-6, 6:-6]
    ring = (grey.sum() - inside.sum()) / max(1, grey.size - inside.size)
    return inside.size > 0 and float(ring) > float(inside.mean()) + 12


def _arrow(crop):
    """A light arrow on a dark ground: some light, not mostly light, and wider than tall."""
    light = crop.max(axis=2) > 130
    share = float(light.mean())
    if not .10 <= share <= .65:
        return False
    columns = light.any(axis=0)
    rows = light.any(axis=1)
    return int(columns.sum()) >= crop.shape[1] * .55 and int(rows.sum()) >= crop.shape[0] * .35


def _yellow(crop):
    """Share of saturated yellow pixels: the speed button's MAX letters."""
    import cv2
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    mask = (hsv[..., 0] >= 18) & (hsv[..., 0] <= 35) & (hsv[..., 1] >= 120) & (hsv[..., 2] >= 140)
    return float(mask.mean()) if mask.size else 0.0


def odds_tier(crop):
    """The caption's tier by the colour of its letters, or None.

    Measured on the hand-cut captions (letters = pixels brighter than 110): Very High
    hue 22 saturation 244, High 21/156, Normal 16/91, Very Low 1/242. Anything outside
    these windows is not named: another caption (the game also prints "Low") must not
    be saved under a wrong name.
    """
    import cv2
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    letters = hsv[..., 2] > 110
    if int(letters.sum()) < 150:
        return None
    hue = float(hsv[..., 0][letters].mean())
    saturation = float(hsv[..., 1][letters].mean())
    if (hue <= 5 or hue >= 175) and saturation >= 215:
        return 'very_low'
    if 18 <= hue <= 26 and saturation >= 222:
        return 'very_high'
    if 17 <= hue <= 25 and 135 <= saturation <= 178:
        return 'high'
    if 11 <= hue <= 21 and 70 <= saturation <= 112:
        return 'normal'
    return None


def _blob(image, band, *, level=150, width=(18, 80), height=(14, 60)):
    """The one light shape in `band` of the given size: its box on the frame, or None."""
    import cv2
    import numpy as np
    x0, y0, w, h = band
    mask = (image[y0:y0 + h, x0:x0 + w].max(axis=2) > level).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    found = [stats[i] for i in range(1, count)
             if width[0] <= stats[i][2] <= width[1] and height[0] <= stats[i][3] <= height[1]]
    if len(found) != 1:
        return None
    x, y, box_w, box_h, _ = found[0]
    return (x0 + int(x), y0 + int(y), int(box_w), int(box_h))


def _around(box, size, limit=SIZE):
    """A rectangle of `size` centred on `box`, inside the frame."""
    x = min(max(0, box[0] + box[2] // 2 - size[0] // 2), limit[0] - size[0])
    y = min(max(0, box[1] + box[3] // 2 - size[1] // 2), limit[1] - size[1])
    return (x, y, size[0], size[1])


def ticked_box(image):
    """The ticked conversion box on the grace confirmation: a STAR_SIZE rectangle, or None.

    The same measure conversion_state uses: the share of pixels brighter than 170 in the
    best 34x34 window of the band. It read 0.17 on a ticked box and 0.00 on an empty one
    (2026-10-15); a cut is taken from 0.10 up, and not when most of the window is bright,
    which is a light page and not a stroke.
    """
    import cv2
    x0, y0, w, h = STAR_BAND
    grey = cv2.cvtColor(image[y0:y0 + h, x0:x0 + w], cv2.COLOR_BGR2GRAY)
    total = cv2.integral((grey > 170).astype('uint8'))
    n = STAR_WINDOW
    sums = total[n:, n:] - total[:-n, n:] - total[n:, :-n] + total[:-n, :-n]
    y, x = divmod(int(sums.argmax()), sums.shape[1])
    share = float(sums[y, x]) / (n * n)
    if not .10 <= share <= .60:
        return None
    left = min(max(x0, x0 + x - (STAR_SIZE[0] - n) // 2), x0 + w - STAR_SIZE[0])
    top = min(max(y0, y0 + y - (STAR_SIZE[1] - n) // 2), y0 + h - STAR_SIZE[1])
    return (left, top) + STAR_SIZE


def theme_clip(image):
    """The first theme card's clip when the cards have settled: its rectangle, or None.

    On a settled page the clips sit at (475 + 315.67 * i, 254), 22x52 px each, on up to
    four cards (the existing matcher's positions on the stored frames of 2026-12-01..03).
    While the cards slide in they are elsewhere, so the cut is taken only when at least
    two more of those places hold the same picture as the first.
    """
    import cv2
    first = _cut(image, THEME_CLIPS[0])
    alike = 0
    for x, y, w, h in THEME_CLIPS[1:]:
        window = image[y - 3:y + h + 3, x - 3:x + w + 3]
        if float(cv2.matchTemplate(window, first, cv2.TM_CCOEFF_NORMED).max()) >= .90:
            alike += 1
    if alike < 2 or float(first.max(axis=2).std()) < 6:
        return None
    return THEME_CLIPS[0]


def finds_itself(path, crop, rect, image, *, margin=8):
    """Does the picture, scaled as its reader will scale it, find itself where it was cut?

    A picture is written once and never replaced, so a cut at the wrong scale or place
    would stay wrong for good. On 2026-12-03 the tutorial arrow was cut at 1920 although
    the anchor registry scales it up from 1280: 0.537 like the hand-cut picture, and the
    reader would never have found it. This check, made on the same frame before writing,
    refuses such a cut.
    """
    import cv2
    template = crop
    if path in STORED_AT_1280:
        scale = SIZE[0] / 1280.0
        template = cv2.resize(crop, (max(1, round(crop.shape[1] * scale)), max(1, round(crop.shape[0] * scale))),
                              interpolation=cv2.INTER_LINEAR)
    x, y, w, h = rect
    region = image[max(0, y - margin):y + h + margin, max(0, x - margin):x + w + margin]
    if region.shape[0] < template.shape[0] or region.shape[1] < template.shape[1]:
        return False
    return float(cv2.matchTemplate(region, template, cv2.TM_CCOEFF_NORMED).max()) >= SELF_MATCH


def wanted(root):
    """The automatic pictures this installation does not have yet (paths under the resource root)."""
    base = Path(root) / 'assets/resource/base'
    return {path for path in AUTOMATIC if not (base / path).is_file()}


def _cut_run_pages(cut):
    """The reward dialog, a grace confirmation, the battle board and an event's check row."""
    from ..reward.reward_cost import page_anchors
    if any(path in cut.missing for pair in REWARD.values() for path, _ in pair) and page_anchors(cut.texts, SIZE):
        cost = find(cut.texts, r'^-\s*\d{1,2}$', (.72, .71, .79, .79), SIZE, .85)
        if len(cost) == 1:
            digits = sum(1 for character in cost[0].text if character.isdigit())
            for path, rect in REWARD[digits]:
                cut.keep(path, _cut(cut.image, rect), rect, 'reward dialog')

    # The grace confirmation with "Convert Starlight to Cost" ticked.
    if STAR_CHECKED in cut.missing and cut.scene == 'STAR_CONFIRM':
        rect = ticked_box(cut.image)
        if rect is not None:
            cut.keep(STAR_CHECKED, _cut(cut.image, rect), rect, 'grace confirmation')

    # The battle board, named by its own captions with the turn read: its gear button and
    # its speed button. The MAX button is kept only when it shows its yellow letters.
    if (BATTLE_GEAR[0] in cut.missing or BATTLE_MAX[0] in cut.missing) and cut.scene == 'BATTLE_HUD':
        from ..battle.battle_vision import battle_hud
        hud = battle_hud(cut.texts, SIZE)
        if hud is not None and hud.get('turn') is not None:
            cut.keep(BATTLE_GEAR[0], _cut(cut.image, BATTLE_GEAR[1]), BATTLE_GEAR[1], 'battle board')
            speed = _cut(cut.image, BATTLE_MAX[1])
            if _yellow(speed) >= .08:
                cut.keep(BATTLE_MAX[0], speed, BATTLE_MAX[1], 'battle board')

    # The event's check row: one caption per identity slot, told apart by its colour.
    tiers = {'image/event/odds_%s.png' % tier: tier for tier in ('very_high', 'high', 'normal', 'very_low')}
    if any(path in cut.missing for path in tiers) and (cut.scene == 'EVENT_CHECK' or find(cut.texts, r'^Predicted', EVERYWHERE, SIZE, .8)):
        seen = {}
        for slot in range(12):
            rect = (int(round(ODDS_X0 + ODDS_STEP * slot)), ODDS_Y) + ODDS_SIZE
            tier = odds_tier(_cut(cut.image, rect))
            if tier is not None:
                seen.setdefault(tier, rect)
        for tier, rect in seen.items():
            cut.keep('image/event/odds_%s.png' % tier, _cut(cut.image, rect), rect, 'event check')


def _cut_team_pages(cut):
    """The theme pack page, the identity inventory and the back arrows."""
    import cv2
    # The theme pack page: the clip on top of each card.
    if THEME_CLIP in cut.missing:
        from ..mirror.theme_vision import selection_floor
        if selection_floor(cut.texts, SIZE) is not None:
            rect = theme_clip(cut.image)
            if rect is not None:
                crop = cv2.resize(_cut(cut.image, rect), THEME_CLIP_SIZE, interpolation=cv2.INTER_AREA)
                cut.keep(THEME_CLIP, crop, rect, 'theme packs')

    # The identity inventory with "owned only" ticked and "all" not.
    if OWNED[0] in cut.missing or ALL[0] in cut.missing:
        if len(find(cut.texts, r'^IDENTITIES\s*:\s*[^\d:]+$', (.07, .03, .5, .13), SIZE, .9)) == 1:
            owned, every = _cut(cut.image, OWNED[1]), _cut(cut.image, ALL[1])
            if _bright(owned, margin=5) >= .08 and _bright(every, margin=5) <= .01 and _framed(every):
                cut.keep(OWNED[0], owned, OWNED[1], 'identity inventory')
                cut.keep(ALL[0], every, ALL[1], 'identity inventory')

    # Back arrows, top left: an identity's details, a tutorial card, the team library.
    if any(path in cut.missing for path in (DETAILS_BACK[0], TUTORIAL_BACK[0], LIBRARY_BACK[0], TUTORIAL_NEXT[0])):
        details = all(len(find(cut.texts, pattern, (.50, .22, .94, .42), SIZE, .9)) == 1
                      for pattern in (r'^Summary$', r'^Skill$', r'^Sanity$', r'^Level Up$'))
        if details and _arrow(_cut(cut.image, DETAILS_BACK[1])):
            cut.keep(DETAILS_BACK[0], _cut(cut.image, DETAILS_BACK[1]), DETAILS_BACK[1], 'identity details')
        if cut.scene == 'TUTORIAL':
            if _arrow(_cut(cut.image, TUTORIAL_BACK[1])):
                cut.keep(TUTORIAL_BACK[0], _cut(cut.image, TUTORIAL_BACK[1]), TUTORIAL_BACK[1], 'tutorial')
            # The card's own page triangle, found the way the window finds it to press it
            # (overlay_vision.page_turn_arrows: (1787,517,39,44) on the frames of 2026-10-06).
            from ..screen.overlay_vision import page_turn_arrows
            box = page_turn_arrows(cut.image).get('next')
            if box is not None:
                dx, dy, w, h = TUTORIAL_NEXT_CUT
                rect = (box[0] + dx, box[1] + dy, w, h)
                if rect[0] >= 0 and rect[1] >= 0 and rect[0] + w <= SIZE[0] and rect[1] + h <= SIZE[1]:
                    crop = cv2.resize(_cut(cut.image, rect), TUTORIAL_NEXT[1], interpolation=cv2.INTER_AREA)
                    cut.keep(TUTORIAL_NEXT[0], crop, rect, 'tutorial')
        if cut.scene == 'TEAM_LIBRARY':
            box = _blob(cut.image, BACK_BAND, level=130, width=(30, 75), height=(14, 38))
            if box is not None:
                rect = _around(box, LIBRARY_BACK[1])
                if _arrow(_cut(cut.image, rect)):
                    cut.keep(LIBRARY_BACK[0], _cut(cut.image, rect), rect, 'team library')


def offer(root, texts, image, *, scene=None):
    """Cut what this frame shows of the pictures still missing; returns what was written.

    `texts` are the frame's OCR lines; `scene` is the page's name as the classifier gave
    it (the event check, the tutorial card, the team library and the grace confirmation
    are taken on its word). Each entry of the result is ``dict(path, rect, page)``.
    """
    cut = SimpleNamespace(texts=texts, image=image, scene=scene)
    if cut.image is None or cut.image.shape[1::-1] != SIZE:
        return []
    cut.missing = wanted(root)
    if not cut.missing:
        return []
    import cv2
    base = Path(root) / 'assets/resource/base'
    written = []

    def keep(path, crop, rect, page):
        if path not in cut.missing or crop is None or crop.size == 0:
            return
        if not finds_itself(path, crop, rect, cut.image):
            return
        target = base / path
        target.parent.mkdir(parents=True, exist_ok=True)
        ok, data = cv2.imencode('.png', crop)
        if not ok or target.exists():
            return
        temporary = target.with_name(target.name + '.part')
        temporary.write_bytes(data.tobytes())
        temporary.replace(target)
        cut.missing.discard(path)
        written.append(dict(path=path, rect=[int(v) for v in rect], page=page))
    cut.keep = keep

    # The reward dialog: its cost is printed "-5" or "-18" beside the currency icon.
    _cut_run_pages(cut)

    _cut_team_pages(cut)
    return written


def blocking(groups):
    """An inventory with the pictures taken out that nobody has to supply.

    Those the program cuts by itself and those it works without are not missing in the
    sense of the check before a task. A file that is there with the wrong size still is.
    """
    return {name: dict(group, missing=[path for path in group['missing']
                                       if path not in AUTOMATIC and path not in OPTIONAL])
            for name, group in groups.items()}


def to_cut(groups):
    """How many pictures of an inventory the program will still cut by itself."""
    return sum(1 for group in groups.values() for path in group['missing'] if path in AUTOMATIC)


def gate(root):
    """The groups a Mirror task still cannot start without, as `local_assets.describe` lines."""
    return local_assets.describe(blocking(local_assets.inventory(root)))


#: The pages as the task log calls them.
PAGES = {'reward dialog': '镜牢领奖框', 'grace confirmation': '星光加护确认框', 'event check': '事件判定',
         'theme packs': '主题包选择', 'identity inventory': '人格列表', 'identity details': '人格详情',
         'tutorial': '教学卡片', 'team library': '编队库', 'battle board': '战斗面板'}


def say(written, language='zh'):
    """One line for the task log about the pictures just cut."""
    if language != 'zh':
        return 'Recognition pictures: %d small ones cut from your own game (%s) and kept on this computer.' % (
            len(written), ', '.join(row['path'].rsplit('/', 1)[-1] for row in written))
    return '识别图：在「%s」页面上自己裁好了 %d 张小图（%s），存在你的电脑上，以后不用再准备。' % (
        '、'.join(sorted({PAGES.get(row['page'], row['page']) for row in written})), len(written),
        '、'.join(row['path'].rsplit('/', 1)[-1] for row in written))
