"""An input did not work: try again within bounds, find another way, or stop with a reason."""
from __future__ import annotations

import random
import time

from ...device.native_gestures import frame_coordinates, map_pinch
from ...mirror_map import map_dispatch
from ...screen import pages as page_vocabulary
from ...screen.pages import kind_of, ladder_for, recovery_for
from ..frames import frame_file
from ..game_input import InputDispatchUncertain, ObservationCallbackFailed, ReadNeverReturned, RouteLost
from ..loop_limits import (
    CLAIM_FAMILY, EXEMPT_REPEATS, FIXED_CONTROL_PAGES, FIXED_LAYOUT_PAGES, LOOP_GUARD_ABSOLUTE,
    LOOP_GUARD_EXEMPT, LOOP_GUARD_EXEMPT_REASONS, MISMATCH_REREADS, RECOVERY_LADDER, RECOVERY_SECONDS,
    REREAD_PAUSE, map_stop_reason)
from ..map_view import MAP_ZOOM_OUT, RECOVERY_DRAG, RECOVERY_PAN
from ..page_facts import resolve_scene
from ..run_records import _build_id
from ..window import ANY, CLICK, WAIT_PAGES


class RecoverSteps:
    """An input did not work: try again within bounds, find another way, or stop with a reason."""

    def _step_not_passed(self, tick):
        """The page did not answer as planned: try again, or stop with the reason."""
        decided = self._step_retry_or_stop(tick)
        if decided is not None:
            return decided
        return self._step_refused_node(tick)

    def _step_retry_or_stop(self, tick):
        """Whether this input may be tried once more."""
        # The map fades in and out between nodes, so an observation caught mid-fade
        # carries no candidate at all (live build/window-run75.json step26 refused on
        # exactly such a frame while the next one had the shop node again). Waiting a
        # round is the whole fix, and map_attempts still bounds it.
        no_candidate = tick.plan.get('reason') == 'no_candidate_node_observed'
        # A click whose plan declared `advance` with an ANY expectation has already
        # said that this input must change something: the page stays and the pixels
        # do not move, so the input was swallowed rather than merely early. On an
        # emulator the usual cause is an input channel that fell back to `adb shell
        # input tap` (the controller reports success and the game ignores the tap),
        # so the page is re-read and the plan retried a bounded number of times
        # instead of ending the whole run on the first swallowed tap.
        swallowed = (tick.entry.get('reason') == 'unexpected_successor'
                     and tick.plan.get('action') == CLICK
                     and tick.plan.get('advance')
                     and ANY in (tick.plan.get('expect') or [])
                     and tick.plan.get('target') is not None
                     and tick.state['swallowed_attempts'] + 1 < max(1, tick.settings.page_tries))
        if swallowed:
            tick.state['swallowed_attempts'] += 1
            tick.entry['handled_retry']=True
            tick.entry['stopped'] = 'click_was_swallowed_by_the_game'
            self.note('window_click_swallowed', page=tick.page, target=list(tick.plan['target']),
                      attempt=tick.state['swallowed_attempts'], reason=tick.plan.get('reason'),
                      input_helpers=self.input_helper_line())
            time.sleep(tick.settings.interval)
            return self._result(tick.page, tick.plan.get('target'), True, None, waiting=True)
        left = self._shop_leave_swallowed(tick.page, tick.plan, tick.entry)
        if left is not None:
            return left
        retryable = (tick.page == 'MAP' and tick.settled_page in ('MAP', 'UNKNOWN')
                     and (tick.plan.get('target') is not None or no_candidate)
                     and tick.state['map_attempts'] + 1 < max(1, tick.settings.map_tries))
        zoomed = (self._map_zoom_once(tick.page, tick.state, tick.entry, tick.plan)
                  if tick.page == 'MAP' and tick.settled_page in ('MAP', 'UNKNOWN') else None)
        if zoomed is not None:
            return zoomed
        # Count every attempt at this page, not only the ones that were allowed to
        # retry: with `map_tries: 1` the retry arm is unreachable, so counting inside
        # it left `map_attempts` at 0 forever and the ladder was the only consumer.
        tick.state['map_attempts'] += 1
        # 地图上点了一格、页面**没动**：这不是“去了别的页”，而是一次没被接受的输入。
        # 之前它落到 `done=True`，run 当场收场——第一层就是这么一次次结束的（D366）。
        # 有界重试，预算仍是 `map_tries`。
        stuck_on_map = (tick.entry.get('reason') == 'unexpected_successor'
                        and tick.page == 'MAP'
                        and tick.plan.get('action') == CLICK)
        if stuck_on_map and tick.state['map_attempts'] + 1 < max(1, tick.settings.map_tries):
            tick.state['map_attempts'] += 1
            tick.entry['handled_retry'] = True
            tick.entry['stopped'] = 'the_map_click_did_not_move_the_run'
            self.note('map_click_did_not_move_the_run', target=list(tick.plan.get('target') or []),
                      attempt=tick.state['map_attempts'], tries=tick.settings.map_tries)
            time.sleep(tick.settings.interval)
            return self._result(tick.page, tick.plan.get('target'), True, None, waiting=True)
        if not retryable:
            # 数字先落地，再谈改条件（D367）：停止原因在两个分支之间摆动时，
            # 只看 reason 分不清是“预算用尽”还是“压根没进重试”。
            self.note('map_run_ending', reason=tick.entry.get('reason'), page=tick.page,
                      settled_page=tick.settled_page, map_attempts=tick.state['map_attempts'],
                      map_tries=max(1, tick.settings.map_tries),
                      had_target=tick.plan.get('target') is not None,
                      plan_reason=tick.plan.get('reason'),
                      page_tries=max(1, tick.settings.page_tries))
            recovered = self._recover(tick.page, tick.state, tick.entry, tick.plan)
            if recovered is not None:
                return recovered
            tick.entry['stopped'] = tick.entry['reason']
            return self._result(tick.page, tick.plan.get('target'), True, tick.entry['stopped'],
                                done=True)
        tick.entry['handled_retry']=True
        tick.state['navigation_probe_pending']=True
        if no_candidate:
            # A frame with no candidate is not the same failure as a floor that
            # refused every click. Live evidence/runtime/packaged-mirror-
            # 20261021-202503 spent seven inputs on nodes the game never accepted
            # (ringed, chevron-marked and `?` nodes all left the page identical,
            # while the gear button at (1229,42) moved 228 435 pixels) and then
            # reported `no_candidate_node_observed`, which reads as "the reader
            # missed a node" when the truth was "the page would not step". Say
            # which one happened, so the next run does not chase the reader.
            tick.entry['stopped'] = map_stop_reason(
                tried=bool(tick.state['map_progress'].tried),
                attempts=tick.state['map_attempts'])
            if tick.entry['stopped'] == 'map_clicks_had_no_effect':
                self.note('window_map_clicks_inert', page=tick.page,
                          attempts=tick.state['map_attempts'],
                          clicked=[list(box) for box in
                                   sorted(tick.state['map_progress'].tried)])
            time.sleep(tick.settings.interval)
            return self._result(tick.page, tick.plan.get('target'), True, None, waiting=True)
        return None

    def _step_progress(self, tick):
        """The step worked: reset the counters and watch for a page that never moves on."""
        decided = self._step_settle_map(tick)
        if decided is not None:
            return decided
        decided = self._step_loop_guard(tick)
        if decided is not None:
            return decided
        tick.state['step'] += 1
        return None

    def _step_loop_guard(self, tick):
        """Stop a plan that keeps working while the page stays the same."""
        # A plan that keeps succeeding while the page never moves on is a loop, not
        # progress: live run window-20261006-034009 passed twelve rounds of TUTORIAL then
        # To Battle! with nothing changing underneath. Battles are exempt because a fight
        # legitimately alternates the same two clicks for as many turns as it has waves.
        # The counts belong to one visit to one page: a run that leaves and comes back is
        # moving, so a page change starts the counts over -- even when the plan on this
        # page is exempt.
        if tick.page != tick.state['guard_page']:
            tick.state['repeated_plans'] = {}
            tick.state['guard_page'] = tick.page
        # The claim family is guarded across pages, not within one: claiming the run
        # walks RUN_CLAIM -> RUN_REWARD_DIALOG -> RUN_REWARD_CONFIRM and back, so the
        # per-page counts above reset on every hop and can never see the loop. Leaving
        # the family resets this counter; staying in it is bounded by --claim-tries.
        if tick.page in CLAIM_FAMILY:
            tick.state['claim_steps'] += 1
            tick.state['claim_page'] = tick.page
            if tick.state['claim_steps'] > max(1, tick.settings.claim_tries):
                tick.entry['passed'] = False
                tick.entry['stopped'] = 'claim_family_made_no_progress'
                self.note('window_claim_guard', page=tick.page, steps=tick.state['claim_steps'],
                          reason=tick.plan.get('reason'))
                return self._result(tick.page, tick.plan.get('target'), True, tick.entry['stopped'],
                                    done=True)
        else:
            if tick.state.get('claim_steps'):
                # The family was entered and left: the claim walk finished.  This is the
                # only place the loop can say a payout happened, because the reward is
                # granted by the game between these pages and nothing else observes it
                # (live `packaged-mirror-20261025-053423`: RUN_REWARD_BONUS -> RUN_CLAIM
                # -> HOME with no reward row at all).
                self.note('reward_claimed', steps=tick.state['claim_steps'],
                          from_page=tick.state.get('claim_page'),
                          reason='the_claim_family_was_walked_to_its_end')
            tick.state['claim_steps'] = 0
        if tick.page not in LOOP_GUARD_EXEMPT and tick.plan.get('reason') not in LOOP_GUARD_EXEMPT_REASONS:
            tick.key = (tick.page, tick.plan['action'], tick.plan.get('node'),
                   None if tick.plan.get('target') is None else tuple(tick.plan['target']))
            tick.state['repeated_plans'][tick.key] = tick.state['repeated_plans'].get(tick.key, 0) + 1
            # The guard may not end a run the ladder has not finished: the ladder is
            # the page's own recovery budget and it is per page, not per wording.
            # Past LOOP_GUARD_ABSOLUTE times the limit that no longer protects anything:
            # every one of those steps passed, so the ladder was never asked.
            spent = tick.state.get('recovery_rung', 0) >= self._ladder_length(tick.page)
            limit = max(2, tick.settings.loop_guard)
            if tick.state['repeated_plans'][tick.key] >= (limit if spent else LOOP_GUARD_ABSOLUTE * limit):
                tick.entry['passed'] = False
                tick.entry['stopped'] = 'the_same_plan_repeated'
                self.note('window_loop_guard', plan=list(tick.key),
                          repeats=tick.state['repeated_plans'][tick.key])
                return self._result(tick.page, tick.plan.get('target'), True, tick.entry['stopped'],
                                    done=True)
        else:
            # D102: an exemption says "this input may repeat", not "this input may
            # repeat forever on the same page".  Live
            # `packaged-mirror-20261024-070705` sent 43 identical dismissals on
            # `BATTLE_TIP` with every frame different (the overlay animates), so a
            # frame test cannot see it; the repeat count can.  Over the budget the
            # ladder gets its turn, and only when it has nothing left does the run end.
            if self._exempt_step(tick.page, tick.plan.get('reason')) == 'exhausted':
                waiter = dict(reason='the_exempt_input_repeated_without_progress')
                recovered = self._recover(tick.page, tick.state, waiter, tick.plan)
                self.state['exempt_steps'].pop((tick.page, tick.plan.get('reason')), None)
                if recovered is not None:
                    self.note('exempt_repeat_recovered', page=tick.page,
                              reason=tick.plan.get('reason'))
                    return recovered
                tick.entry['passed'] = False
                tick.entry['stopped'] = 'the_exempt_input_repeated_without_progress'
                self.note('window_exempt_guard', page=tick.page, reason=tick.plan.get('reason'),
                          repeats=max(1, tick.settings.exempt_rounds,
                                      EXEMPT_REPEATS.get(tick.plan.get('reason'), 0)))
                return self._result(tick.page, tick.plan.get('target'), True, tick.entry['stopped'],
                                    done=True)
        return None

    def _landed_on_another_page(self):
        """Whether the last step pressed something and its settle read named another page."""
        artifacts = getattr(self, 'artifacts', None) or {}
        steps = artifacts.get('steps') or []
        if not steps or not artifacts.get('last_step_sent', False):
            return False
        before, after = steps[-1].get('page_before'), steps[-1].get('page_after')
        return bool(before and after and after != before
                    and not page_vocabulary.is_unreadable(after) and not page_vocabulary.is_loading(after))

    def _observation_failed(self, error):
        """The recogniser itself failed: end the session with its own reason."""
        reason = ('evidence_capacity_unavailable_before_input'
                  if error.failure.get('error_type')=='EvidenceCapacityUnavailable' else error.reason)
        self.result.update(error=str(error),callback_failure=error.failure)
        self.note('loop_observation_callback_failed',reason=reason,**error.failure)
        self._end_session(reason,error=str(error))
        return True

    def _read_failed(self, error):
        """One read never came back: True when the retries are used up."""
        # D59: one unreadable page is not a verdict.  The read door already bounds
        # every call (`dea7028`, `92be12e`), so before this the *bound* was the
        # ending: one 30 s hiccup ended a 420 s run.  Retry the step a bounded
        # number of times (``settings.read_retries``), then name the ending.
        failures = int(self.state.get('read_failures', 0)) + 1
        self.state['read_failures'] = failures
        retries = max(0, int(self.settings.read_retries))
        page_now = self.state.get('page') or getattr(self, '_last_page', None)
        self.note('loop_read_failed', failures=failures, retries=retries,
                  page=page_now, reason=error.reason, detail=str(error)[:160])
        if failures > retries:
            self._end_session(error.reason, failures=failures,
                              page=page_now, error=str(error)[:300])
            return True
        time.sleep(min(float(self.settings.interval), 1.0))
        return False

    def _input_uncertain(self, error):
        """Nobody knows whether the last input arrived: look once, then end."""
        # This is transport uncertainty after an attempted input, not
        # an unreadable page or proof that nothing happened. Preserve
        # domain pending and collect one independent observation for
        # recovery; never send a replacement payload or credit a result.
        page_now=self.state.get('page') or getattr(self,'_last_page',None)
        self.result.update(input_sent=True,dispatch_status='uncertain',
                           native_input_attempts=getattr(self.device,'input_attempts',None))
        self.note('input_dispatch_uncertain',page=page_now,reason=error.reason,
                  input_sent=True,dispatch_status='uncertain',detail=str(error)[:200])
        try:
            after=self._observe()
            self.note('input_uncertain_observation',page=after.get('scene'),
                      frame=after.get('frame'),image_sha256=after.get('image_sha256'),
                      input_sent=False,transition_verdict='unjudged')
        except (RuntimeError,OSError,ValueError) as read_error:
            self.note('input_uncertain_observation_failed',detail=str(read_error)[:160],input_sent=False)
        self._end_session(error.reason,page=page_now,error=str(error)[:300])
        return True

    def _route_lost(self, error):
        """The way to the game is gone and nothing was sent."""
        # D85: the framework refused an input, one rebind was spent, and the
        # route did not come back.  Nothing was sent, so this is the moment to
        # stop -- and to say which door refused it.
        page_now = self.state.get('page') or getattr(self, '_last_page', None)
        self.note('input_withheld', page=page_now, reason=error.reason,
                  target=self.state.get('map_pending'), detail=str(error)[:200],
                  rebinds=getattr(self.device, 'rebinds', None),
                  pipeline_inputs=getattr(self.device, 'pipeline_inputs', None),
                  abandoned=getattr(self.device, 'inputs_abandoned', 0))
        self._end_session(error.reason, page=page_now, error=str(error)[:300])
        return True

    def _runtime_failed(self, error):
        """Anything else the step raised."""
        # One end, one reason: the deadline the caller set outranks a failure that
        # is only its symptom, and the loop must stop rather than end twice.
        import traceback as _traceback
        self.note('loop_native_or_runtime_error',error_type=type(error).__name__,
                  stack=_traceback.format_exc().splitlines()[-12:],
                  input_sent=bool(self.artifacts.get('last_step_sent')))
        overdue = self.deadline is not None and time.monotonic() >= self.deadline
        named = getattr(error, 'reason', None)
        self._end_session(named or ('loop_deadline_exceeded' if overdue
                                    else 'the_task_raised_before_the_next_input'),
                          error=str(error)[:300])
        return True

    def _step_raised(self, error):
        """The step raised instead of answering: True when the session ends here."""
        if isinstance(error, ObservationCallbackFailed):
            return self._observation_failed(error)
        if isinstance(error, ReadNeverReturned):
            return self._read_failed(error)
        if isinstance(error, InputDispatchUncertain):
            return self._input_uncertain(error)
        if isinstance(error, RouteLost):
            return self._route_lost(error)
        return self._runtime_failed(error)

    def _explore_unknown(self,record,frame,candidates):
        """Try independently read navigation controls, never unresolved payments."""
        explorer=self.exploration
        if explorer is None:return None
        active=self.store.data.get('active') or {}
        transactions=(self.grace_transaction,self.initial_transaction,
                      self.deployment_transaction,self.theme_transaction,
                      self.floor_gift_transaction,self.shop_transaction)
        # The gate below is not silent any more (D96): measured on
        # `packaged-mirror-20261024-053406`, 51 of these waits plus 42 transition waits
        # made 260 of the run's 346 attributed seconds, and the run ended on the generic
        # `the_loop_waited_without_a_new_page` -- with no way to say what was open.
        blockers=[]
        if active.get('victory'): blockers.append('active.victory')
        if active.get('phase')=='entry_pending': blockers.append('active.entry_pending')
        for tx in transactions:
            name=getattr(tx,'name',None) or type(tx).__name__.replace('Transaction','_transaction')
            for key in ('pending','receipt_pending','submit_pending'):
                if tx is not None and (tx.data or {}).get(key):
                    blockers.append('%s.%s' % (str(name).strip('_'), key))
        self.state['unknown_blockers']=blockers
        if blockers:
            self.note('unknown_exploration_waits_for_existing_transaction',
                      blocked_by=blockers,input_sent=False)
            return None
        self.state['unknown_blockers']=[]
        canonical_frame=frame_file(self.directory)
        candidate=explorer.choose(record,canonical_frame)
        if candidate is None:return None
        box=candidate['box'];x,y,w,h=box
        point=(random.randint(x+w//4,x+max(w//4,w*3//4-1)),
               random.randint(y+h//4,y+max(h//4,h*3//4-1)))
        delay=random.randint(350,750)
        end=None
        if candidate.get('action')=='swipe':
            ex,ey,ew,eh=candidate['to_box'];end=(random.randint(ex+ew//4,ex+ew*3//4),random.randint(ey+eh//4,ey+eh*3//4))
            if map_dispatch.is_map(record['scene']) and not self._prepare_view_change():
                return None
        elif (map_dispatch.is_map(record['scene'])
              and candidate.get('target_role')!='current_node_inspection'
              and not self._map_click_allowed(point)):
            self.note('unknown_exploration_withheld', candidate=candidate,
                      reason='map_target_outside_current_step', input_sent=False)
            return None
        self._admit_capacity('exploration', ('swipe' if end else 'click', point, end))
        attempt_index=explorer.reserve(canonical_frame,candidate,point,delay,end)
        self.note('unknown_exploration_intent',candidate=candidate,point=list(point),end=end,delay_ms=delay)
        entry=dict(step=self.state['step'],page_before=record['scene'],scene_before=record['scene'],
            observation=record,frame=frame,candidates=candidates,action=candidate.get('action','click'),
            target=box,click_point=list(point),delay_ms=delay,clicks_sent=1,
            passed=False,stopped=None,reason='unknown_navigation_probe')
        self.artifacts['steps'].append(entry)
        self.artifacts['clicks_sent']+=1;self.state['step']+=1
        # Attempt counts and intent are durable before Maa receives any input.
        if end is not None:self.device.swipe(*point,*end,delay)
        else:self.device.click(*point)
        explorer.acknowledge(attempt_index)
        time.sleep(delay/1000)
        after=record;page='UNKNOWN'
        for attempt in range(max(1,self.settings.rounds)):
            if attempt:time.sleep(self.settings.interval)
            after=self._observe();page=resolve_scene(self.registry,self.directory,after)
            if page not in WAIT_PAGES:break
        outcome=explorer.finish(frame_file(self.directory),page)
        self.note('unknown_exploration_review_queued',**outcome,input_sent=False)
        entry.update(page_after=page,settled=after,passed=True,
            progress_verified=outcome['success'],review_proposal=outcome['proposal'],
            reason='unknown_navigation_succeeded' if outcome['success'] else 'unknown_navigation_unresolved')
        return self._result(record['scene'],box,True,None)

    def _reread_or_none(self, page, reason, **seen):
        """Another look at a page this one did not prove; None once the looks are spent.

        For readings only: a transaction or scope error says the same on every frame. The
        looks (MISMATCH_REREADS + 1) are counted per page and reason while no input is
        sent, so any press starts them again, and a reason that carries numbers after a
        colon counts as the same one. Nothing is pressed; the caller's named stop follows
        when None comes back, and a page that moved on is handled by the next step.
        """
        key = (str(page), str(reason).partition(':')[0])
        sent = self.artifacts.get('input_at')
        last, looks = self.state.get('unproven_looks') or (None, {})
        looks = dict(looks) if last == sent else {}
        looks[key] = looks.get(key, 0) + 1
        self.state['unproven_looks'] = (sent, looks)
        if looks[key] > MISMATCH_REREADS + 1:
            return None
        self.note('mismatch_reread', page=page, reason=str(reason), attempt=looks[key],
                  input_sent=False, **seen)
        time.sleep(REREAD_PAUSE)
        return self._result(page, None, False, None, waiting=True)

    def _exempt_step(self, page, reason):
        """Count one use of one exemption; ``'allow'`` or ``'exhausted'`` (D102).

        Only the current ``(page, reason)`` is kept, so leaving a page forgets it: an
        exemption is per page and per wording, and a popup that repeats on `BATTLE_TIP`
        says nothing about the same wording somewhere else.
        """
        key = (page, reason)
        steps = self.state.setdefault('exempt_steps', {})
        steps[key] = steps.get(key, 0) + 1
        if steps[key] > max(1, self.settings.exempt_rounds, EXEMPT_REPEATS.get(reason, 0)):
            return 'exhausted'
        self.state['exempt_steps'] = {key: steps[key]}
        return 'allow'

    def _recovery_fields(self, entry, plan):
        """Every field a `window_recovery` event carries, computed in one place.

        There are two producers of that event (the pinch-the-map-first path and the
        ladder path).  Each one used to assemble its own kwargs, so a field added to
        one was silently absent from the other -- measured on
        `evidence/runtime/packaged-mirror-20261023-085334`, where the pinch path wrote
        a recovery with no `refused_kind` at all. Recording and dispatch now use
        the same canonical kind, including stopped_reason and plan_reason.
        """
        recorded = kind_of(reason=entry.get('reason'),
                           stopped_reason=entry.get('stopped_reason') or entry.get('reason'),
                           plan_reason=plan.get('reason'))
        deciding = recorded
        return dict(refused_kind=recorded, recovery_action=recovery_for(recorded),
                    build=_build_id(),
                    deciding_kind=deciding, stopped_reason=entry.get('stopped_reason') or entry.get('reason'),
                    plan_reason=plan.get('reason'))

    def _recovery_gesture(self, name):
        """Send one gesture that moves the view and presses no game control."""
        size=self.artifacts.get('capture_size') or (1920,1080)
        drag=frame_coordinates(RECOVERY_DRAG,size);pan=frame_coordinates(RECOVERY_PAN,size)
        if name == 'pinch_out':
            centre,radius=map_pinch(size)
            self.device.pinch(centre,radius,
                              MAP_ZOOM_OUT['factor'], MAP_ZOOM_OUT['seconds'])
        elif name == 'drag_down':
            self.device.swipe(*drag,400)
        elif name == 'drag_up':
            self.device.swipe(drag[2],drag[3],drag[0],drag[1],400)
        elif name == 'pan_left':
            self.device.swipe(*pan,400)
        elif name == 'pan_right':
            self.device.swipe(pan[2],pan[3],pan[0],pan[1],400)
        else:
            time.sleep(1.5)
        # A gesture is not a click: ``clicks_sent`` keeps counting the taps that were
        # aimed at something, and the recovery is counted on its own.
        self.artifacts['recoveries'] = self.artifacts.get('recoveries', 0) + 1

    def _viewport_recovery(self,page,name):
        """Both the early pinch and the ladder share coordinate lifetime rules."""
        if not map_dispatch.is_map(page) and name!='wait':
            self.note('viewport_recovery_withheld',page=page,gesture=name,
                      reason='map_page_not_proven',input_sent=False)
            return False
        if map_dispatch.is_map(page) and name!='wait':
            if not self._prepare_view_change():return False
            view_frame=frame_file(self.directory)
            self.note('map_view_intent',kind=name,frame=view_frame.stem if view_frame else None,
                      input_sent=False)
        self._recovery_gesture(name)
        return True

    def _recover(self, page, state, entry, plan):
        """Spend the next recovery rung instead of ending the run; ``None`` when spent.

        Only a proven MAP may spend viewport gestures. Other pages can reread
        within the existing bounded episode; their own named control strategies
        retain input ownership. A loading picture does not establish a map.
        """
        # Identity of a *stop*, not of the wording it arrived with.  Keying on the
        # reason made the ladder unspendable: the reason changes between rounds
        # (`no_candidate_node_observed`, then a click verdict, then the loop guard),
        # so the signature changed and the rung went back to 0.  Measured on the
        # recovery fixture -- rungs spent 1, 2, then 0, 0 and the run ended with
        # `the_same_plan_repeated` while four rungs were still unspent.
        signature = str(page)
        if state.get('recovery_for') != signature:
            state['recovery_for'] = signature
            state['recovery_rung'] = 0
        raw = self.settings.get('recovery_tries')
        ladder = RECOVERY_LADDER[:(len(RECOVERY_LADDER) if raw is None
                                   else max(0, int(raw)))]
        if str(page) in FIXED_LAYOUT_PAGES or str(page) in FIXED_CONTROL_PAGES:
            # A fixed screen has no view to move: pinching it proved to kill the task
            # (2026-10-22 00:09 run, access violation right after rung 0 on DRIVE), so
            # those pages get the settle wait and nothing that drags or pinches.
            ladder = tuple(entry for entry in ladder if entry[0] == 'wait')
        # The refusal's reason is not always `entry['reason']`: the pinch path of the
        # same ladder names it `stopped_reason`, and the plan carries `plan_reason`.
        # Reading only `reason` left every historical recovery event with a null
        # kind (0 of 181 events carried `refused_kind`), so the table below never
        # decided anything and the full six-rung ladder was always spent.
        refused_reason = (entry.get('reason') or entry.get('stopped_reason')
                          or entry.get('plan_reason'))
        # The same refusal kind must explain both the log and the actual ladder.
        recorded_kind = self._recovery_fields(entry, plan)['refused_kind']
        deciding_kind = recorded_kind
        ladder = ladder_for(recovery_for(deciding_kind), ladder)
        if not map_dispatch.is_map(page):
            ladder = ladder_for('reread_text',ladder)
        rung = state['recovery_rung']
        if rung >= len(ladder):
            # The exhausted ladder is the outcome of the same decision, so it carries
            # the same recorded kind: otherwise the one case where the engine gave up
            # is the one case the audit cannot classify.
            self.note('window_recovery_exhausted', page=page, reason=entry.get('reason'),
                      rungs=[name for name, _ in ladder],
                      input_helpers=self.input_helper_line(),
                      **self._recovery_fields(entry, plan))
            return None
        # D166: a ladder is a budget, not a queue.  Three `window_recovery` rows of the
        # 2026-10-24 22:07 run held 100.7 s of its 251.5 attributed seconds (33.6 s each),
        # and the last one sat silent for 91 s before the no-progress watch ended the run.
        # Each rung is cheap; the *attempt* is what costs a third of a run, so the clock
        # belongs to the episode and not to the gesture.
        now = time.monotonic()
        since = state.get('recovery_since')
        if since is None or state.get('recovery_episode') != signature:
            state['recovery_episode'] = signature
            state['recovery_since'] = now
        elif now - since > RECOVERY_SECONDS:
            self.note('window_recovery_out_of_time', page=page, reason=entry.get('reason'),
                      spent_seconds=round(now - since, 1), rungs=rung,
                      **self._recovery_fields(entry, plan))
            return None
        name, why = ladder[rung]
        state['recovery_rung'] = rung + 1
        entry['handled_retry'] = True
        entry['stopped'] = why
        # The refusal's *kind* decides what the engine may do next; recording it here
        # makes the decision inspectable while the gesture set is still the shared
        # ladder.  `recovery_for` is the single table that will drive the choice.
        self.note('window_recovery', page=page, gesture=name, rung=rung,
                  **self._recovery_fields(entry, plan),
                  input_helpers=self.input_helper_line())
        if not self._viewport_recovery(page,name):
            return self._result(page,None,False,None,waiting=True)
        time.sleep(self.settings.interval)
        # The rung goes out, so the read that follows is a read after a gesture.
        state['recovered_at'] = time.monotonic()
        return self._result(page, plan.get('target'), True, None, waiting=True)

    def _ladder_length(self, page):
        """How many rungs this page is allowed, matching :meth:`_recover` exactly."""
        raw = self.settings.get('recovery_tries')
        length = len(RECOVERY_LADDER) if raw is None else max(0, int(raw))
        if str(page) in FIXED_LAYOUT_PAGES or str(page) in FIXED_CONTROL_PAGES:
            length = min(length, 1)
        return length
