"""What the Luxcavation pages print, read from text: tabs, stages, the level list, costs.

Luxcavation is reached from Drive. Its page has two tabs on the left, EXP and Thread
(live 2026-11-30/12-01, 1920x1080 frame of a 1280x720 device):

* EXP: stage cards side by side, lowest on the left ("STAGE 08 / 09 / 10", "Difficulty:
  Lv 53 / 58 / 63"). Each card has "Enter" (3 Enkephalin Modules) and "Skip Battle" (6).
* Thread: one card per sin; only the day's card is open, the others print "Opens WED".
  "Enter" opens a "Level Select" list ("Difficulty Lv40 / Lv50 / Lv60", each with its
  own "Enter" and cost, 2 modules).

Nothing here presses anything: the functions answer which page a frame is and which
printed control a rule would press, as boxes in the frame's own coordinates.
"""
import re

from ..screen.vision import find

TITLE = r'^Luxcavation$'
LEVEL_TITLE = r'^Level\s*Select$'
TITLE_ROI = (.04, .23, .19, .31)
TABS = {'experience': (r'^EXP$', (.09, .32, .17, .41)), 'thread': (r'^Thread$', (.08, .41, .18, .50))}
ENTER_ROI = (.20, .62, .97, .70)
SKIP_ROI = (.20, .67, .97, .75)
OPENS = r'^Opens\s+[A-Z]{3}$'
LEVEL = r'Lv\.?\s*(\d{1,3})'


def page(records, size):
    """'LUX_LEVEL_SELECT', 'LUXCAVATION' or None."""
    if not (find(records, TITLE, TITLE_ROI, size, .85)
            and all(find(records, pattern, roi, size, .85) for pattern, roi in TABS.values())):
        return None
    if find(records, LEVEL_TITLE, (.40, .12, .60, .21), size, .85):
        return 'LUX_LEVEL_SELECT'
    return 'LUXCAVATION'


def shown_tab(records, size):
    """Which tab's content the page shows: 'experience', 'thread' or None.

    The tab buttons look the same to the text reader, so the content decides: EXP
    cards print "STAGE" and "Difficulty:", the Thread page prints "Daily Bonuses".
    """
    if find(records, r'^Daily\s*Bonuses$', (.33, .01, .52, .09), size, .8):
        return 'thread'
    if find(records, r'^STAGE$', (.20, .22, .95, .30), size, .8) or find(
            records, r'^Difficulty', (.20, .48, .97, .56), size, .8):
        return 'experience'
    return None


def tab_button(records, size, task):
    """The box of a tab's caption, or None."""
    pattern, roi = TABS[task]
    hits = find(records, pattern, roi, size, .85)
    return list(hits[0].box) if len(hits) == 1 else None


def _column(box, others, size):
    """The texts whose centre lies in the same card column as `box` (a tenth of the width)."""
    centre = box[0] + box[2] / 2
    return [t for t in others if abs(t.box[0] + t.box[2] / 2 - centre) <= .10 * size[0]]


def stages(records, size, kind='enter'):
    """The stage cards' Enter (or Skip Battle) captions, left to right, open cards only.

    Each row is ``dict(box, cost, level)``: the caption's box, the module cost printed
    beside it (None when not read) and the card's "Lv" (EXP only). A Thread card that
    prints "Opens WED" is closed today and is left out.
    """
    pattern, roi = (r'^Enter$', ENTER_ROI) if kind == 'enter' else (r'^Skip\s*Battle$', SKIP_ROI)
    closed = find(records, OPENS, (.20, .34, .97, .46), size, .8)
    costs = find(records, r'^[-−]?\s*\d{1,2}$', (.20, .62, .97, .75), size, .6)
    levels = find(records, r'^Difficulty', (.20, .48, .97, .56), size, .8)
    rows = []
    for hit in sorted(find(records, pattern, roi, size, .85), key=lambda t: t.box[0]):
        if _column(hit.box, closed, size):
            continue
        cost = None
        for text in costs:
            right_of = 0 < text.box[0] - (hit.box[0] + hit.box[2]) <= .09 * size[0]
            same_row = abs((text.box[1] + text.box[3] / 2) - (hit.box[1] + hit.box[3] / 2)) <= .025 * size[1]
            if right_of and same_row:
                cost = int(re.sub(r'\D', '', text.text))
        level = None
        for text in _column(hit.box, levels, size):
            match = re.search(LEVEL, text.text)
            if match:
                level = int(match.group(1))
        rows.append(dict(box=list(hit.box), cost=cost, level=level))
    return rows


