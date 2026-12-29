"""The battle's fixed top-right buttons: is this a battle, and is it the board or the fight?

Study 2026-12-10 (wiki 9.3.18; 15,994 local frames, two teams). Text anchors on the battle
board come and go with the red battlefield and the team's size: TURN on 93% of boards,
WAVE on 50%, and both together lost often enough to end runs on
`the_battle_stayed_unreadable`. Two pictures at fixed places do not:

* the settings gear *with its battle button frame* at (1817,27,72,66) matched every
  battle board (216/216) and 83% of the unreadable frames inside a fight, and no other
  named page (best 0.54 on the map, shop, events and the rest). The bare gear glyph is
  not enough: the dungeon pages draw the same glyph at the same place, in another frame.
* the speed button's `MAX` at (1636,44,62,34) matched every battle board and nothing
  else, including the fight's own resolution, which hides it.

So gear and MAX is the planning board; gear without MAX is the fight resolving, which is
waited out and never pressed. A frame with neither says nothing here.

The pictures are game art and are not shipped: `own_capture` cuts them from the
player's own battle board the first time a board is read with its TURN caption. Until
then `read` returns None and every caller keeps its text rules. Nothing here presses
anything.
"""
from pathlib import Path

SIZE = (1920, 1080)
GEAR = ('image/battle/battle-gear.png', (1817, 27, 72, 66))
MAX = ('image/battle/battle-max.png', (1636, 44, 62, 34))
#: How far around its place a picture is looked for, in pixels of the 1920 frame.
WINDOW = 14
#: Measured: 0.99 on boards, at most 0.54 on any other page.
BAR = .80

_cache = {}


def _template(root, path):
    import cv2
    target = Path(root) / 'assets/resource/base' / path
    try:
        stamp = target.stat().st_mtime_ns
    except OSError:
        return None
    key = str(target)
    if _cache.get(key, (None,))[0] != stamp:
        _cache[key] = (stamp, cv2.imread(str(target)))
    return _cache[key][1]


def _score(image, template, rect):
    import cv2
    x, y, w, h = rect
    window = image[max(0, y - WINDOW):y + h + WINDOW, max(0, x - WINDOW):x + w + WINDOW]
    if window.shape[0] < template.shape[0] or window.shape[1] < template.shape[1]:
        return None
    return round(float(cv2.matchTemplate(window, template, cv2.TM_CCOEFF_NORMED).max()), 4)


def read(root, image):
    """``dict(gear=score, max=score)`` for a frame, or None without both pictures."""
    if image is None or getattr(image, 'ndim', 0) != 3:
        return None
    gear, speed = _template(root, GEAR[0]), _template(root, MAX[0])
    if gear is None or speed is None:
        return None
    if image.shape[1::-1] != SIZE:
        import cv2
        image = cv2.resize(image, SIZE, interpolation=cv2.INTER_LINEAR)
    return dict(gear=_score(image, gear, GEAR[1]), max=_score(image, speed, MAX[1]))


def kind(chrome):
    """'board', 'resolving' or None, from a `read` result (or a frame record's copy)."""
    if not isinstance(chrome, dict):
        return None
    gear, speed = chrome.get('gear'), chrome.get('max')
    if not isinstance(gear, (int, float)) or gear < BAR:
        return None
    return 'board' if isinstance(speed, (int, float)) and speed >= BAR else 'resolving'


#: The plans that press the board's two controls (window.plan_step, BATTLE_HUD).
ASSIGN_REASONS = ('win_rate_is_the_proven_auto_assign_control',
                  'damage_is_the_proven_auto_assign_control')
START_REASON = 'start_button_submits_the_assigned_turn'
#: How many times an unread board is pressed at the spots of this fight's last read
#: board before the run stops (2026-12-10).
BOARD_PRESSES = 2


def remember(spots, plan):
    """Keep where this fight's read board had its assignment and Start controls.

    Within one fight the team does not change, so neither do these two controls; a
    later board whose controls are not read is pressed at the same spots.
    """
    reason, target = plan.get('reason'), plan.get('target')
    if not target:
        return
    if reason in ASSIGN_REASONS:
        spots['assign'] = list(target)
    elif reason == START_REASON:
        spots['start'] = list(target)


def remembered_presses(spots):
    """[assignment box, Start box] when both were seen in this fight, else None."""
    spots = spots or {}
    if spots.get('assign') and spots.get('start'):
        return [spots['assign'], spots['start']]
    return None


def forget_outside_battle(state, page):
    """A named page outside the battle ends the fight the spots belonged to."""
    from ..screen.pages import BATTLE_PAGES
    if page not in BATTLE_PAGES:
        state.pop('battle_spots', None)
