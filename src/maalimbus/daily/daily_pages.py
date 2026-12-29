"""The pages of the small dailies, read from text and a few fixed places.

Seen by hand on 2026-12-01 (a 1280x720 device read at 1920x1080):

* Main screen ("Window"): the bottom tabs Window / Sinners / Drive, the status bar with
  the Enkephalin count ("23/147"), three round icons at the top right (notices, mail,
  settings) and, under them, a column of banners. The top banner opens the season
  pass; its picture changes with the season, so it is found by its place.
* Season pass: two tabs, "Battle Pass" and "Pass Missions". Missions has three lists
  (Daily / Weekly / Seasonal, on side tabs with rotated captions) of five rows. A
  finished row lights up (orange frame, brown fill) and one press claims it, with no
  question. "Battle Pass" shows "Claim All" at the bottom right while something can be
  claimed; it answers with "Rewards Acquired" and a Confirm.
* Mailbox: "Mailbox", "No mail in storage." or mails, and History / Close / Claim All.
* Charge Enkephalin (opened from the Enkephalin count): tabs Modules / Use Lunacy / Use
  Boxes; on Modules a count with << - + >>, "Insufficient Enkephalin." under 20, and
  Cancel / Confirm.

Places without text are boxes in 1920x1080 units and are scaled to the frame.
"""
import json
import re
from pathlib import Path

from ..screen.vision import find

#: The Mirror task's own ledger; `active` is the run that was entered and not finished.
RUN_LEDGER = 'user-run-ledger.json'
#: What a daily answers when the game stands inside that run: it does nothing this time
#: and has not failed.
MIRROR_RUN_OPEN = 'left_for_the_mirror_run_in_progress'


def mirror_run_open(config):
    """Whether the run ledger holds a Mirror run that was entered and not finished.

    Live 2026-12-01: a Mirror task had stopped on floor 2, and the next start of the
    list began with the module exchange. It stood in the dungeon's shop, knew no way to
    the main screen, failed, and "after a task fails: stop" then skipped every task
    after it, the Mirror task that would have finished the run included.
    """
    try:
        active = json.loads((Path(config) / RUN_LEDGER).read_text(encoding='utf-8')).get('active')
    except (OSError, ValueError, AttributeError):
        return False
    return isinstance(active, dict) and bool(active.get('id'))


HOME_BANNER = (1420, 285, 400, 140)
MAIL_ICON = (1650, 160, 56, 56)
PASS_BACK = (95, 50, 110, 65)
SIDE_TABS = {'daily': (382, 300, 48, 130), 'weekly': (382, 515, 48, 165), 'seasonal': (382, 730, 48, 150)}
#: The five mission rows: centre y, and the part of a row that is pressed.
ROW_CENTRES = (333, 465, 596, 728, 858)
ROW_SPAN = (518, 1050)
ROW_PRESS = (600, 380)
CHARGE_MAX = (1186, 472, 44, 46)
ENKEPHALIN_PER_MODULE = 20


def scaled(box, size):
    sx, sy = size[0] / 1920, size[1] / 1080
    return [round(box[0] * sx), round(box[1] * sy), round(box[2] * sx), round(box[3] * sy)]


def _one(records, pattern, roi, size, threshold=.85):
    hits = find(records, pattern, roi, size, threshold)
    return list(hits[0].box) if len(hits) == 1 else None


def main_bar(records, size):
    """Whether the bottom bar with its tabs is on the page (the main screen and Drive both have it)."""
    return all(find(records, pattern, roi, size, .85) for pattern, roi in (
        (r'^Window$', (.60, .86, .69, .96)), (r'^Sinners$', (.66, .86, .74, .96)),
        (r'^Drive$', (.73, .86, .81, .96)), (r'^Inventory$', (.44, .90, .56, .97))))


def drive_tab(records, size):
    """The "Drive" tab of the bottom bar, bound only when the whole bar is read; or None."""
    if not main_bar(records, size):
        return None
    return _one(records, r'^Drive$', (.73, .86, .81, .96), size)


def window_tab(records, size):
    """The "Window" tab of the bottom bar (the way back to the main screen), or None."""
    return _one(records, r'^Window$', (.60, .86, .69, .96), size)


def enkephalin(records, size):
    """``(count, limit, box)`` of the status bar's Enkephalin text, or None."""
    for hit in find(records, r'^\d{1,3}\s*/\s*\d{2,3}$', (.26, .89, .35, .96), size, .9):
        have, limit = (int(v) for v in re.findall(r'\d+', hit.text))
        return have, limit, list(hit.box)
    return None


def season_pass(records, size):
    """The season pass page: ``dict(battle_pass, missions)`` with the two tab captions, or None."""
    battle = _one(records, r'^Battle\s*Pass$', (.11, .03, .25, .12), size)
    missions = _one(records, r'^Pass\s*Missions$', (.22, .03, .36, .12), size)
    if battle is None or missions is None:
        return None
    return dict(battle_pass=battle, missions=missions)


def missions_shown(records, size):
    """Whether the Missions tab's rows are on the page (their captions end in a count or a noun)."""
    return bool(find(records, r'(time\(s\)|enemies|Abnormalit|Module)', (.30, .25, .56, .82), size, .8))


