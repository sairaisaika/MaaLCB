"""Bring the map into view: zoom out, drag, and look again."""
from __future__ import annotations

import time

from ..device.native_gestures import map_pinch
from ..mirror_map import map_dispatch, map_vision
from .frames import frame_for
from .map_nodes import party_point

MAP_ZOOM_OUT = {'centre': (960, 540), 'radius': 320, 'factor': 0.55, 'seconds': 0.9}
"""The calibrated map pinch-out, in the 1920x1080 recognition space.

``tools/probes/map_zoom.py`` proved this gesture on the live game and the runner sends the
same vector; the tool's one-off nonce is not needed here, because the runner is
already the authorized driver of the run it is pinching for.
"""
RECOVERY_DRAG = (960, 380, 960, 760)
"""The vertical drag a recovery gesture uses, in the same 1920x1080 space."""
RECOVERY_PAN = (620, 540, 1300, 540)
"""The horizontal pan a recovery gesture uses, in the same 1920x1080 space.

A Mirror Dungeon floor is wider than the viewport: dragging it changed 29272 px on
the live client of 2026-10-22 (``build/t100-swipe-700.png`` versus ``build/t100-s0.png``)
and carried nodes into view that no earlier frame had contained, while the party
stayed where it was.  ``RECOVERY_LADDER`` had drags in one axis only, so a floor whose
last two steps sat off screen looked exactly like a floor with nowhere to go --
which is the shape every stop of that session took.
"""


def centre_plan(party, size, *, tolerance=8):
    """How far, and which way, to drag the map so the party sits at the centre.

    The operator asked for a centred view so the lattice stops moving between frames
    (m17926: the party stood right of centre and the boss room ran off the edge).  A
    drag moves the *content* with the finger, so a party left of centre needs the
    content pushed right, which is a finger travelling right.  The answer is therefore
    the offset itself, and it is empty once the party is within ``tolerance`` pixels:
    the caller loops on this until it returns None instead of counting drags.
    """
    if not party or not size:
        return None
    # Only the horizontal axis matters: the operator asked for "centred, height
    # irrelevant" (m17983) because the lattice is judged by which line the party stands
    # on, and dragging vertically only risks moving it off that line.
    dx = int(round(size[0] / 2.0 - float(party[0])))
    if abs(dx) <= tolerance:
        return None
    return dx, 0


def normalise_view(measure, zoom, drag, *, tolerance=8, rounds=4, zooms=3):
    """Zoom out once, then drag until the party is centred -- on measurements, not counts.

    ``measure()`` returns ``(party, size)`` for the current frame, ``zoom()`` pinches out
    once and ``drag(dx, dy)`` moves the content by that offset.  The loop ends when
    ``centre_plan`` has nothing left to ask for or after ``rounds`` drags, and the answer
    says which happened, because "the view is centred" and "we stopped asking" are
    different facts (the operator's screenshots showed the second one mistaken for the
    first).
    """
    party, size = measure()
    # Zooming out is not free: the party marker is small, and a full pinch can make it
    # unreadable (measured 2026-10-25: `party_point` answered [1458,221] before the pinch
    # and None after it, so the drag loop never ran).  The zoom is therefore a *search*
    # that is bounded by the party still being readable -- the smallest zoom that keeps the
    # party is the one to use, and if none does, the view is left exactly as it was.
    zoomed = 0
    for attempt in range(max(1, int(zooms))):
        try:
            zoom((zoomed, attempt))
        except TypeError:
            # A callable that takes no trial is still a zoom; only the search needs the hint.
            zoom()
        party, size = measure()
        if party and size:
            zoomed = attempt + 1
            break
    else:
        return {'zoomed': False, 'dragged': 0, 'centred': None, 'party': None,
                'steps': [], 'scale_lost_party': True}
    steps = []
    dragged = 0
    band = (0.22, 0.88)
    for _ in range(max(0, int(rounds))):
        if not party or not size:
            break
        width, height = float(size[0]), float(size[1])
        # Maa swipe endpoints move the content with the finger. The old loop
        # inverted both axes and moved vertically even inside the safe band.
        horizontal = centre_plan(party, size, tolerance=tolerance)
        dx = horizontal[0] if horizontal else 0
        dy = 0
        if float(party[1]) < band[0]*height:
            dy = round(band[0]*height-float(party[1]))
        elif float(party[1]) > band[1]*height:
            dy = round(band[1]*height-float(party[1]))
        dx = max(-round(width/5), min(round(width/5), dx))
        dy = max(-round(height/6), min(round(height/6), dy))
        if not dx and not dy:
            break
        previous = tuple(party)
        drag(dx, dy)
        party, size = measure()
        dragged += 1
        if not party:
            break
        steps.append(party)
        if max(abs(float(party[i])-float(previous[i])) for i in (0,1)) <= tolerance:
            break
    centred = centre_plan(party, size, tolerance=tolerance) is None if party and size else None
    return {'zoomed': True, 'dragged': dragged, 'centred': centred,
            'party': list(party) if party else None, 'steps': steps}


