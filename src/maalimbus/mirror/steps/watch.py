"""Watch the loop from outside: a run that stands still is noticed, named and ended."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from ...common.jobs import bounded_limit
from ...evidence.documents import write_document
from ..loop_limits import stall_watchdog


class LoopWatches:
    """Watch the loop from outside: a run that stands still is noticed, named and ended."""

    def _storage_activity(self):
        """Completed work may refresh the watch without writing guarded bytes."""
        if self.deadline is not None and time.monotonic()>=self.deadline:
            from ...evidence.evidence_capacity import EvidenceCapacityUnavailable
            raise EvidenceCapacityUnavailable('Original run deadline exceeded during evidence maintenance')
        self.artifacts['event_heartbeat']=time.monotonic()

    def _storage_progress(self, milestone):
        """Persistent delivery occurs outside guarded journal snapshots."""
        self._storage_activity()
        self.note('evidence_storage_progress',**milestone,input_sent=False)

    def _retire_watches(self):
        """Tell the watches this runner started that the run they watch has ended."""
        live = getattr(self, '_watch_live', None)
        if live is not None:
            live.clear()

    # How long the loop may go without writing a single journal row before the progress
    # watch ends the run (D89).  Measured over 25 880 gaps between consecutive rows in the
    # retained corpus: p50 0.02 s, p90 5.07 s, p99 9.27 s, and every gap over 60 s was one
    # of the 25 wedges (421-601 s), never a healthy step.  The old 900 s default could not
    # fire at all for the budgets this project uses -- it was clamped to the remaining
    # budget, so the live 900 s run's watch fired at 903.6 s, after the harness.
    PROGRESS_SECONDS = 90.0

    STALL_SECONDS = 300.0
    """How long the loop may go without a new frame before the process ends itself."""

    def _end_session(self, reason, **detail):
        """Record that the task this loop runs inside is gone.

        A failed pipeline node takes the controller down with it, so every later
        input would post through a released pointer.  The window says so once and
        then stops instead of clicking into a dead session.
        """
        if self.state.get('session_ended'):
            return False
        self.state['session_ended'] = str(reason)
        if detail.get('error'):
            self.artifacts['stop_error']=str(detail['error'])
        device = getattr(self, 'device', None)
        if hasattr(device, 'end_session'):
            device.end_session(reason)
        # 谁结束的这条 run：同一个 reason 可能从几个分支写出来，而日志里只看得到
        # reason 本身。实跑 `-152305` 就是“header 缺 pack 行”这个 reason，可对应的
        # `map_header_without_a_pack_line` 却是 0 次——没有调用点就无法判断是哪一处。
        import sys as _sys
        caller = ''
        try:
            frame = _sys._getframe(1)
            caller = '%s:%d' % (Path(frame.f_code.co_filename).name, frame.f_lineno)
        except Exception:
            caller = 'unknown'
        self.note('mirror_session_ended', reason=str(reason), caller=caller, **detail)
        return True

    def _retire_foreign_pending(self):
        """A reservation another run left open can never be observed by this one.

        The deployment ledger is persistent and its pending card is only cleared by
        `observe` with the party count of the battle that run submitted.  Measured on
        `evidence/runtime/packaged-mirror-20261024-061628`: a fresh run inherited the
        card from `...-055841`, read `Deployment_transaction.pending` for the whole
        window, sent **no click at all**, and ended on
        `the_submitted_turn_never_showed_a_page`.  Retiring it writes the abandonment
        into the ledger and sends nothing.
        """
        gift = getattr(self, 'floor_gift_transaction', None)
        retire = getattr(gift, 'retire_from_another_run', None)
        if retire is not None:
            try:
                retired = retire(self.directory, 'a_previous_run_left_it_open', scope=self.run_id)
            except (OSError, ValueError) as error:
                self.note('stale_card_not_retired', transaction='FloorGiftTransaction',
                          error=str(error)[:200])
            else:
                if retired:
                    self.note('stale_card_retired', transaction='FloorGiftTransaction',
                              **retired)
        for tx in (getattr(self, 'deployment_transaction', None),
                   getattr(self, 'theme_transaction', None),
                   getattr(self, 'initial_transaction', None),
                   getattr(self, 'floor_gift_transaction', None)):
            retire = getattr(tx, 'retire_foreign', None)
            if retire is None:
                continue
            dangling = (getattr(tx, 'data', None) or {}).get('pending')
            if dangling:
                self.note('stale_card_check', transaction=type(tx).__name__,
                          scope=(getattr(tx, 'data', None) or {}).get('scope'),
                          pending=dict(dangling) if isinstance(dangling, dict) else dangling)
            try:
                retired = retire(self.run_id, 'a_previous_run_left_it_open')
            except (OSError, ValueError) as error:
                self.note('stale_card_not_retired', transaction=type(tx).__name__,
                          error=str(error)[:200])
                continue
            if retired:
                self.note('stale_card_retired', transaction=type(tx).__name__,
                          **retired)

    def _start_stall_watch(self):
        """Watch the frame heartbeat so a wedged recognition ends the run loudly.

        No gesture recovers a call that never returns, so the loop is watched from
        outside it: a daemon thread ends the process once no frame has arrived for
        ``settings.stall_seconds``, and leaves the record of where it stopped in the
        run's own directory first.
        """
        raw = self.settings.get('stall_seconds')
        limit = self.STALL_SECONDS if raw is None else float(raw)
        # A second `run()` on the same runner re-arms the watches it retired; a watch
        # that was left alive after a finished run could end a process that has moved
        # on, so the token that tells it the run is live is kept here and nowhere else.
        live = getattr(self, '_watch_live', None) or threading.Event()
        live.set()
        self._watch_live = live
        if limit <= 0 or getattr(self, '_stall_watch', None) is not None:
            return None
        self.artifacts['heartbeat'] = time.monotonic()
        watch = threading.Thread(
            target=stall_watchdog, name='maalimbus-stall', daemon=True,
            args=(lambda: self.artifacts.get('heartbeat', 0.0),),
            kwargs={'limit': limit,
                    'on_stall': lambda probe_changed=None: self._record_stall(
                        limit, probe_changed=probe_changed),
                    'probe': self._screen_answers_a_reread,
                    'alive': live.is_set})
        watch.start()
        self._stall_watch = watch
        # The frame watchdog only catches a recognition call that never returns.
        # A loop that observes happily and journals nothing is the other wedge, so
        # it gets its own watch over the newest event rather than the newest frame.
        raw_progress = self.settings.get('progress_seconds')
        progress = self.PROGRESS_SECONDS if raw_progress is None else float(raw_progress)
        # One live run was given 450 s and took 1058 s because this watch outlived the
        # budget by 2.5x.  A watchdog may never be longer than the run it protects.
        configured = progress
        progress = bounded_limit(progress, getattr(self, 'deadline', None))
        # Once the window was shortened because the run's own budget is running out,
        # a grace window would push the run past that budget again (live 420 s budget
        # took 608.9 s: the watch fired on time, then bought up to two more windows).
        # A clamped watch never asks for grace.
        clamped = progress != configured
        if clamped:
            def on_stall():
                record = self._record_no_progress(progress) or {}
                record['stillness_action'] = 'stop'
                return record
        else:
            on_stall = lambda: self._record_no_progress(progress)
        if progress > 0:
            self.artifacts.setdefault('event_heartbeat', time.monotonic())
            self._progress_watch = threading.Thread(
                target=stall_watchdog, name='maalimbus-progress', daemon=True,
                args=(lambda: self.artifacts.get('event_heartbeat', 0.0),),
                kwargs={'limit': progress, 'on_stall': on_stall, 'alive': live.is_set})
            self._progress_watch.start()
        return watch

    def _screen_answers_a_reread(self):
        """Re-read the current screen once and say whether anything changed."""
        try:
            first = self.device.screencap() if hasattr(self.device, 'screencap') else None
        except Exception:
            return None
        if first is None:
            return None
        time.sleep(1.5)
        try:
            second = self.device.screencap() if hasattr(self.device, 'screencap') else None
        except Exception:
            return None
        if second is None:
            return None
        return bytes(first) != bytes(second)

    def _record_stall(self, limit, *, probe_changed=None):
        """Leave the evidence of the wedge before the process ends itself."""
        heartbeat = self.artifacts.get('heartbeat', 0.0)
        # Name the stillness before acting on it.  With no probe available this is
        # `frozen_page`, which keeps today's behaviour (stop) while recording which of
        # the five kinds the evidence actually supports -- so the next live stop is a
        # lookup, not an investigation.
        from ...screen import stillness as _stillness
        _age = round(time.monotonic() - heartbeat, 1)
        _verdict = _stillness.classify(still_seconds=_age, limit=limit,
                                       page=self.state.get('page'),
                                       probe_changed=probe_changed,
                                       last_event=self.last_event)
        record = {'reason': _verdict['reason'],
                  'stillness_kind': _verdict['kind'],
                  'stillness_action': _verdict['action'],
                  'limit_seconds': limit,
                  'heartbeat_age_seconds': round(time.monotonic() - heartbeat, 1),
                  'step': self.state.get('step'), 'page': self.state.get('page'),
                  'last_event': self.last_event,
                  'in_flight': self._in_flight_report(),
                  'execution_stack':self._execution_stack(),
                  'steps_recorded': len(self.artifacts.get('steps', []))}
        try:
            # The event carried only the heartbeat age, so every diagnosis of this stop
            # had to re-read the whole journal to learn which page and which intent it
            # died on (`packaged-mirror-20261023-060803`: the answer was RESUME_DIALOG and
            # `resume_rejoins_the_run_that_is_already_in_progress`).  The record already
            # knew both; the event did not say.
            self.note('window_stall', reason=record['reason'],
                      limit_seconds=record['limit_seconds'],
                      heartbeat_age=record['heartbeat_age_seconds'],
                      step=record['step'], page=record['page'],
                      last_event=record['last_event'],
                      stillness_kind=record['stillness_kind'],
                      stillness_action=record['stillness_action'])
        except Exception:  # pragma: no cover - a journal may be closing
            pass
        self._write_ending('stall_watchdog', record)
        try:
            write_document(Path(self.directory) / 'agent-stall.json', record)
        except Exception:  # pragma: no cover - the directory may be gone
            pass
        return record

    def _in_flight_report(self):
        """What the loop was waiting on when the journal went quiet.

        A wedge inside a native call writes nothing, so the only witness is memory:
        ``_observe`` stamps the read it entered and ``_act`` stamps the action, and this
        turns the later of those two stamps into the piece of the ending record that
        names the call (and says whether the loop is still inside it).  Both stamps are
        needed: with only reads stamped, a run stuck inside ``run_node`` reported
        ``in_flight: false`` and read as if nothing had been in flight at all.
        """
        stamps = [stamp for stamp in (self.artifacts.get('reading'),
                                      self.artifacts.get('acting'),
                                      self.artifacts.get('admitting'))
                  if stamp and stamp.get('since')]
        if not stamps:
            return None
        stamp = max(stamps, key=lambda item: float(item['since']))
        report = {'phase': stamp.get('phase'), 'page': stamp.get('page'),
                  'age_seconds': round(time.monotonic() - float(stamp['since']), 1),
                  'limit_seconds': stamp.get('limit_seconds')}
        if stamp.get('node'):
            report['node'] = stamp['node']
        if 'lasted_seconds' in stamp:
            report['lasted_seconds'] = stamp['lasted_seconds']
        else:
            report['in_flight'] = True
        return report

    _reading_report = _in_flight_report   # the name D37 shipped under

    def _write_ending(self, stop_path, record):
        """Write the end of a run, whichever watch ended it.

        ``stall_watchdog`` ends the process with ``os._exit(4)``, so the loop's own
        ``mirror_loop_stopped`` never runs for a watchdog stop.  Both watches therefore
        write the stop themselves, through this one function: the canonical record of
        why a run ended must not depend on which path ended it.  The frame watch did
        this and the progress watch did not, so 16 of 51 silent runs (measured on
        ``evidence/runtime`` 2026-10-23 with ``tools/reports/audit_runs.py``) ended on a
        ``window_no_progress`` and no cause at all.
        """
        in_flight = record.get('in_flight') or {}
        fields = {'reason': record.get('reason'), 'stop_path': stop_path,
                  'step': record.get('step'), 'page': record.get('page'),
                  'last_event': record.get('last_event')}
        if record.get('last_page_observation'):
            fields['last_page_observation'] = record['last_page_observation']
        if in_flight:
            fields.update(in_flight_phase=in_flight.get('phase'),
                          in_flight_seconds=in_flight.get('age_seconds'),
                          in_flight=bool(in_flight.get('in_flight')))
            if in_flight.get('node'):
                fields['in_flight_node'] = in_flight['node']
        try:
            self.note('mirror_loop_stopped', **fields)
        except Exception:  # pragma: no cover - a journal may be closing
            pass

    def _execution_stack(self):
        """Bounded locations only: never source text, locals or argument values."""
        import sys,traceback
        frame=sys._current_frames().get(self.artifacts.get('execution_thread_id'))
        if frame is None:return []
        return [dict(file=Path(item.filename).name,line=item.lineno,function=item.name)
                for item in traceback.extract_stack(frame,limit=24)]

    def _record_no_progress(self, limit):
        """Leave the record of a loop that kept looking and stopped moving."""
        heartbeat = self.artifacts.get('event_heartbeat', 0.0)
        reading = self._in_flight_report() or {}
        observation = self.artifacts.get('last_page_observation')
        record = {'reason': 'the_run_kept_observing_without_writing_anything',
                  'limit_seconds': limit,
                  'event_age_seconds': round(time.monotonic() - heartbeat, 1),
                  'step': self.state.get('step'),
                  'page': self.state.get('page') or (observation or {}).get('page'),
                  'last_event': self.last_event, 'in_flight': reading,
                  'execution_stack':self._execution_stack()}
        if observation:
            record['last_page_observation'] = observation
        try:
            self.note('window_no_progress', reason=record['reason'],
                      limit_seconds=record['limit_seconds'],
                      event_age=record['event_age_seconds'], step=record['step'],
                      page=record['page'],
                      in_flight_phase=reading.get('phase'),
                      in_flight_seconds=reading.get('age_seconds'),
                      in_flight=bool(reading.get('in_flight')),
                      **({'in_flight_node': reading['node']} if reading.get('node') else {}))
        except Exception:  # pragma: no cover - a journal may be closing
            pass
        self._write_ending('no_progress_watchdog', record)
        try:
            (Path(self.directory) / 'agent-no-progress.json').write_text(
                json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
        except Exception:  # pragma: no cover
            pass
        return record