def claim_all(records, size):
    """The pass page's "Claim All" (bottom right), or None when nothing can be claimed."""
    return _one(records, r'^Claim\s*All$', (.58, .77, .72, .86), size)


def claimable_rows(image, size):
    """The mission rows that can be claimed now, top first, as the boxes to press.

    A finished, unclaimed row is lit: on the day's page its fill averaged 97 and 6% of it
    was bright orange; unfinished and claimed rows were at 22-34 and 0-1%.
    """
    import cv2
    rows = []
    sx, sy = size[0] / 1920, size[1] / 1080
    x0, x1 = round(ROW_SPAN[0] * sx), round(ROW_SPAN[1] * sx)
    for centre in ROW_CENTRES:
        y = round(centre * sy)
        crop = image[max(0, y - round(57 * sy)):y + round(57 * sy), x0:x1]
        if crop.size == 0:
            continue
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        bright = ((hsv[..., 0] >= 8) & (hsv[..., 0] <= 25) & (hsv[..., 1] > 150) & (hsv[..., 2] > 200)).mean()
        inner = hsv[round(15 * sy):-round(15 * sy), round(90 * sx):round(450 * sx), 2]
        if float(bright) >= .03 and float(inner.mean()) >= 65:
            rows.append(scaled((ROW_PRESS[0], centre - 40, ROW_PRESS[1], 80), size))
    return rows


#: The red badge on a side tab (Daily, Weekly, Seasonal) while its list holds a row that
#: can be claimed, in view or below the five rows in view. Measured on the frames of the
#: 2026-12-02 claim (pi-20261202-183735): 1,072 to 1,135 px of the colour rule below
#: while one to five rows were lit, 0 px on the frame after the last one was claimed
#: and on the other two tabs throughout. Region and colour rule are the ones another
#: Limbus assistant (AALC, `tasks/daily/get_prize.py`) uses at 2560x1440, scaled.
TAB_DOTS = {'daily': (390, 274, 71, 56), 'weekly': (390, 488, 71, 63), 'seasonal': (390, 701, 71, 64)}
TAB_DOT_PIXELS = 280
#: One page of a mission list, dragged up: five rows of 131 px (`ROW_CENTRES`).
MISSION_SCROLL = (750, 900, 750, 248, 900)


def tab_lit(image, size, name):
    """Whether the side tab `name` carries its red badge."""
    import numpy as np
    x, y, w, h = scaled(TAB_DOTS[name], size)
    crop = image[y:y + h, x:x + w].astype(np.int16)
    if crop.size == 0:
        return False
    blue, green, red = crop[..., 0], crop[..., 1], crop[..., 2]
    mask = (red >= 110) & (red - np.maximum(green, blue) >= 100) & (green <= 30) & (blue <= 30)
    return int(mask.sum()) >= TAB_DOT_PIXELS * (size[0] / 1920) ** 2


def popup(records, size):
    """A notice with one Confirm on top of the page: ``dict(kind, confirm)`` or None."""
    for kind, pattern, roi in (('rewards_acquired', r'^Rewards\s*Acquired$', (.38, .28, .62, .40)),
                               ('pass_level_up', r'^Pass\s*Level\s*Up$', (.38, .28, .62, .40))):
        if find(records, pattern, roi, size, .85):
            confirm = _one(records, r'^[^A-Za-z]{0,2}\s*Confirm$', (.42, .58, .60, .72), size)
            return dict(kind=kind, confirm=confirm)
    return None


def mailbox(records, size):
    """The mailbox: ``dict(empty, claim_all, close)`` or None."""
    if not find(records, r'^Mailbox$', (.42, .12, .58, .21), size, .85):
        return None
    return dict(empty=bool(find(records, r'^No mail in storage', (.30, .40, .70, .56), size, .8)),
                claim_all=_one(records, r'^Claim\s*All$', (.69, .72, .82, .80), size),
                close=_one(records, r'^Close$', (.55, .72, .66, .80), size))


def lone_confirm(records, size):
    """The one Confirm of a notice with nothing to decide (no Cancel beside it), or None.

    For the notice after the mailbox's "Claim All". It has not been seen on this rig
    (the mailbox was empty on every run up to 2026-12-02); another Limbus assistant
    (AALC) presses a confirm there before closing the box. Whatever the notice prints,
    its one Confirm is the only thing to press.
    """
    if find(records, r'Cancel$', (.20, .40, .80, .95), size, .8):
        return None
    return _one(records, r'^[^A-Za-z]{0,2}\s*Confirm$', (.30, .40, .70, .95), size)


def charge(records, size):
    """The Charge Enkephalin dialog: ``dict(modules_tab, insufficient, confirm, cancel)`` or None."""
    if not find(records, r'^Charge\s*Enkephalin$', (.38, .11, .62, .21), size, .85):
        return None
    return dict(modules_tab=_one(records, r'^Modules$', (.33, .27, .45, .34), size),
                insufficient=bool(find(records, r'^Insufficient\s*Enkephalin', (.38, .64, .62, .71), size, .8)),
                confirm=_one(records, r'^[^A-Za-z]{0,2}\s*Confirm$', (.54, .70, .68, .78), size),
                cancel=_one(records, r'Cancel$', (.33, .70, .47, .78), size, .8))