def pinch_out(controller, wait, *, centre=MAP_ZOOM_OUT['centre'],
              radius=MAP_ZOOM_OUT['radius'], factor=MAP_ZOOM_OUT['factor'],
              seconds=MAP_ZOOM_OUT['seconds'], steps=12, guard=None):
    """Close two simulated fingers towards each other until the view zooms out.

    Nothing is clicked: the emulator sees two touch points (ids 0 and 1) go down at
    ``centre`` +/- ``radius`` and walk in to +/- ``radius * factor``, which is what
    the game reads as "zoom out". A controller without touch simulation raises
    :class:`NotImplementedError` instead of falling back to a click on the map.
    """
    if getattr(controller, 'post_touch_down', None) is None or getattr(controller, 'post_touch_move', None) is None:
        raise NotImplementedError('this controller cannot simulate two fingers')
    cx, cy = (int(value) for value in centre)
    reach = max(1, int(radius))
    target = max(1, int(reach * float(factor)))
    steps = max(1, int(steps))
    if guard is not None:
        guard('pinch')
    wait(controller.post_touch_down(cx - reach, cy, 0), timeout=10)
    wait(controller.post_touch_down(cx + reach, cy, 1), timeout=10)
    for index in range(1, steps + 1):
        offset = reach - (reach - target) * index / steps
        wait(controller.post_touch_move(int(cx - offset), cy, 0), timeout=10)
        wait(controller.post_touch_move(int(cx + offset), cy, 1), timeout=10)
        time.sleep(float(seconds) / steps)
    wait(controller.post_touch_up(0), timeout=10)
    wait(controller.post_touch_up(1), timeout=10)


class ViewHands:
    """What one normalisation of the map view may do: measure, zoom out, drag, look again."""
    def __init__(self, runner, device, record, picture):
        self.runner, self.device, self.picture = runner, device, picture
        self.current = record          # the newest reading; None when a look failed
        self.moved = False             # whether any gesture reached the game

    def refresh(self, phase):
        self.current=None
        try:
            observed=self.runner._observe(phase=phase)
            if isinstance(observed,dict):self.current=observed
        except Exception as error:
            self.runner.note('view_successor_read_failed',phase=phase,
                      error=type(error).__name__,input_sent=False)

    def intent(self, kind):
        self.runner.note('map_view_intent',kind=kind,frame=self.current.get('frame'),
                  image_sha256=self.current.get('image_sha256'),input_sent=False)
        self.runner.artifacts['last_step_sent']=True

    def measure(self):
        # The party can be read two ways: this process's `party_point` on the newest
        # stored frame, or the `map_party` the observation node already wrote into the
        # record this step is holding.  Measured 2026-10-25: the main process answered
        # None on every live frame while the record carried `[1458,221]`, and the
        # normalisation gave up (`steps:0`) with a reading in hand.  Either answer is a
        # measurement; having neither still means "do not drag".
        if not self.current or not map_dispatch.is_map(self.current.get('scene')):
            return (None,None)
        image, name = frame_for(self.runner.directory, self.current)
        if image is None:
            self.refresh('view_normalise')
            if not self.current or not map_dispatch.is_map(self.current.get('scene')):
                return (None,None)
            image,name=frame_for(self.runner.directory,self.current)
        if image is None:
            return (None, None)
        party = party_point(image)
        if party is None:
            candidate = self.current.get('map_party')
            # The record's reading earns the same band check: measured 2026-10-25, the
            # fallback handed the normalisation the very HUD point `party_point` had
            # just refused, so the drag loop ran on chrome again.
            if candidate and map_vision._on_the_board(candidate, image):
                party = candidate
        size = tuple(self.current.get('size') or (image.shape[1], image.shape[0]))
        return (party, size)

    def zoom(self, trial=None):
        if not self.current or not map_dispatch.is_map(self.current.get('scene')):return
        self.intent('zoom')
        # Use the sole device input owner, including its capacity admission
        # and callback task route. Changing interpolation step count never
        # changed the old pinch's endpoints; keep that calibrated geometry.
        centre,radius=map_pinch(self.current.get('size') or (self.picture.shape[1],self.picture.shape[0]))
        self.device.pinch(centre,radius,
                     MAP_ZOOM_OUT['factor'], MAP_ZOOM_OUT['seconds'])
        self.moved=True
        self.refresh('view_zoom')

    def drag(self, dx, dy):
        if not self.current or not map_dispatch.is_map(self.current.get('scene')):return
        width, height = self.measure()[1] or (1920, 1080)
        if not self.current or not map_dispatch.is_map(self.current.get('scene')):return
        self.intent('drag')
        self.device.swipe(width // 2, height // 2,
                     width // 2 + int(dx), height // 2 + int(dy), 350)
        self.moved=True
        # Observe *after* the gesture: frames are only written when the loop observes,
        # so without this the next self.measure() reads the picture from before the drag and
        # the displacement is always zero -- which is exactly the self-contradicting
        # `dragged:1 / steps:0` pair measured on 2026-10-25.
        self.refresh('view_drag')
