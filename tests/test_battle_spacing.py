"""A battle board is walked at the battle's own spacing (D158)."""

import time

from maalimbus.mirror import runner
from maalimbus.mirror.runner import MirrorRunner


def _loop(page):
    loop = MirrorRunner.__new__(MirrorRunner)
    loop.state = {'last_named_page': page}
    loop.artifacts = {'input_at': time.monotonic()}
    return loop


def test_a_battle_page_is_walked_at_the_shorter_spacing():
    assert _loop('BATTLE_HUD')._pause_between_steps(6.0) <= runner.BATTLE_INTERVAL + runner.READ_LEAD + 1e-6


def test_another_page_keeps_the_callers_spacing():
    assert _loop('MAP')._pause_between_steps(6.0) > runner.BATTLE_INTERVAL + runner.READ_LEAD


def test_the_spacing_never_exceeds_the_callers_interval():
    assert _loop('BATTLE_HUD')._pause_between_steps(0.5) <= 0.5 + runner.READ_LEAD + 1e-6


def test_the_battle_spacing_is_shorter_than_a_page_interval():
    assert runner.BATTLE_INTERVAL < runner.settings().interval


def _pressed(before, after, *, sent=True, last='SHOP'):
    loop = _loop(last)
    loop.artifacts.update(last_step_sent=sent, steps=[dict(page_before=before, page_after=after)])
    return loop._pause_between_steps(4.0)


def test_a_press_answered_by_another_page_is_not_spaced_by_the_whole_interval():
    # pi-20261201-112320: about 300 presses outside battles, each already answered by
    # the settle read two seconds later, each followed by 2.2 s of sleep.
    assert _pressed('GIFT_GET', 'SHOP') <= runner.LANDED_INTERVAL + runner.READ_LEAD + 1e-6
    assert _pressed('NODE_PANEL', 'PRE_BATTLE_TEAM') <= runner.LANDED_INTERVAL + runner.READ_LEAD + 1e-6


def test_a_press_that_left_the_page_or_an_unread_page_keeps_the_interval():
    # The same page name is the menu the interval protects from a second press, and a
    # page still loading has not answered anything yet.
    for after in ('SHOP', 'UNKNOWN', 'LOADING', None):
        assert _pressed('SHOP', after) > runner.LANDED_INTERVAL + runner.READ_LEAD, after
    # A step that pressed nothing has no answer to its press either.
    assert _pressed('GIFT_GET', 'SHOP', sent=False) > runner.LANDED_INTERVAL + runner.READ_LEAD
