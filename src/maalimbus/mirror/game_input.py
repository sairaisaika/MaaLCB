"""Presses and swipes: the one way an input reaches the game, and what may go wrong on it."""
from __future__ import annotations

import os
import time
from typing import Protocol, runtime_checkable

from ..device.native_gestures import INPUT_SETTLES_MS, pinch_node
from ..common.jobs import call_with_a_deadline, wait_job, wait_task
from .map_view import pinch_out

@runtime_checkable
class Device(Protocol):
    """One screen and one touch surface, whatever is behind them.

    ``screencap`` returns a BGR image already in the 1920x1080 recognition space;
    ``click``/``swipe`` take that same space. The one rule the loop relies on is
    that a sent input has *landed* by the time the call returns -- both Maa and the
    ADB path wait the job out before returning.
    """

    def screencap(self):
        """The fresh frame, BGR, in the 1920x1080 recognition space."""

    def click(self, x: int, y: int) -> None:
        """Tap one point."""

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int) -> None:
        """Drag one point to another over ``duration_ms``."""

    def key(self, code: int) -> None:
        """Press one key by Maa keycode; optional, may raise NotImplementedError."""

    def pinch(self, centre, radius, factor, seconds=0.9) -> None:
        """Close two simulated fingers towards each other; taps nothing."""


_TARGET_LONG_SIDE = int(os.environ.get('MAALIMBUS_TARGET_LONG_SIDE', 1920))
ONE_READ_SECONDS = 30.0
# A read taken right after a viewport gesture may not spend the whole window: on a
# static page an eight-second silence is the device, not the page.  Measured on
# packaged-mirror-20261024-220736: three `window_recovery` rows held 100.7 s of its
# 251.5 attributed seconds, each one gesture followed by a read that waited out the
# full thirty-second window (D167).
RECOVERED_READ_SECONDS = 8.0
RECOVERED_READ_WINDOW = 20.0
RE_SETTLE_LIMIT_S = ONE_READ_SECONDS   # the settle round's own name for the same rule
"""One page read may not outlive this, whoever asked for it.

Measured live on MuMu (``evidence/runtime/map-live-20261023-175057``, read-only,
``input_sent: false``): reading one 1920x1080 frame through ``WindowMapObserve`` took
0.38-1.02 s per frame, p50 1.00 s, 20 frames in 18.4 s.  30 s is a 30x margin over
that measured p50 and still two orders of magnitude below the 420 s budget it protects.
"""


def _ceiling(deadline, limit, clock):
    """The moment one native call has to be over by: its own window or the caller's.

    One formula for both doors, because the arithmetic drifting between two copies is
    the same class of defect as a rule written twice: ``bounded_read`` protects a page
    read, ``bounded_action`` protects a node action, and neither may extend a window
    its caller already closed.
    """
    own = clock() + float(limit)
    return own if deadline is None else min(float(deadline), own)


def bounded_read(deadline, *, limit=None, clock=time.monotonic):
    """The moment one read has to be over by: the caller's window or the read's own.

    The bound lives here, not at each call site, because the same defect came back
    twice from a site that had been forgotten.  ``7b91b6e`` bounded the settle helper
    and left the inline settle read unbounded, so five runs on 2026-10-23 15:33-16:32
    sat 380 s inside one screenshot and wrote nothing.  ``dea7028`` then bounded
    ``MirrorRunner._observe`` -- the *runner's* door -- while ``MaaObserver.observe``,
    the door ``tools/lux_task.py``, ``tools/reward_task.py`` and the window layer use,
    stayed open.  A read that overruns must fail as a read inside the step that asked
    for it, and that is only true if the clamp sits on the one door every caller
    passes rather than on the callers that remembered.

    The caller's tighter window still wins: this is a ceiling, never an extension.
    """
    limit = ONE_READ_SECONDS if limit is None else float(limit)
    return _ceiling(deadline, limit, clock)


