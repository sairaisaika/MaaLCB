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
#: The list scrolls (live probe 2026-11-30): rows keep their 138 px pitch but sit at
#: any height. A row is found by its tier bars, whose bottom edge is 17 px above the
#: cell's centre; a cell is used only while its centre is inside the list's window.
ROW_PITCH = 138
BAR_BOTTOM_TO_CENTRE = 17
#: Lower than 690 the window cuts the keyword badge off (the third row before a scroll).
WINDOW = (345, 690)
#: The ring's five slots: top, upper left, upper right, lower left, lower right. Until
#: 2026-12-10 only three were read (top and the two lower ones). The game fills the
#: lower right, upper right, top, upper left and lower left in turn, so the second and
#: fourth gift never counted and every keyword fusion went on to load five gifts where
#: it planned three (live pi-20261210-061439 frames 1528-1544: four tier II and a tier
#: IV fused into one tier IV).
RING = ((550, 322), (353, 393), (742, 393), (353, 548), (742, 548))
POINTS = {1: 3, 2: 6, 3: 10, 4: 15}
TIER_FROM = ((25, 4), (17, 3), (11, 2))


def _scaled(x, y, size):
    return round(x * size[0] / 1920), round(y * size[1] / 1080)


def tier_of(image, x, y, size):
    """1-4 from the yellow numeral at the icon's top-left, or None.

    I, II and III are narrow bars (about 6 px each). IV is a bar and a V about 15 px
    wide; until 2026-12-10 the V counted as a second bar, so a tier IV read as II and
    was loaded into a keyword fusion as fodder (live pi-20261210-061439 frame-1528).
    """
    import cv2
    s = size[0] / 1920
    crop = image[int(y - 58 * s):int(y - 22 * s), int(x - 54 * s):int(x - 24 * s)]
    if crop.size == 0:
        return None
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    yellow = (hsv[..., 0] >= 15) & (hsv[..., 0] <= 35) & (hsv[..., 1] > 120) & (hsv[..., 2] > 120)
    # A bar is a column that is yellow most of its height; one yellow pixel of the
    # gift's own art beside the bars is not a bar (live pi-20261129-214443 frame-0677:
    # a tier II gift with a tan speck read as III).
    cols = list(yellow.mean(axis=0) >= .3)
    runs, width = [], 0
    for lit in cols + [False]:
        if lit:
            width += 1
        elif width:
            runs.append(width)
            width = 0
    wide = [w >= 11 * s for w in runs]
    if any(wide):
        return 4 if wide == [False, True] else None
    return len(runs) if 1 <= len(runs) <= 3 else None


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


def row_centres(image, size=(1920, 1080)):
    """The y of each row of cells the list shows now, top first (1920x1080 units scaled).

    Every cell prints its tier as yellow bars; a column's bars are found as tall yellow
    runs in the strip the bars occupy, and the rows are the run bottoms that share one
    phase of the row pitch. A gift's tooltip can cover cells and print yellow of its
    own, so a run off that phase is ignored. Before any scroll the rows are ROWS.
    """
    import cv2
    s = size[0] / 1920
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    yellow = (hsv[..., 0] >= 15) & (hsv[..., 0] <= 35) & (hsv[..., 1] > 120) & (hsv[..., 2] > 120)
    top, bottom = int(300 * s), int(800 * s)
    bottoms = []
    for x0 in COLUMNS:
        x = round(x0 * s)
        profile = yellow[top:bottom, int(x - 52 * s):int(x - 24 * s)].sum(axis=1) >= 4 * s
        began = None
        for offset, lit in enumerate(list(profile) + [False]):
            if lit and began is None:
                began = offset
            elif not lit and began is not None:
                if offset - began >= 18 * s:
                    bottoms.append((top + offset) / s)
                began = None
    if not bottoms:
        return []
    pitch = ROW_PITCH
    best = max(bottoms, key=lambda b: sum(1 for o in bottoms if min((o - b) % pitch, (b - o) % pitch) <= 4))
    rows = sorted({round(o) for o in bottoms if min((o - best) % pitch, (best - o) % pitch) <= 4})
    merged = []
    for value in rows:
        if merged and value - merged[-1][-1] <= 8:
            merged[-1].append(value)
        else:
            merged.append([value])
    centres = [sum(group) / len(group) + BAR_BOTTOM_TO_CENTRE for group in merged]
    return [round(c * s) for c in centres if WINDOW[0] <= c <= WINDOW[1]]


def selected_of(image, x, y, size):
    """Whether the cell wears the orange outline of a gift already loaded into the ring."""
    import cv2
    s = size[0] / 1920
    sides = 0
    for x0, x1, y0, y1 in ((x - 60 * s, x - 50 * s, y - 30 * s, y + 30 * s), (x + 50 * s, x + 60 * s, y - 30 * s, y + 30 * s),
                           (x - 30 * s, x + 30 * s, y - 60 * s, y - 50 * s), (x - 30 * s, x + 30 * s, y + 50 * s, y + 60 * s)):
        crop = image[int(y0):int(y1), int(x0):int(x1)]
        if crop.size == 0:
            continue
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        orange = (hsv[..., 0] >= 8) & (hsv[..., 0] <= 22) & (hsv[..., 1] > 150) & (hsv[..., 2] > 170)
        sides += float(orange.mean()) >= .15
    return sides >= 3