def levels(records, size):
    """The Level Select rows in view, top first: ``dict(level, box, cost)``.

    `box` is the row's own "Enter". A row whose level or Enter was not read is left out.
    """
    names = find(records, r'^Difficulty\s*' + LEVEL, (.36, .28, .56, .72), size, .8)
    enters = find(records, r'^Enter$', (.58, .28, .70, .72), size, .85)
    costs = find(records, r'^[-−]\s*\d{1,2}$', (.62, .34, .70, .76), size, .6)
    rows = []
    for name in sorted(names, key=lambda t: t.box[1]):
        centre = name.box[1] + name.box[3] / 2
        enter = [t for t in enters if abs(t.box[1] + t.box[3] / 2 - centre) <= .03 * size[1]]
        if len(enter) != 1:
            continue
        cost = [t for t in costs if 0 < (t.box[1] + t.box[3] / 2) - centre <= .08 * size[1]]
        rows.append(dict(level=int(re.search(LEVEL, name.text).group(1)), box=list(enter[0].box),
                         cost=int(re.sub(r'\D', '', cost[0].text)) if len(cost) == 1 else None))
    return rows


#: "Consecutive Battle ×3": how many fights one Enter plays (live 2026-12-11 frames read
#: "×1", "x1" and "1"). EXP prints it on each card; Level Select prints one above its list.
CONSECUTIVE = r'^Consecutive\s*Battle\s*[x×X]?\s*(\d{1,2})$'


#: Where the chooser's minus and plus sit between an edge label and the middle number.
SIGN_FROM_EDGE = .30


def consecutive(records, size, near=None):
    """``dict(count, box)`` of the consecutive-battle caption, or None.

    `near` is the box of the Enter about to be pressed: on the EXP page each card has
    its own caption, and the one in that card's column is meant.
    """
    hits = find(records, CONSECUTIVE, (.20, .30, .97, .40) if near is not None else (.36, .20, .64, .30), size, .8)
    if near is not None:
        hits = _column(near, hits, size)
    if len(hits) != 1:
        return None
    return dict(count=int(re.search(CONSECUTIVE, hits[0].text).group(1)), box=list(hits[0].box))


def stepper(records, size, caption):
    """The count chooser the caption opens: ``dict(value, one, ten, minus, plus)``.

    It prints one row under the caption, ``1« [-] 10 [+] »10`` (the player's screenshot,
    2026-12-11): the number in the middle is the count, the edges set 1 and 10. The
    plus and minus signs are read when the reader sees them; it does not see them in
    the player's screenshot (OCR'd at game scale, 2026-12-11: "1", "10", "10"), where
    each sits 30% of the way from its edge label to the middle number (minus at x 1545
    between 1503 and 1648, plus at 1752 between 1795 and 1648, both about 40 px wide).
    Every box is only a proposal: the
    walk presses Enter only once the caption itself reads the count it wanted.
    Returns None while the row is not in view.
    """
    x, y, w, h = caption
    centre = x + w / 2
    band = lambda t: (y + h <= t.box[1] + t.box[3] / 2 <= y + h + .12 * size[1]
                      and abs(t.box[0] + t.box[2] / 2 - centre) <= .14 * size[0])
    row = [t for t in records if band(t) and t.score >= .5]
    digits = sorted((t for t in row if re.fullmatch(r'[«»<>]*\s*\d{1,2}\s*[«»<>]*', t.text)),
                    key=lambda t: t.box[0])
    if len(digits) < 3:
        return None
    left, right = digits[0], digits[-1]
    middle = min(digits[1:-1], key=lambda t: abs(t.box[0] + t.box[2] / 2 - centre))
    value = int(re.sub(r'\D', '', middle.text))
    def centre_of(t):
        return (t.box[0] + t.box[2] / 2, t.box[1] + t.box[3] / 2)
    def sign(pattern, edge):
        lo, hi = sorted((centre_of(edge)[0], centre_of(middle)[0]))
        found = [t for t in row if re.fullmatch(pattern, t.text.strip()) and lo < centre_of(t)[0] < hi]
        if len(found) == 1:
            return list(found[0].box)
        cx = centre_of(edge)[0] + (centre_of(middle)[0] - centre_of(edge)[0]) * SIGN_FROM_EDGE
        cy = centre_of(middle)[1]
        return [int(cx - 12), int(cy - 12), 24, 24]
    return dict(value=value, value_box=list(middle.box), one=list(left.box), ten=list(right.box),
                minus=sign(r'[-−—–_]', left), plus=sign(r'[+＋]', right))


def modules(records, size):
    """The Enkephalin Module count of the status bar at the bottom left, or None."""
    hits = find(records, r'^\d{1,4}$', (.22, .86, .26, .91), size, .9)
    return int(hits[0].text) if len(hits) == 1 else None