ONE_ACTION_SECONDS = 60.0
"""One pipeline node action may not outlive this, whoever asked for it.

This one is a policy ceiling, not a measurement, and the record says so instead of
implying a measurement: of the 142 retained runs, exactly one ``window_intent``
carries a ``node`` (the only plan that uses one is DRIVE's
``mirror_menu_recognition_owns_the_click_box``), and that row's ISO timestamp cannot
be turned into a duration.  So the number comes from its shape -- an action node is a
click or a short execute -- plus the loop's own ``DEEP_STEP_SECONDS`` (60 s) and the
420 s budget it protects.  The in-flight record added beside it is what will produce
the distribution the next revision of this number needs.
"""


class ActionNodeFailed(RuntimeError):
    """An action node came back and reported failure, so the task is gone (D72).

    Maa torn down the task when the node failed, and the controller behind it stopped
    accepting input while screenshots still answered: measured live twice on 2026-10-23
    (packaged-mirror-20261023-221109 x=966 y=591 and -223237 x=958 y=595), where the next
    click reached the framework as `controller not found [controller_id=]` and the run then
    sat until its budget killed it.  A failed action is therefore an ending: no input may
    follow a task that is gone.
    """

    reason = 'an_action_node_failed_and_the_task_was_torn_down'


class ActionNeverReturned(RuntimeError):
    """A node action did not come back inside its window.

    Raised instead of returning a verdict-shaped dict, because the loop's ending path
    reads ``error.reason``: a wedged action must become a named ending
    (``the_action_node_did_not_finish_inside_its_window``) rather than a step that
    silently spends the budget, which is how five runs on 2026-10-23 died inside a
    read before ``dea7028`` and ``92be12e`` put a bound on the read door.
    """

    reason = 'the_action_node_did_not_finish_inside_its_window'


class ReadNeverReturned(RuntimeError):
    """A page read did not come back inside its window.

    A read that fails is *not* a verdict about the page: it is the same thing as a
    frame the recogniser could not name, which this loop already models as ``UNKNOWN``
    and already spends a bounded budget on.  Before D59 a failed read unwound the whole
    step, so one 30 s emulator hiccup forfeited the rest of a 420 s run -- the bound
    ``dea7028`` added turned a hang into a *stop*, which is the other half of the same
    defect (16 of 51 silent retained runs ended on ``window_no_progress`` with their
    last event a settle read).  Raising a named error lets the settle loop treat it as
    an unproductive round and lets the loop retry the step a bounded number of times
    before it names the ending.
    """

    reason = 'the_page_read_did_not_come_back_inside_its_window'


class ObservationCallbackFailed(RuntimeError):
    """A latched native callback failure is a cause, not an unread game page."""
    reason='native_observation_callback_failed'

    def __init__(self,failure):
        self.failure={k:failure.get(k) for k in ('callback','node','error_type','error')}
        super().__init__(f"{self.failure['error_type']}: {self.failure['error']}")


def bounded_action(deadline, *, limit=None, clock=time.monotonic):
    """The moment one node action has to be over by: the caller's window or its own.

    The read door got its bound in ``dea7028``/``92be12e``; this is the same rule for
    the action door, which stayed on the run-wide deadline: ``MirrorRunner.step``
    passed ``run_node(tasker, plan['node'], self.deadline)``, so one wedged action
    could sit inside the budget exactly like the read that motivated D37 -- and no
    watchdog could name it, because only reads stamped ``artifacts['reading']``.
    """
    limit = ONE_ACTION_SECONDS if limit is None else float(limit)
    return _ceiling(deadline, limit, clock)


