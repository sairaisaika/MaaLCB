"""A step that did not land spends the recovery ladder before the run may end.

The live runs of 2026-10-15 stopped on one page shape after another -- a purchase
dialog whose badge the reader could not balance, a zoomed-in floor
(dist/MaaLimbus/evidence/runtime/pi-20261015-193010) whose nodes were off screen, a
skill check whose strip had not faded in yet. Each of those was a view, and a view
is moved by a gesture that presses nothing, so the runner no longer ends a run on
the first step that fails to land: it spends one rung of :data:`RECOVERY_LADDER`
per stop and ends the run only once that stop has spent the whole ladder.
"""
import json
import shutil
from pathlib import Path

import pytest

from maalimbus.mirror.runner import (MAP_ZOOM_OUT, RECOVERY_DRAG, RECOVERY_LADDER,
                              RECOVERY_PAN,
                              FakeDevice, FrameObserver, MirrorRunner, pinch_out)


class TouchController:
    """The controller surface a pinch needs, recording every vector it is sent."""

    def __init__(self):
        self.events = []

    def post_touch_down(self, x, y, contact):
        self.events.append(('down', int(x), int(y), int(contact)))
        return 'job'

    def post_touch_move(self, x, y, contact):
        self.events.append(('move', int(x), int(y), int(contact)))
        return 'job'

    def post_touch_up(self, contact):
        self.events.append(('up', int(contact)))
        return 'job'


def test_the_pinch_closes_two_fingers_towards_the_centre():
    """The first rung is a pinch-in, which is what the game reads as zooming out."""
    controller = TouchController()
    pinch_out(controller, lambda job, timeout=None: None)
    centre, radius = MAP_ZOOM_OUT['centre'], MAP_ZOOM_OUT['radius']
    down = [event for event in controller.events if event[0] == 'down']
    moves = [event for event in controller.events if event[0] == 'move']
    up = [event for event in controller.events if event[0] == 'up']
    assert down == [('down', centre[0] - radius, centre[1], 0),
                    ('down', centre[0] + radius, centre[1], 1)]
    assert up == [('up', 0), ('up', 1)]
    assert len(moves) == 24 and [event[3] for event in moves[:2]] == [0, 1]
    spans = []
    for index in range(0, len(moves), 2):
        left = centre[0] - moves[index][1]
        right = moves[index + 1][1] - centre[0]
        assert left == right and left > 0, 'the fingers stay opposite each other'
        spans.append(left)
    assert spans == sorted(spans, reverse=True), 'the fingers only ever move inwards'
    assert spans[-1] == int(radius * MAP_ZOOM_OUT['factor'])


def test_a_controller_that_cannot_simulate_two_fingers_refuses_instead_of_clicking():
    class Tapper:
        def post_click(self, x, y):  # pragma: no cover - must never be reached
            raise AssertionError('a pinch must never fall back to a click')

    with pytest.raises(NotImplementedError):
        pinch_out(Tapper(), lambda job, timeout=None: None)


def test_every_rung_moves_the_view_and_none_of_them_presses_a_control(tmp_path):
    """The whole ladder is viewport-only, which is why it is safe on any page."""
    device = FakeDevice()
    runner = MirrorRunner(device, settings={'rounds': 1, 'interval': 0},
                          directory=tmp_path / 'output')
    for name, _ in RECOVERY_LADDER:
        runner._recovery_gesture(name)
    assert device.clicks == [], 'a recovery never presses a game control'
    assert device.pinches == [(tuple(MAP_ZOOM_OUT['centre']), MAP_ZOOM_OUT['radius'],
                               MAP_ZOOM_OUT['factor'], MAP_ZOOM_OUT['seconds'])]
    # Expected in the ladder's own order: the rungs are named, so a reorder of the ladder
    # (D62 put the weak rung behind the strong ones) has to show up here instead of being
    # absorbed by a hard-coded list.
    gestures = {
        'drag_down': (RECOVERY_DRAG[0], RECOVERY_DRAG[1],
                      RECOVERY_DRAG[2], RECOVERY_DRAG[3], 400),
        'drag_up': (RECOVERY_DRAG[2], RECOVERY_DRAG[3],
                    RECOVERY_DRAG[0], RECOVERY_DRAG[1], 400),
        'pan_left': (RECOVERY_PAN[0], RECOVERY_PAN[1],
                     RECOVERY_PAN[2], RECOVERY_PAN[3], 400),
        'pan_right': (RECOVERY_PAN[2], RECOVERY_PAN[3],
                      RECOVERY_PAN[0], RECOVERY_PAN[1], 400),
    }
    expected = [gestures[name] for name, _ in RECOVERY_LADDER if name in gestures]
    assert device.swipes == expected, (
        'both axes, because a floor is wider than the viewport as well as taller')


# 这几条用例原本每条 10-26 s：循环里的 settle 等待与看门狗休眠都是真实时间。
# 把 sleep 变成 no-op 只去掉墙钟等待，不改变任何判据。
