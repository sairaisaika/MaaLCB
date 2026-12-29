"""One press or one swipe outside the loop, for the daily tasks."""
from __future__ import annotations

import random
import time
from pathlib import Path

from ..screen.vision import inset_box
from .game_input import bounded_read
from .observer import observe
from .page_facts import resolve_scene

def _settle(observer, before, before_sha, rounds, interval, deadline, *, on_round=None):
    """Read until the screen moves, at most ``rounds`` times: the window's own loop.

    The first observation is the frame the caller already has; a reading that is
    still the same picture is read again until ``rounds`` is spent. ``changed`` is
    the final reading compared with ``before_sha``: a frame with no hash at all is
    never called a change.
    """
    after = before
    for round_index in range(max(1, rounds)):
        if round_index:
            time.sleep(interval)
        # A re-read must not be able to wait forever: with no deadline the call below
        # could spend minutes inside one screenshot (the 383 s gap in
        # evidence/runtime/packaged-mirror-20261023-134753 had no bound of its own).
        after = observe(observer, bounded_read(deadline))
        # A re-read is a step the run took, so it must be visible in the journal: the
        # 383 s gap in evidence/runtime/packaged-mirror-20261023-134753 was spent here
        # and wrote nothing, which is why it read as a hang of unknown origin.
        if on_round is not None:
            on_round(round_index + 1)
        if after.get('image_sha256') not in (None, before_sha):
            break
    changed = after.get('image_sha256') not in (None, before_sha)
    return after, changed


def one_shot_click(device, observer, box, *, label='one_shot_click', index=None,
                   deadline=None, journal=None, rounds=3, interval=4.0, preflight=None):
    """One diagnostic click on a named box, proved by the frame changing.

    The window's ``--click-box``. It is not part of the dungeon loop: it exists so a
    calibration point can be pressed and watched, and it never plans anything.
    """
    before = observe(observer, deadline)
    if preflight is not None:
        box = preflight(before)
    before_sha = before.get('image_sha256')
    box = [int(value) for value in box]
    inset = inset_box(tuple(box), .3)
    x, y, w, h = inset
    point = (random.randint(x, x + max(1, w)), random.randint(y, y + max(1, h)))
    delay = random.randint(350, 750)
    label = label if index is None else '%s[%d]' % (label, index)
    if journal is not None:
        journal.record('one_shot_intent', label=label, box=box, point=list(point),
                       delay_ms=delay)
    device.click(point[0], point[1])
    time.sleep(delay / 1000)
    after, changed = _settle(observer, before, before_sha, rounds, interval, deadline,
                            on_round=(None if journal is None
                                      else lambda index: journal.record('window_reobserve', round=index)))
    return {'label': label, 'action': 'click', 'target': box,
            'click_point': list(point), 'delay_ms': delay,
            'page_before': before.get('scene'), 'page_after': after.get('scene'),
            'scene_before': before.get('scene'), 'scene_after': after.get('scene'),
            'observation': before, 'settled': after, 'passed': bool(changed),
            'reason': ('one_shot_screen_changed' if changed
                       else 'one_shot_screen_unchanged')}


def one_shot_swipe(device, observer, parts, *, label='one_shot_click', index=None,
                   deadline=None, journal=None, rounds=3, interval=4.0):
    """One diagnostic drag, proved by the frame changing (the window's ``--swipe``)."""
    before = observe(observer, deadline)
    before_sha = before.get('image_sha256')
    parts = [int(value) for value in parts]
    duration = parts[4] if len(parts) > 4 else 600
    label = '%s_swipe' % label if index is None else '%s_swipe[%d]' % (label, index)
    if journal is not None:
        journal.record('one_shot_intent', label=label, gesture='swipe',
                       points=list(parts), duration_ms=duration)
    device.swipe(parts[0], parts[1], parts[2], parts[3], duration)
    time.sleep(max(0.6, duration / 1000))
    after, changed = _settle(observer, before, before_sha, rounds, interval, deadline,
                            on_round=(None if journal is None
                                      else lambda index: journal.record('window_reobserve', round=index)))
    return {'label': label, 'action': 'swipe', 'target': parts,
            'duration_ms': duration,
            'page_before': before.get('scene'), 'page_after': after.get('scene'),
            'scene_before': before.get('scene'), 'scene_after': after.get('scene'),
            'observation': before, 'settled': after, 'passed': bool(changed),
            'reason': ('one_shot_screen_changed' if changed
                       else 'one_shot_screen_unchanged')}


def observed_page(observer, registry, settings, *, journal=None, deadline=None):
    """The zero-input read the window's ``--observe-page`` prints."""
    record = observe(observer, deadline)
    page = resolve_scene(registry, observer.directory, record)
    frames = sorted(Path(observer.directory).glob('frame-*.png'))
    tokens = [[item['text'], list(item['box']), round(item['score'], 3)]
              for item in record.get('ocr') or []]
    return {'scene': record.get('scene'), 'page': page, 'size': record.get('size'),
            'floor': record.get('floor'), 'pack': record.get('pack'),
            'wave': record.get('wave'), 'turn': record.get('turn'),
            'start_box': record.get('start_box'),
            'auto_assign_buttons': record.get('auto_assign_buttons'),
            'sha256': record.get('image_sha256'),
            'frame': None if not frames else frames[-1].name, 'tokens': tokens}