EMPTY_BINDINGS = ('', None)
#: D84: a task that finished -- successfully or not -- takes the controller route with it.
#: Live `packaged-mirror-20261024-014706`: the entry task ended *successfully* on MAP at
#: 05:49:20 (D83), and the click the loop sent at 05:49:27 was answered
#: `controller not found [controller_id=]` and then blocked inside the native call until the
#: harness killed the wrapper.  No task, no route: the door asks the framework, not the id.
INPUT_NEEDS_A_TASK = 'the_input_door_needs_a_task_that_owns_the_controller'
ROUTE_LOST = 'the_controller_route_was_lost_and_rebinding_did_not_help'
# One input request may take this long before it is abandoned.
INPUT_CALL_SECONDS = 10.0
ABANDONED_INPUT = 'the_input_request_was_never_answered'
INPUT_DISPATCH_UNCERTAIN = 'native_input_completion_unproven'
PIPELINE_INPUT_NODES = {'click': 'MirrorPointClick', 'swipe': 'MirrorPointSwipe',
                        'pinch': 'MirrorPointPinch'}
'''The two shapes an input can take when a task has to carry it.

D87: `post_connection` cannot rebuild a route whose controller id is empty -- live
`packaged-mirror-20261024-025135` shows MaaFW answering
`handle_controller_post_connection controller not found [req.controller_id=""]` -- while a
*task* still runs happily with the same empty id.  So the repair is not to ask for the
route back; it is to send the input the way every successful input of the session went:
through a task.
'''
PIPELINE_INPUT_WINDOW = 10.0
'''How long a task carrying one input may take.  It clicks once, so this bounds the
framework's own overhead, not the game.'''


class RouteLost(RuntimeError):
    """The framework refused an input and one rebind did not bring the route back.

    D85: a *rejected* input is the only reliable signal that the controller route is
    gone -- a screenshot answers happily with `controller.id` unset, so no local
    predicate can predict it.  The loop ends with this name instead of posting into a
    pointer the framework has already dropped.
    """

    reason = ROUTE_LOST


class InputDispatchUncertain(RouteLost):
    """An input was attempted; neither a retry grant nor a game verdict."""

    reason = INPUT_DISPATCH_UNCERTAIN
    input_sent = True
    dispatch_status = 'uncertain'


def point_override(entry, payload, *, post_delay=INPUT_SETTLES_MS):
    """The one-node pipeline that sends exactly this input (D87).

    `Recognition: DirectHit` matches without reading the screen, so the task does one
    thing -- the input -- and ends.  Boxes are one pixel wide because MaaFW wants a box
    and a click takes its centre.
    """
    kind = payload[0]
    if kind == 'pinch':
        _, cx, cy, radius, factor, seconds = payload
        return pinch_node((cx, cy), radius, factor, seconds, post_delay=post_delay)
    if kind == 'swipe':
        _, x1, y1, x2, y2, duration_ms = payload
        return {'recognition': 'DirectHit', 'action': 'Swipe',
                'begin': [int(x1), int(y1), 1, 1], 'end': [int(x2), int(y2), 1, 1],
                'duration': int(duration_ms), 'next': [],
                'pre_delay': 0, 'post_delay': int(post_delay)}
    _, x, y = payload
    return {'recognition': 'DirectHit', 'action': 'Click',
            'target': [int(x), int(y), 1, 1],
            'next': [], 'pre_delay': 0, 'post_delay': int(post_delay)}


def binding_is_empty(controller):
    """Whether this binding cannot route input at all.

    MaaFW answers `controller not found [controller_id=]` and the tap never reaches the
    game while screenshots keep working -- measured live on 2026-10-23 in
    packaged-mirror-20261023-153338 (x=963 y=593) and again in
    packaged-mirror-20261023-221109 (x=966 y=591), where the guard let the click through
    because the id was `None` and only `''` was checked (D71).

    A controller *without* the attribute is a stand-in that cannot answer the question, so
    it is let through rather than accused (`tests/test_runner.py`'s device stub has no
    `id`). One predicate, because every input door has to give the same answer.
    """
    return getattr(controller, 'id', 'present') in EMPTY_BINDINGS