def read(image, size=(1920, 1080)):
    """Cells of the visible grid, in reading order: dict(box, tier, keyword, selected).

    The rows are where the list shows them now (row_centres), so the grid reads the
    same after a scroll. `selected` marks a gift that is already in the ring: it stays
    in the list with an orange outline, and a second tap would take it out again.
    """
    import cv2
    cells = []
    s = size[0] / 1920
    for y in row_centres(image, size):
        for x0 in COLUMNS:
            x = round(x0 * s)
            frame = image[int(y - 62 * s):int(y + 62 * s), int(x - 62 * s):int(x + 62 * s)]
            if frame.size == 0:
                continue
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            hazard = (hsv[..., 0] >= 15) & (hsv[..., 0] <= 35) & (hsv[..., 1] > 100) & (hsv[..., 2] > 90)
            if int(hazard.sum()) < 400 * s * s:
                continue
            cells.append(dict(box=[int(x - 45 * s), int(y - 45 * s), int(90 * s), int(90 * s)],
                              tier=tier_of(image, x, y, size), keyword=badge_of(image, x, y, size),
                              selected=selected_of(image, x, y, size)))
    return cells


def ring_loaded(image, size=(1920, 1080)):
    """How many of the regular ring's three slots hold a gift.

    An empty slot is a black octagon (mean 0.4, no yellow). A loaded one shows the
    gift inside its yellow hazard frame (live probe 2026-11-30: 939 and 1,367 hazard
    pixels). Until then a dark gift on its dark slot (Stone Tomb, mean 34.7) read as
    empty, so a loaded gift was never seen in the ring.
    """
    import cv2
    s = size[0] / 1920
    count = 0
    for x0, y0 in RING:
        x, y = _scaled(x0, y0, size)
        crop = image[int(y - 62 * s):int(y + 62 * s), int(x - 62 * s):int(x + 62 * s)]
        if crop.size == 0:
            continue
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        hazard = (hsv[..., 0] >= 15) & (hsv[..., 0] <= 35) & (hsv[..., 1] > 100) & (hsv[..., 2] > 90)
        if int(hazard.sum()) >= 300 * s * s:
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


#: The fusions that give a tier above every gift put in: three tier II make a III, two
#: tier III with a II or a III make a IV (POINTS / TIER_FROM). Nothing else does.
PATTERNS = ((2, 2, 2), (3, 3, 2), (3, 3, 3))


def _fits(tiers):
    """Whether these tiers can still grow into one of PATTERNS."""
    for pattern in PATTERNS:
        left = list(pattern)
        for tier in tiers:
            if tier in left:
                left.remove(tier)
            else:
                break
        else:
            return True
    return False


def spare(cells, team_keywords, keywordless=False):
    """The cells keyword fusion may spend: another keyword's gift, not yet in the ring.

    A gift with no badge (the economic gifts among them) is kept, except on the
    final floor's shop, where ``keywordless`` makes it fodder too. A badge read as
    unsure (None) is never spent.
    """
    team = {str(k).casefold() for k in team_keywords or ()}
    if team & {'slash', 'pierce', 'blunt'}:
        team.add('damage')      # one tan badge stands for all three damage types
    allowed = lambda k: k is not None and (k != 'none' or keywordless)
    return [c for c in cells if c.get('tier') and not c.get('selected')
            and allowed(c.get('keyword')) and str(c['keyword']).casefold() not in team]


def next_cell(cells, loaded, team_keywords, keywordless=False):
    """The next gift to load, given the tiers already in the ring, or None.

    The list is longer than its window, so the plan is made a gift at a time and the
    list is scrolled between them (fusion_vision). The first gift decides the fusion:
    a tier III starts one only when a second spare tier III is in view with it (two
    tier III and one more make a IV); otherwise tier II gifts are collected (three
    make a III). After that only what its pattern still needs is loaded: a III after
    a II can never finish (live pi-20261130-173854, floor 4: Poise II then Sinking III,
    with one spare II left in view), so it is not loaded.
    """
    loaded = list(loaded or ())
    choices = spare(cells, team_keywords, keywordless)
    threes = [c for c in choices if c['tier'] == 3]
    twos = [c for c in choices if c['tier'] == 2]
    if not loaded:
        wanted = threes if len(threes) >= 2 else twos
    elif 3 in loaded:
        wanted = threes if loaded.count(3) < 2 else twos + threes
    else:
        wanted = twos
    for cell in wanted:
        if _fits(loaded + [cell['tier']]):
            return cell
    return None
