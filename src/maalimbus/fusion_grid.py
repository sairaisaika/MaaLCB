"""The owned-gift grid of a shop's Fuse panel, read from pixels, and what to fuse from it.

The panel lists owned gifts as icons only: no names. Each icon carries its tier as
yellow bars at its top-left (I, II, III) and its keyword as a small badge at its
bottom-right; a keywordless gift has no badge (live pi-20261129-111303 frame-0216, the
list lit after choosing a keyword: Charge II, Burn II, Tremor I, Charge I). That is
enough for keyword fusion, which needs no names: gifts of other keywords go in, one
gift of the chosen keyword comes out.

Fusion rules (Huiji 西西弗之镜, and gift_fusion.POINTS / TIER_FROM): tier I-IV count
3/6/10/15 points; a regular shop makes tier IV from 25 points, III from 17, II from 11;
three gifts give the chosen keyword at 90%. The plan only fuses when the result's tier
is above every gift put in (three tier II make a tier III, two tier III and a tier II
make a tier IV) and never spends a gift whose keyword is the team's, a keywordless one
or one it could not classify.
"""
from itertools import combinations

#: Cell centres at 1920x1080: five columns, three visible rows.
COLUMNS = tuple(1015 + 145 * c for c in range(5))
ROWS = tuple(439 + 138 * r for r in range(3))
#: Regular shop ring: top, left and right slots.
RING = ((550, 322), (343, 530), (757, 530))
POINTS = {1: 3, 2: 6, 3: 10, 4: 15}
TIER_FROM = ((25, 4), (17, 3), (11, 2))


def _scaled(x, y, size):
    return round(x * size[0] / 1920), round(y * size[1] / 1080)


def tier_of(image, x, y, size):
    """1-3 from the yellow bars at the icon's top-left, or None."""
    import cv2
    s = size[0] / 1920
    crop = image[int(y - 58 * s):int(y - 22 * s), int(x - 52 * s):int(x - 24 * s)]
    if crop.size == 0:
        return None
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    yellow = (hsv[..., 0] >= 15) & (hsv[..., 0] <= 35) & (hsv[..., 1] > 120) & (hsv[..., 2] > 120)
    # A bar is a column that is yellow most of its height; one yellow pixel of the
    # gift's own art beside the bars is not a bar (live pi-20261129-214443 frame-0677:
    # a tier II gift with a tan speck read as III).
    cols = (yellow.mean(axis=0) >= .3).astype(int)
    bars = int(cols[0]) + int(((cols[1:] - cols[:-1]) == 1).sum())
    return bars if 1 <= bars <= 3 else None


def badge_of(image, x, y, size):
    """The keyword badge at the icon's bottom-right: a keyword, 'none', or None (unsure)."""
    import cv2
    import numpy as np
    s = size[0] / 1920
    crop = image[int(y + 30 * s):int(y + 62 * s), int(x + 30 * s):int(x + 62 * s)]
    if crop.size == 0:
        return None
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[..., 0].astype(int), hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    strong = (sat > 110) & (val > 110)
    n = int(strong.sum())
    if n < 25:
        pale = (sat < 70) & (val > 170)
        return 'Poise' if int(pale.sum()) >= 40 else 'none'
    h = hue[strong]
    share = lambda lo, hi: float(((h >= lo) & (h <= hi)).mean())
    if share(86, 98) > .6:
        return 'Charge'
    if share(100, 125) > .6:
        return 'Sinking'
    if share(70, 85) > .6:
        return 'Rupture'
    if share(14, 22) > .6 and float(np.median(sat[strong])) > 160:
        return 'Tremor'
    if share(10, 18) > .6 and float(np.median(sat[strong])) < 160:
        # The tan badge shared by Slash, Pierce and Blunt (hue 13-15, saturation ~140;
        # Tremor's orange is ~195): a damage type, not told apart here.
        return 'Damage'
    red = float(((h <= 7) | (h >= 165)).mean())
    orange = share(8, 30)
    if red > .45 and orange > .15:
        return 'Burn'
    if red > .7 and orange < .1:
        return 'Bleed'
    return None


def read(image, size=(1920, 1080)):
    """Cells of the visible grid, in reading order: dict(box, tier, keyword)."""
    import cv2
    cells = []
    s = size[0] / 1920
    for y0 in ROWS:
        for x0 in COLUMNS:
            x, y = _scaled(x0, y0, size)
            frame = image[int(y - 62 * s):int(y + 62 * s), int(x - 62 * s):int(x + 62 * s)]
            if frame.size == 0:
                continue
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            hazard = (hsv[..., 0] >= 15) & (hsv[..., 0] <= 35) & (hsv[..., 1] > 100) & (hsv[..., 2] > 90)
            if int(hazard.sum()) < 400 * s * s:
                continue
            cells.append(dict(box=[int(x - 45 * s), int(y - 45 * s), int(90 * s), int(90 * s)],
                              tier=tier_of(image, x, y, size), keyword=badge_of(image, x, y, size)))
    return cells


def ring_loaded(image, size=(1920, 1080)):
    """How many of the regular ring's three slots hold a gift."""
    s = size[0] / 1920
    count = 0
    for x0, y0 in RING:
        x, y = _scaled(x0, y0, size)
        crop = image[int(y - 35 * s):int(y + 35 * s), int(x - 35 * s):int(x + 35 * s)]
        if crop.size and float(crop.mean()) > 35 and float(crop.std()) > 18:
            count += 1
    return count


def result_tier(tiers):
    points = sum(POINTS[t] for t in tiers)
    for least, tier in TIER_FROM:
        if points >= least:
            return tier
    return 1


def plan(cells, team_keywords, *, slots=3):
    """The cells to fuse, or None: an upgrade made only of other keywords' gifts."""
    team = {str(k).casefold() for k in team_keywords or ()}
    if team & {'slash', 'pierce', 'blunt'}:
        team.add('damage')      # one tan badge stands for all three damage types
    spare = [c for c in cells if c.get('tier') and c.get('keyword') not in (None, 'none')
             and str(c['keyword']).casefold() not in team]
    best = None
    for size in range(2, slots + 1):
        for combo in combinations(spare, size):
            tiers = [c['tier'] for c in combo]
            result = result_tier(tiers)
            if result < 2 or result <= max(tiers):
                continue
            key = (result, -sum(POINTS[t] for t in tiers), -size)
            if best is None or key > best[0]:
                best = (key, combo, result)
    if best is None:
        return None
    _, combo, result = best
    return dict(cells=[dict(c) for c in combo], result_tier=result,
                points=sum(POINTS[c['tier']] for c in combo))