class MaaDevice:
    """A :class:`Device` over a MaaFramework controller.

    ``controller`` is ``context.tasker.controller`` in an agent custom action, so
    this never builds a controller of its own and never needs one: the loop's input
    goes out through the task the agent already owns. Every call posts its job,
    waits it out under a deadline and only then returns. Completion of a native
    request is not proof that the game accepted the action: the domain successor
    judge owns that verdict. The Mirror Agent wires pre-input evidence admission
    through ``before_input``; standalone callers migrate separately.
    """

    def __init__(self, controller, *, wait=None, target_long_side=None, deadline=None, tasker=None,
                 before_input=None):
        self.controller = controller
        self.tasker = tasker
        self.before_input = before_input
        self.ended = None
        # Why this device may not post input any more even though the handle looks
        # alive: the task that owned the controller was torn down (D82).
        self.binding_lost = None
        self.rebinds = 0
        self.pipeline_inputs = 0
        self.last_input_error = None
        self.input_attempts = 0
        self.dispatch_uncertain = False
        self.frame_size = None
        self.wait = wait
        self.deadline = deadline
        # None means "the configured default"; 0 means "ask the controller for nothing".
        self.target_long_side = _TARGET_LONG_SIDE if target_long_side is None else target_long_side
        if self.target_long_side:
            controller.set_screenshot_target_long_side(int(self.target_long_side))

    def _limit(self, timeout):
        end = time.monotonic() + timeout
        if self.deadline is not None:
            end = min(end, self.deadline)
        return end

    def _wait(self, job, timeout=10):
        limit = self._limit(timeout)
        if self.wait is not None:
            return self.wait(job, timeout=timeout, deadline=limit)
        return wait_job(job, timeout=timeout, deadline=limit)

    def screencap(self):
        """Post a screencap, wait it out and return the cached BGR frame."""
        self._wait(self.controller.post_screencap())
        image = self.controller.cached_image
        try:
            height, width = image.shape[:2]
            self.frame_size = (int(width), int(height))
        except Exception:
            pass
        return image

    def end_session(self, reason):
        """Name why this device may never post input again.

        Maa tears a task down when one of its pipeline nodes fails, and the
        controller behind it is freed with the task.  A click posted afterwards
        reads through a released pointer, which is a native access violation the
        interpreter cannot catch, so the death has to be recorded here first.
        """
        if self.ended is None:
            self.ended = str(reason)

    def _refuse_if_ended(self, what):
        if getattr(self,'dispatch_uncertain',False):
            raise InputDispatchUncertain('Previous input remains unconfirmed; no further '+what)
        if self.ended is not None:
            raise RuntimeError('the session ended (%s); refusing to post a %s'
                               % (self.ended, what))

    def note_binding_lost(self, reason):
        """Record that the controller behind this device may not route input again.

        Reads stay allowed: the framework runs a screenshot node through the tasker,
        and that kept answering after the tear-down in the live run that motivated
        this.  Input is what got stuck, so input is what this closes.
        """
        if self.binding_lost is None:
            self.binding_lost = str(reason)

    def _refuse_binding_lost(self, what, *, direct=False):
        """Refuse an input that would go through the released controller handle.

        A device with a Tasker sends every click and swipe as a one-node task
        (`_send` -> `send_through_a_task`, D87), never through the controller handle a
        torn-down task released, so for it the binding being gone changes nothing.
        Live pi-20261129-015312: `MirrorDrive` failed after the screen had moved, the
        page reached the entry, and the next click was refused and ended the run. A
        device without a Tasker, and any input that is always direct (a key), still
        refuses.
        """
        if self.binding_lost is not None and (direct or getattr(self, 'tasker', None) is None):
            raise RuntimeError('%s; refusing to post a %s'
                               % (self.binding_lost, what))

    def binding_is_empty(self):
        return binding_is_empty(self.controller)

    def _refuse_empty_binding(self, what):
        if self.binding_is_empty():
            raise RuntimeError('the_controller_binding_is_empty')

    def send_through_a_task(self, what, payload):
        """Send one input as a task, which is the route this session always used.

        Live `packaged-mirror-20261024-025135`: after the loop's own entry task ended,
        every controller request answered `controller not found [controller_id=""]` --
        including `post_connection`, whose job never came back, so the repair D86 added
        blocked instead of helping.  A *task* keeps working with the same empty id (the
        reads two seconds earlier did), and a task can click, so the input goes out the
        way the reads already do: `post_task` with a pipeline override that defines a
        one-node task for this point.
        """
        if getattr(self,'dispatch_uncertain',False):
            raise InputDispatchUncertain('Previous input remains unconfirmed; no new task input')
        tasker = getattr(self, 'tasker', None)
        entry = PIPELINE_INPUT_NODES.get(payload[0] if payload else None)
        if tasker is None or entry is None:
            raise RouteLost('%s; nothing can carry it' % what)
        override = point_override(entry, payload)
        deadline = self._limit(PIPELINE_INPUT_WINDOW)
        if deadline <= time.monotonic():
            raise TimeoutError('Input deadline expired before dispatch')
        self.input_attempts = getattr(self, 'input_attempts', 0) + 1
        try:
            job = tasker.post_task(entry, {entry: override})
        except (RuntimeError, TypeError, ValueError, OSError) as error:
            raise self._uncertain(what,str(error)) from error
        try:
            verdict = wait_task(tasker, job, deadline=deadline)
        except (RuntimeError,OSError) as error:
            raise self._uncertain(what,str(error)) from error
        if not verdict.get('task_succeeded'):
            raise self._uncertain(what,'the task carrying it reported '+str(
                verdict.get('error') or verdict.get('verdict')))
        self.pipeline_inputs += 1
        self.route_suspect = False
        return verdict

    route_suspect = False

    def _uncertain(self,what,detail):
        """Latch uncertainty at the input owner; reading cannot unlock replay."""
        self.dispatch_uncertain=True
        self.route_suspect=True
        self.last_input_error=detail
        return InputDispatchUncertain('%s; %s' % (what,detail))

    def mark_action_ended(self):
        """Retain the legacy completion hint without changing dispatch ownership.

        A Tasker-backed device uses its existing native carrier both before and
        after this mark. No new controller, connection post or uncertain replay
        is purchased by a task ending.
        """
        self.route_suspect = True

    def _send(self, what, post, payload, timeout=10):
        """Post through the declared owner, with direct posts for local bindings.

        A supplied Tasker owns dispatch, including a healthy local binding;
        AgentTasker carries the same request through its Context. Select that
        owner before posting. Standalone controllers have one direct attempt;
        an unanswered request cannot be replayed through a second route.
        """
        if getattr(self,'dispatch_uncertain',False):
            raise InputDispatchUncertain('Previous input remains unconfirmed; no new dispatch')
        admit = getattr(self, 'before_input', None)
        if admit is not None:
            admit(what, payload)
        if payload and (getattr(self, 'tasker', None) is not None or getattr(self, 'route_suspect', False)
                        or self.binding_is_empty()):
            return self.send_through_a_task(what, payload)
        budget=min(float(timeout), INPUT_CALL_SECONDS)
        if getattr(self,'deadline',None) is not None:
            budget=min(budget,max(0,self.deadline-time.monotonic()))
        if budget<=0:raise TimeoutError('Input deadline expired before dispatch')
        self.input_attempts = getattr(self, 'input_attempts', 0) + 1
        answered = call_with_a_deadline(post, timeout=budget)
        if not answered['answered']:
            # The request went out and nothing came back (live 20261024-032301: 740 s of
            # silence inside `post_click`). The daemon can still execute late;
            # never submit the same payload again based on missing acknowledgement.
            self.inputs_abandoned = getattr(self, 'inputs_abandoned', 0) + 1
            self.route_suspect = True
            self.last_input_error = ABANDONED_INPUT
            raise self._uncertain(what,ABANDONED_INPUT)
        if answered['error'] is not None:
            error = answered['error']
            if not isinstance(error,Exception) or isinstance(error,AssertionError):
                raise error
            self.last_input_error = str(error)[:200]
            if 'controller not found' in str(error).lower():
                # Explicit native rejection precedes execution. This is not a
                # timeout or a generic controller exception.
                return self.send_through_a_task(what, payload)
            raise self._uncertain(what,str(error)) from error
        self.last_input_error = None
        try:
            return self._wait(answered['value'], timeout=timeout)
        except (TimeoutError,RuntimeError) as error:
            raise self._uncertain(what,str(error)) from error

    def click(self, x, y):
        self._refuse_if_ended('click')
        self._refuse_binding_lost('click')
        # MaaFramework 5.12.2 ControllerAgent.preproc_touch_point converts
        # screenshot coordinates to raw controller coordinates for both routes.
        # A manual wm-size conversion here would scale the point twice.
        self._send('click', lambda: self.controller.post_click(int(x), int(y)),
                   ('click', int(x), int(y)))

    def swipe(self, x1, y1, x2, y2, duration_ms):
        self._refuse_if_ended('swipe')
        self._refuse_binding_lost('swipe')
        self._send('swipe', lambda: self.controller.post_swipe(
            int(x1), int(y1), int(x2), int(y2), int(duration_ms)),
            ('swipe', int(x1), int(y1), int(x2), int(y2), int(duration_ms)), timeout=15)

    def key(self, code):
        self._refuse_if_ended('key')
        self._refuse_binding_lost('key', direct=True)
        self._refuse_empty_binding('key')
        post = getattr(self.controller, 'post_key', None)
        if post is None:
            raise NotImplementedError('this controller has no key input')
        admit = getattr(self, 'before_input', None)
        if admit is not None:
            admit('key', ('key', int(code)))
        self._wait(post(int(code)))

    def pinch(self, centre, radius, factor, seconds=0.9):
        """Pinch the view out with the calibrated two-finger vector.

        The runner reaches for this when the map refuses to move: the same gesture
        ``tools/probes/map_zoom.py`` sent when it was calibrated on the live game.
        """
        self._touch_door('pinch')
        admit = getattr(self, 'before_input', None)
        if admit is not None:
            admit('pinch', ('pinch', *centre, radius, factor, seconds))
        if getattr(self, 'tasker', None) is not None:
            # Agent controller proxies can read through the task while their
            # reverse touch ID is empty. MultiSwipe is the native two-contact
            # action, carried through the same task context as working clicks.
            return self.send_through_a_task('pinch', ('pinch', *centre, radius, factor, seconds))
        self._refuse_empty_binding('pinch')
        pinch_out(self.controller, self._wait, centre=centre, radius=radius,
                  factor=factor, seconds=seconds, guard=self._touch_door)

    def _touch_door(self, what):
        """The same two refusals every other input door makes (D164).

        A pinch posts two fingers straight to the controller, so without this the
        gesture was the one input that could be sent to a controller that had
        already ended or lost its route: the framework answered
        ``controller not found`` for each touch and the loop counted the gesture
        as sent.
        """
        self._refuse_if_ended(what)
        self._refuse_binding_lost(what)


