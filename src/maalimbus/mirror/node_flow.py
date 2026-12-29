"""Walk a named list of buttons: wait for each caption, press it, and check the page."""
from __future__ import annotations

import random
import time
from types import SimpleNamespace

from ..common.jobs import dispatch, screencap
from . import session_flow as flows
from .game_input import binding_is_empty
from .observer import MaaObserver, observe

def flow_token(record, step):
    """The token a named-flow step is waiting for on the page just read, or ``None``."""
    return flows.token_of(record.get('ocr') or [],
                          record.get('size') or (1920, 1080), step)


def _await_token(flow):
    """Look until the step's caption shows, or its time is up."""
    limit = time.monotonic() + flow.step.timeout_s
    flow.record, flow.token = None, None
    while True:
        flow.record = flow.first_record if flow.first_record is not None else observe(flow.observer, flow.deadline)
        flow.first_record = None
        flow.token = flow_token(flow.record, flow.step)
        if flow.token is not None or flow.step.optional or time.monotonic() >= limit:
            break
        time.sleep(min(flow.interval, 2.0))
    flow.entry.update(page=flow.record.get('scene'), observation=flow.record, token=flow.token)


def _press_token(flow):
    """Press the caption as often as the step asks, reading the page after each press."""
    for _index in range(max(1, flow.step.repeat)):
        before_sha = flow.record.get('image_sha256')
        x, y, w, h = flows.center(flow.token['box'])
        point = (random.randint(x, x + max(1, w - 1)),
                 random.randint(y, y + max(1, h - 1)))
        delay = random.randint(350, 750)
        flow.journal.record('flow_intent', step=flow.step.id, note=flow.step.note,
                       pattern=flow.step.pattern, target=list(flow.token['box']),
                       point=list(point), delay_ms=delay)
        # The framework rejects a click whose controller_id is empty while
        # screenshots keep working, so record what the handle says about itself
        # right before the click. One line per click; nothing here changes input.
        flow.journal.record('flow_controller_state',controller_id=getattr(flow.controller,'id',None))
        # The flow path posts through the raw controller, so it needs the same answer
        # the device door gives: an empty binding cannot route a click (D71).
        if binding_is_empty(flow.controller):
            raise RuntimeError('the_controller_binding_is_empty')
        # A click that never returns must not stay pending: the next capture
        # would talk to a request that is still in flight (the 0xC0000409 crash).
        dispatch(flow.controller, flow.controller.post_click(*point), timeout=10, deadline=flow.deadline,
                 probe=lambda: screencap(flow.controller, timeout=5) is not None,
                 on_soft=lambda why: flow.journal.record('window_intent_soft', reason=why))
        flow.sent += 1
        time.sleep(delay / 1000)
        settled = flow.record
        for round_index in range(max(1, flow.rounds)):
            if round_index:
                time.sleep(flow.interval)
            settled = observe(flow.observer, flow.deadline)
            if settled.get('image_sha256') not in (None, before_sha):
                break
        flow.changed = settled.get('image_sha256') not in (None, before_sha)
        flow.record = settled
        flow.token = flow_token(settled, flow.step)
        if flow.token is None:
            break


def run_flow(tasker, controller, journal, directory, deadline, steps, *, observer=None,
             registry=None, observe_only=False, interval=4.0, rounds=3):
    """Walk a named flow and return one record per step.

    Each step waits for its own token, clicks inside that token's box, and stops the
    whole flow the moment the page does not answer. One step is one input: the flow
    never guesses a coordinate for a control it has not recognised, and never sends a
    second input to a page that did not move.
    """
    flow = SimpleNamespace(controller=controller, journal=journal, deadline=deadline, observer=observer, interval=interval, rounds=rounds)
    if flow.observer is None:
        flow.observer = MaaObserver(tasker, directory)
    records = []
    resume_at = None
    flow.first_record = None
    for step_index, flow.step in enumerate(steps):
        flow.entry = {'step': flow.step.id, 'kind': flow.step.kind, 'pattern': flow.step.pattern,
                 'roi': None if flow.step.roi is None else list(flow.step.roi),
                 'optional': bool(flow.step.optional), 'repeat': flow.step.repeat, 'clicks': 0,
                 'note': flow.step.note}
        if flow.step.kind == 'start_app':
            if observe_only:
                flow.entry.update(passed=False, reason='observe_only')
                records.append(flow.entry)
                continue
            dispatch(flow.controller, flow.controller.post_start_app(flows.LAUNCH_INTENT), timeout=30,
                     deadline=flow.deadline)
            flow.journal.record('flow_start_app', intent=flows.LAUNCH_INTENT)
            flow.entry.update(passed=True, reason='start_app_sent')
            records.append(flow.entry)
            time.sleep(min(flow.interval, 3.0))
            continue
        if resume_at is None and any(item.resume_page is not None for item in steps):
            flow.first_record = observe(flow.observer, flow.deadline)
            resume_at = flows.checkpoint_index(flow.first_record, steps)
            if resume_at > step_index:
                flow.journal.record('flow_checkpoint_observed', step=steps[resume_at].id,
                               page=flow.first_record.get('scene'), frame=flow.first_record.get('frame'),
                               image_sha256=flow.first_record.get('image_sha256'), input_sent=False)
        if resume_at is not None and step_index < resume_at:
            flow.entry.update(passed=True, skipped=True, reason='flow_checkpoint_already_observed',
                         page=flow.first_record.get('scene'), input_sent=False,
                         checkpoint_step=steps[resume_at].id)
            records.append(flow.entry)
            continue
        _await_token(flow)
        if flow.token is None:
            flow.entry.update(passed=bool(flow.step.optional),
                         reason=('flow_token_absent_skipped' if flow.step.optional
                                 else 'flow_token_not_seen'))
            records.append(flow.entry)
            if not flow.step.optional:
                return records
            continue
        if flow.step.kind == 'wait':
            flow.entry.update(passed=True, reason='flow_token_seen')
            records.append(flow.entry)
            continue
        if observe_only:
            flow.entry.update(passed=False, reason='observe_only')
            records.append(flow.entry)
            continue
        flow.sent, flow.changed = 0, False
        _press_token(flow)
        flow.entry.update(clicks=flow.sent, changed=bool(flow.changed), token_after=flow.token,
                     page_after=flow.record.get('scene'), settled=flow.record,
                     passed=bool(flow.changed or flow.token is None),
                     reason='flow_step_clicked' if flow.changed else 'flow_step_unchanged')
        records.append(flow.entry)
        if not flow.entry['passed']:
            return records
    return records


class _Context:
    """Kept for callers that still hand a bare tasker and journal to a helper."""

    def __init__(self, tasker, journal=None, directory=None):
        self.tasker = tasker
        self.journal = journal
        self.directory = directory
