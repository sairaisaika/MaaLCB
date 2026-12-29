"""Look at the page once: a live look through Maa, or a stored picture in a test."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol, runtime_checkable

from ..common.jobs import wait_job, wait_task
from ..device.native_gestures import frame_coordinates
from .frames import events, frame_details, frame_sha, load_frame, store_frame
from .game_input import ObservationCallbackFailed, ReadNeverReturned, bounded_read
from .loop_limits import BATTLE_PAGES

@runtime_checkable
class Observer(Protocol):
    """Where a page comes from.

    A page is the record the window's journal has always written: ``scene``,
    ``size``, ``floor``/``pack``/``wave``/``turn``, ``start_box``,
    ``auto_assign_buttons`` and the OCR tokens. The loop never reads the game
    itself, so a replayed archived frame and a live Maa recognition are
    interchangeable.
    """

    directory: Path

    def observe(self, *, deadline=None) -> dict:
        """Read one fresh page."""


class FrameObserver:
    """A page from an already-recorded frame: the offline half of the loop.

    ``frames`` may be frame records (the JSON the journal writes), ``frame-NNNN``
    names, or ``.png``/``.json`` paths; each one is copied into ``directory``
    under its own or the next free frame name, so a test replays archived evidence
    and gets the same frames on disk that a live window would have written.
    """

    def __init__(self, directory, frames=(), *, index=0, settings=None):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.frames = list(frames)
        self.index = index
        self.settings = settings
        self.records = []

    def observe(self, *, deadline=None):
        if self.index >= len(self.frames):
            raise IndexError('FrameObserver has no frame left to observe')
        frame = self.frames[self.index]
        self.index += 1
        if isinstance(frame, (str, Path)):
            frame = load_frame(Path(frame), self.directory)
        else:
            frame = store_frame(self.directory, frame,
                                frame.get('image') if isinstance(frame, dict) else None)
        self.records.append(frame)
        return frame


class MaaObserver:
    """A page from Maa pipeline nodes, driven through an injected context.

    ``context`` is anything with the three things a page needs: ``tasker`` (the
    tasker whose pipeline nodes are run), ``run`` (a callable that runs one node by
    name), and ``journal`` (an object with ``record(name, **fields)`` -- the
    window's journal). ``tools/probes/window_step.py`` passes its own; an agent custom
    action passes the ones its context already has.
    """

    requires_frame_ref = True

    def __init__(self, context, directory=None, *, pipeline='WindowMapObserve',
                 battle_pipeline='WindowBattleObserve', read_tries=2,failure_provider=None,
                 identity_only=False):
        self.context = context
        self.directory = Path(directory if directory is not None
                              else getattr(context, 'directory', '.'))
        self.pipeline = pipeline
        self.battle_pipeline = battle_pipeline
        self.read_tries = read_tries
        self.failure_provider=failure_provider
        self.identity_only=identity_only
        # The picture this observer last read, for a reader that needs pixels and
        # cannot get them from the run directory (D132: packaged-mirror-20261024-155044
        # wrote frame-0001.json and no frame-0001.png).
        self.last_image = None

    def _check_callback(self):
        failure=self.failure_provider() if self.failure_provider is not None else None
        if failure:raise ObservationCallbackFailed(failure)

    @property
    def tasker(self):
        """The tasker whose pipeline nodes are run (a runner or a context has one)."""
        return getattr(self.context, 'tasker', None)

    def observe(self, *, deadline=None, battle_hint=None):
        """This frame's page, never the previous frame's event.

        A node whose own screencap fails records nothing and still returns a finished
        job, so a reader that only takes the newest event of its kind hands back the
        page from the *previous* frame. The packaged agent stopped a live run exactly
        that way: evidence/runtime/packaged-mirror-20261012-032032 has one
        ``map_observed`` in the whole run while the click it had sent was already on
        the board, and the deployment successor was then judged against the pre-click
        counter. A node that records nothing is re-run, and one that never records
        stops the run with that as the reason instead of a page it did not read.
        """
        self._check_callback()
        if battle_hint is None and not self.identity_only:
            # A hint chooses which *new* native read to try first. It supplies no
            # cached page, controls or input permission. A preflight in this same
            # recorder may already have named combat before the loop was created.
            import re
            prior=events(self.directory,'map_observed')[-1:]+events(self.directory,'battle_observed')[-1:]
            ranked=[]
            for row in prior:
                match=re.fullmatch(r'frame-(\d+)',Path(str(row.get('frame') or '')).stem)
                if match:ranked.append((int(match.group(1)),row))
            battle_hint=bool(ranked and max(ranked,key=lambda pair:pair[0])[1].get('scene') in BATTLE_PAGES)
        if battle_hint and not self.identity_only:
            # A battle page reads half its cost from the map node it does not need
            # (D159: `map_observed` 1.43 s per read, 54 of them in 180 s of a battle
            # run).  The battle node names the page on its own, so it is tried first
            # and the map node is only run when it records nothing.
            battle = events(self.directory, 'battle_observed')
            seen = len(battle)
            try:verdict=run_node(self.tasker, self.battle_pipeline, bounded_read(deadline))
            finally:self._check_callback()
            battle = events(self.directory, 'battle_observed')
            if len(battle) > seen and battle[-1].get('scene'):
                return dict(battle[-1], native_task_id=verdict.get('native_task_id'))
        recorded = events(self.directory, 'map_observed')
        before = len(recorded)
        for attempt in range(max(1, self.read_tries)):
            # One attempt is one read: the bound is taken per attempt, so a retry
            # costs at most one more `ONE_READ_SECONDS` instead of doubling the whole
            # call's window, and the whole call still cannot outlive two of them.
            try:verdict=run_node(self.tasker, self.pipeline, bounded_read(deadline))
            finally:self._check_callback()
            recorded = events(self.directory, 'map_observed')
            if len(recorded) > before:
                break
        if len(recorded) <= before:
            raise ReadNeverReturned('the observation node recorded no page for this frame')
        record = dict(recorded[-1], native_task_id=verdict.get('native_task_id'))
        named = record
        if record.get('scene') in BATTLE_PAGES and not self.identity_only:
            battle = events(self.directory, 'battle_observed')
            before_battle = len(battle)
            for attempt in range(max(1, self.read_tries)):
                try:verdict=run_node(self.tasker, self.battle_pipeline, bounded_read(deadline))
                finally:self._check_callback()
                battle = events(self.directory, 'battle_observed')
                if len(battle) > before_battle:
                    break
            if len(battle) <= before_battle:
                raise ReadNeverReturned('the battle observation node recorded no page for this frame')
            record = dict(battle[-1], native_task_id=verdict.get('native_task_id'))
            if (record.get('scene') == 'UNKNOWN'
                    and named.get('scene') in BATTLE_PAGES):
                # A caption this reader dropped is not a different page (D99), and the
                # battle node runs *after* the map node: letting an unreadable battle
                # frame demote a named board to UNKNOWN is what put a live run into 19
                # `window_transition_wait` rounds at `loop step 0` with 0 clicks
                # (evidence/runtime/packaged-mirror-20261024-084701). The board keeps
                # its name; whatever the battle reader did see travels beside it.
                record = dict(record, scene=named['scene'],
                              battle_scene=record.get('scene'),
                              battle_read='unreadable')
        return record


def _params(func):
    """The keyword names a callable accepts, so an older reader can be called as it is."""
    import inspect
    try:
        return set(inspect.signature(func).parameters)
    except (TypeError, ValueError):
        return set()


def observe(observer, deadline=None, *, battle_hint=False):
    """Read the live page once and return its journal record.

    The analyze event itself carries no frame hash, tokens or size, so they are
    attached here: the repeated-card guard, the "did the click move the screen"
    check, the guide-book carousel and the pre-battle team reader all need them.

    The native local reads are attached for the same reason. ``MaaObserver``
    answers with the semantic ``map_observed`` event, so a live pre-battle page
    reached :func:`team_state` without the ``deployment_availability`` record the
    frame the same step had just written carried: the run then read an 11-card
    capacity with no unavailable card, spent both re-reads, and stopped on
    ``Current deployment capacity requires independent unavailable-card proof``
    (evidence/runtime/window-20261012-202916/frame-0003.json holds the accepted
    proof, ``unavailable: [6]``). Replayed frames keep working: a frame record
    already carries its own local reads, and only a missing list is filled in.
    """
    window = bounded_read(deadline)
    if battle_hint and 'battle_hint' in _params(observer.observe):
        record = observer.observe(deadline=window, battle_hint=True)
    else:
        record = observer.observe(deadline=window)
    if getattr(observer,'requires_frame_ref',False):
        from ..evidence.native_evidence import observation_frame
        try:
            return observation_frame(observer.directory,record)[0]
        except (OSError,ValueError,TypeError,KeyError) as error:
            raise ReadNeverReturned('Native observation frame binding failed: '+str(error)) from error
    # Unnamed legacy replay remains an adapter, not verified native FrameRef.
    # A named legacy record may use only its own metadata; do not borrow latest.
    if record.get('frame'):
        name=Path(str(record['frame'])).stem
        path=Path(observer.directory)/(name+'.json')
        try:
            details=json.loads(path.read_text(encoding='utf-8'))
        except (OSError,ValueError):
            details=None
        if isinstance(details,dict):
            for key in ('image_sha256','size','ocr','local_ocr','chrome'):
                if not record.get(key) and key in details:record[key]=details[key]
        return record
    if not record.get('image_sha256'):
        record['image_sha256'] = frame_sha(observer.directory)
    details = frame_details(observer.directory)
    if details:
        if not record.get('size'):
            record['size'] = details.get('size')
        if not record.get('ocr'):
            record['ocr'] = details.get('ocr')
        local = details.get('local_ocr')
        if local and not record.get('local_ocr'):
            record['local_ocr'] = local
        if details.get('chrome') and not record.get('chrome'):
            record['chrome'] = details['chrome']
    return record


def controls_by_id(registry: dict, size=(1920,1080)) -> dict:
    """Measured 1920-frame control boxes in the current capture coordinates.

    The registry's 1280 reference is for normalized identity bands, not these
    historical ``verified_on.box`` pixels. Do not rescale a previously scaled map.
    Maa owns the later capture-to-device input conversion.
    """
    controls = {}
    for page in registry.get('pages', []):
        for control in page.get('controls', []):
            box = (control.get('verified_on') or {}).get('box')
            if box is not None:
                controls[control['id']] = list(frame_coordinates(box,size))
    return controls


def run_node(tasker, name, deadline):
    """Run one pipeline node and wait it out inside the window's deadline."""
    # The loop owns the next observation/intent. The legacy standalone Drive
    # graph also entered/confirmed a new run; following it here bypassed the loop
    # and tore down the controller on a maintenance modal (2026-11-19). That graph
    # was removed from the resources on 2026-11-27; the override stays so a resource
    # that still carries those edges cannot be followed either.
    job = (tasker.post_task(name,{name:{'next':[],'on_error':[]}})
           if name=='MirrorDrive' else tasker.post_task(name))
    try:
        outcome = wait_task(tasker, job, deadline=deadline)
        subtask_id = getattr(job, 'native_task_id', None)
        if subtask_id is not None:
            outcome['native_task_id'] = subtask_id
        return outcome
    except RuntimeError as error:
        if not job.done:
            wait_job(tasker.post_stop(), timeout=5)
        return {'task_succeeded': False, 'stop_confirmed': job.done, 'error': str(error)}