class LocalDevice:
    """A :class:`Device` over the ADB controller the CLI already built.

    ``tools/probes/window_step.py`` uses this, so its input goes through the same
    ``post_click``/``post_swipe`` calls it always has. It also answers
    ``foreground()``, which the window's summary reports and a Maa task's
    controller cannot.
    """

    def __init__(self, controller, *, device=None, tasker=None, deadline=None,
                 wait=None, target_long_side=1920):
        self.controller = controller
        self.device = device
        self.tasker = tasker
        self.wait = wait
        self.deadline = deadline
        self.target_long_side = target_long_side
        if target_long_side:
            controller.set_screenshot_target_long_side(int(target_long_side))

    def _limit(self, timeout):
        end = time.monotonic() + timeout
        if self.deadline is not None:
            end = min(end, self.deadline)
        return end

    def _wait(self, job, timeout=10):
        limit = self._limit(timeout)
        if self.wait is not None:
            return self.wait(job, timeout=timeout, deadline=limit)
        return wait_job(job, timeout=timeout, deadline=limit)

    def screencap(self):
        self._wait(self.controller.post_screencap())
        return self.controller.cached_image

    def click(self, x, y):
        self._wait(self.controller.post_click(int(x), int(y)))

    def swipe(self, x1, y1, x2, y2, duration_ms):
        self._wait(self.controller.post_swipe(int(x1), int(y1), int(x2), int(y2),
                                              int(duration_ms)), timeout=15)

    def key(self, code):
        post = getattr(self.controller, 'post_key', None)
        if post is None:
            raise NotImplementedError('this controller has no key input')
        self._wait(post(int(code)))

    def pinch(self, centre, radius, factor, seconds=0.9):
        """Pinch the view out with the calibrated two-finger vector.

        The runner reaches for this when the map refuses to move: the same gesture
        ``tools/probes/map_zoom.py`` sent when it was calibrated on the live game.
        """
        pinch_out(self.controller, self._wait, centre=centre, radius=radius,
                  factor=factor, seconds=seconds)

    def foreground(self):
        """The foreground window of the ADB device, or ``None`` when unknown."""
        if self.device is None:
            return None
        from ..device.adb_device import foreground_of
        return foreground_of(self.device)


