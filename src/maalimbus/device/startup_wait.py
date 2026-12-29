"""Wait out a game that is still starting, for the tasks that begin at the main screen.

"Open game" ends when the game is in the foreground, which is before its logo. The
Mirror loop walks the title screen itself; the dailies did not. Live 2026-12-01
(pi-20261201-110019, the first list started with the game closed): the module exchange
read the logo, the content warning and the title screen, called it a page it did not
know after seven seconds and failed, and "after a task fails: stop" skipped the rest of
the list.

The pages, as that run read them: "PROJECT MOON" alone; the content warning ("TRIGGER
WARNING" among its lines); the title screen with "Clear all caches", "Change Account"
and the motto, and after a few seconds "TOUCH TO START". One press on that line starts
the game; then it loads into the main screen.

Nothing here reads a frame by itself: `wait` looks through the observer it is given.
"""
import time

from ..mirror import runner
from ..screen import service_notice
from ..screen.vision import Text, find

#: The longest one wait may last, and how long after the last startup page an unreadable
#: or loading frame still counts as the game coming up.
SECONDS = 150.0
GRACE = 45.0
LOOK = 2.0
TITLE_PRESSES = 3
EVERYWHERE = (0.0, 0.0, 1.0, 1.0)
TOUCH = r'^TOUCH\s*TO\s*START$'
#: Lines only the startup pages print. The account line of the title screen is not one
#: of them and is never recorded.
WORDS = (r'^PROJECT\s*MOON$', r'^TRIGGER\s*WARNING$', r'^Clear all caches$', r'^Change A.{1,3}ount$',
         r'^FACE THE SIN, SAVE THE E\.?G\.?O$')


def state(texts, size):
    """`dict(kind='title', box)` with the line to press, `dict(kind='wait')`, or None.

    A notice of the game's service over the title screen (maintenance, an update) is
    `dict(kind='service', notice)`: nothing to wait for and nothing to press.
    """
    notice = service_notice.known_service_notice(texts, size)
    if notice is not None:
        return dict(kind='service', notice=notice['kind'])
    touch = find(texts, TOUCH, EVERYWHERE, size, .8)
    if len(touch) == 1:
        return dict(kind='title', box=[int(value) for value in touch[0].box])
    if any(find(texts, pattern, EVERYWHERE, size, .8) for pattern in WORDS):
        return dict(kind='wait')
    return None


def wait(observer, device, journal, task, *, seconds=SECONDS):
    """Stay until the startup pages are gone; returns what was seen and pressed.

    Called when a look has shown a startup page. "TOUCH TO START" is pressed, at most
    `TITLE_PRESSES` times; everything else is waited out. The wait ends on the first
    named page after the startup pages, or when an unreadable frame has lasted `GRACE`
    past the last of them, or after `seconds`.
    """
    started = time.monotonic()
    deadline = started + seconds
    until = started + GRACE
    presses = looks = 0
    scene = service = None
    while time.monotonic() < deadline:
        record = runner.observe(observer, deadline)
        looks += 1
        scene = record.get('scene')
        size = tuple(record.get('size') or (1920, 1080))
        texts = [Text(item['text'], tuple(item['box']), item['score']) for item in record.get('ocr', [])]
        seen = state(texts, size)
        if seen is not None and seen['kind'] == 'service':
            # The title screen answered the press with a notice: the caller reads it.
            service = seen['notice']
            break
        if seen is None:
            if scene in ('LOADING', 'UNKNOWN', 'TITLE', 'CONNECTING') and time.monotonic() < until:
                time.sleep(LOOK)
                continue
            break
        until = time.monotonic() + GRACE
        if seen['kind'] == 'title' and presses < TITLE_PRESSES:
            presses += 1
            journal.record('startup_intent', task=task, label='touch_to_start', box=seen['box'], press=presses)
            runner.one_shot_click(device, observer, seen['box'], label='startup_touch_to_start', journal=journal,
                                  deadline=deadline, rounds=3, interval=1)
            continue
        time.sleep(LOOK)
    result = dict(page=scene, presses=presses, looks=looks, seconds=round(time.monotonic() - started, 1),
                  service=service)
    journal.record('startup_waited', task=task, input_sent=bool(presses), **result)
    return result