def local_device(controller, device=None, tasker=None, *, deadline=None, wait=None,
                 target_long_side=None):
    """Build the ADB-side device the window has always driven.

    ``MAALIMBUS_TARGET_LONG_SIDE`` overrides the 1920 upscale for every run: the frame
    the loop reads and the pixels maafw clicks have to agree, and 1280 keeps the frame
    at the device's own size.  That is the one-variable experiment for whether a click
    is scaled back before it reaches the device (the live runs of 2026-10-22 sent
    clicks that changed not one pixel inside the target box).
    """
    return LocalDevice(controller, device=device, tasker=tasker, deadline=deadline,
                       wait=wait, target_long_side=target_long_side or _TARGET_LONG_SIDE)


class FakeDevice:
    """A :class:`Device` for tests: replays frames and remembers what was sent."""

    def __init__(self, frames=(), foreground=None):
        self.frames = list(frames)
        self.ended = None
        self.clicks = []
        self.swipes = []
        self.keys = []
        self.pinches = []
        self._foreground = foreground

    def push(self, frame):
        self.frames.append(frame)

    def screencap(self):
        return self.frames.pop(0) if self.frames else None

    def end_session(self, reason):
        """Model the real device's refusal: after this, no input is posted (D72)."""
        if self.ended is None:
            self.ended = str(reason)

    def _refuse_if_ended(self, what):
        if self.ended is not None:
            raise RuntimeError('the session ended (%s); refusing to post a %s'
                               % (self.ended, what))

    def click(self, x, y):
        self._refuse_if_ended('input')
        self.clicks.append((int(x), int(y)))

    def swipe(self, x1, y1, x2, y2, duration_ms):
        self._refuse_if_ended('input')
        self.swipes.append((int(x1), int(y1), int(x2), int(y2), int(duration_ms)))

    def key(self, code):
        self._refuse_if_ended('input')
        self.keys.append(int(code))

    def pinch(self, centre, radius, factor, seconds=0.9):
        self.pinches.append((tuple(int(value) for value in centre), int(radius),
                             float(factor), float(seconds)))

    def foreground(self):
        return self._foreground
