"""Plan one input, write it down, send it, and look at what the page answers."""
from __future__ import annotations

import hashlib
import json
import random
import time
from pathlib import Path

from ...common.runtime_paths import ROOT
from ...mirror_map import map_dispatch
from ...mirror_map.map_vision import map_header
from ...screen import pages as page_vocabulary
from ...screen.anchor import reread_allowed
from ...screen.vision import Text, inset_box
from ..frames import frame_file
from ..game_input import ActionNeverReturned, ActionNodeFailed, ReadNeverReturned, bounded_action
from ..loop_limits import (
    BINDING_GONE_AFTER_A_TORN_TASK, BURST_GAP, SHOP_LEAVE_REASON, SHOP_LEAVE_TRIES, hard_presses)
from ..map_nodes import box_key
from ..node_flow import run_flow
from ..observer import run_node
from ..page_facts import resolve_scene
from ..run_wiring import settle_entry_successor
from ..window import NODE, SWIPE, plan_step, step_result


class ActSteps:
    """Plan one input, write it down, send it, and look at what the page answers."""

    def _note_controller_state(self, controller):
        """Write what the controller handle looks like just before a click.

        A live run posted clicks with ``controller_id=""`` while screenshots kept
        working; knowing whether the handle already looked unbound *before* the
        click (rather than in the request) is what separates a binding-lifetime
        defect from a request-construction one.
        """
        try:
            info = dict(getattr(controller, 'info', None) or {})
        except (RuntimeError, OSError, AttributeError, TypeError):
            info = {}
        empty = [key for key in info if str(key).lower().endswith('id')
                 and not info.get(key)]
        # One probe is not enough: the request that MaaFW rejected carried
        # `controller_id=""` while this very probe found no empty id field, so the
        # handle exposes more than one place an id can live and only one of them was
        # being read.  Record each source separately, so a live run can say which
        # source disagrees instead of showing "no empty fields" beside a rejected click.
        sources = {}
        for name in ('controller_id', '_controller_id', 'handle', 'id'):
            try:
                sources[name] = str(getattr(controller, name, '') or '')
            except (RuntimeError, OSError, AttributeError, TypeError):
                sources[name] = ''
        self.note('controller_probe', keys=sorted(str(key) for key in info),
                  empty_id_fields=empty,
                  empty_sources=[n for n, v in sources.items() if not v],
                  reason='what the handle said before the click')

    def _page_checkpoint(self, record, plan=None):
        """Keep the observed route and each new plan before any input admission."""
        observation = self.artifacts.get('last_page_observation')
        if (self.journal is None or not observation or observation['frame'] != record.get('frame')
                or observation['image_sha256'] != record.get('image_sha256')):
            return
        from ..run_wiring import journey_progress
        progress = journey_progress(self.store.data, self.run_id) if self.store is not None else None
        floor = record.get('floor')
        if type(floor) is not int or not 1 <= floor <= 5:
            floor = None
        proposal = None if plan is None else dict(page=plan['page'], action=plan['action'],
                control_id=plan.get('control_id'), expected=list(plan.get('expect', ())),
                reason=plan['reason'])
        signature = (self.run_id, observation['page'], floor, progress,
                     [(item['id'], item['state']) for item in observation['components']])
        key = 'last_page_checkpoint' if plan is None else 'last_page_proposal'
        # The existing native observation records each frame. This structural
        # checkpoint adds only changes in page, components, progress or proposal.
        if plan is not None:
            signature = (*signature, proposal)
        if signature == self.artifacts.get(key):
            return
        self.journal.record('page_checkpoint', run_scope=self.run_id, observed=observation,
                            floor=floor, progress=progress, proposal=proposal, input_sent=False)
        self.artifacts[key] = signature
        if plan is None:
            self.artifacts.pop('last_page_proposal', None)

    def _page_after_a_failed_node(self, page):
        """What the screen says after the framework ended the task it was handed.

        A pipeline task ends on ``LimbusUnknown`` when it reaches a page outside its own
        ``next`` lists -- which is a failure verdict for a task whose job was exactly
        that transition (the entry task drives DRIVE -> MIRROR_ENTRY -> RESUME_DIALOG ->
        MAP and then has nothing left to match).  The page is evidence; the return code
        is a proxy.  One bounded read here, and ``None`` means the screen did not move.
        """
        if self.observer is None:
            return None
        try:
            record = self._observe(phase='after_failed_node')
        except (ReadNeverReturned, RuntimeError, OSError):
            return None
        after = (record or {}).get('scene')
        if after and after not in (page, 'UNKNOWN'):
            return after
        return None

    def _act(self, node, *, phase='node_action'):
        """One pipeline node action, bounded and visible while it runs.

        A read stamps itself so the watchdog can name the call the silence belongs to;
        an action did not, so a run wedged inside ``run_node`` looked exactly like a run
        with nothing in flight.  This stamps the same way, bounds the call with
        ``bounded_action``, and refuses to carry on when the node never came back: the
        plan said an input would be sent, so a missing answer is a failed step, not a
        step to repeat silently.

        A node that *did* come back and reported failure is different: the screen still
        answers and nothing is stuck.  That case is journalled as
        ``node_action_unconfirmed`` and then **the page decides** (D74): the entry task
        ends on ``LimbusUnknown`` whenever it reaches a page outside its own ``next``
        lists, so its failure verdict is a statement about the task's route, not about
        the screen.  One bounded read is taken in the page the action was sent from; if
        the screen moved, the action did its job and the loop carries on.  If it did not
        move, the task really is torn and the run ends with a named reason (D72).
        """
        if self.tasker is None:
            raise RuntimeError('a node plan needs a Maa tasker')
        now = time.monotonic()
        self.artifacts['heartbeat'] = now
        deadline = bounded_action(self.deadline)
        acting = {'phase': phase, 'since': now, 'node': node,
                  'page': self.state.get('page'),
                  'limit_seconds': round(deadline - now, 1)}
        self.artifacts['acting'] = acting
        try:
            verdict = run_node(self.tasker, node, deadline)
        finally:
            acting['lasted_seconds'] = round(time.monotonic() - now, 1)
        # A task the loop started itself hands the controller route back when it ends,
        # whether it succeeded or not (D86, live `packaged-mirror-20261024-022543`: the
        # entry task ended and the next click wedged the framework for 781 s).  Reads
        # started by the loop do not do this, so the moment is known here and nowhere else.
        mark = getattr(self.device, 'mark_action_ended', None)
        if mark is not None:
            mark()
        if verdict.get('error') or verdict.get('timed_out'):
            raise ActionNeverReturned(
                'the action node %s did not come back inside %.1f s (%s)'
                % (node, acting['limit_seconds'],
                   verdict.get('error') or verdict.get('verdict')))
        if not verdict.get('task_succeeded'):
            self.note('node_action_unconfirmed', node=node,
                      verdict=verdict.get('verdict'),
                      lasted_seconds=acting['lasted_seconds'],
                      page=acting['page'])
            moved = self._page_after_a_failed_node(acting['page'])
            if moved is not None:
                self.note('the_task_ended_but_the_page_moved', node=node,
                          page=acting['page'], now=moved)
                # The page moved, so the loop may keep *reading* (D74) -- but the task
                # that owned this controller was torn down, and MaaFW answers the next
                # click with `controller not found [req.controller_id=]` while the
                # Python side blocks inside the native call.  Live run
                # `packaged-mirror-20261024-010918` froze exactly there: the journal
                # stopped at that intent and the harness had to kill the process six
                # minutes later, with no watchdog line and no ending.  ``controller.id``
                # still read non-empty, which is the limit D71 could not close from the
                # outside, so the door closes from the inside instead: reads stay open,
                # input does not, and the next input names the ending.
                lost = getattr(self.device, 'note_binding_lost', None)
                if lost is not None:
                    lost(BINDING_GONE_AFTER_A_TORN_TASK)
                return verdict
            # Maa tears the task down when a node fails; the controller stops answering
            # clicks while screenshots still do (two live runs, 2026-10-23).  Ending here
            # is what turns "sits until the budget" into a named stop, and it also blocks
            # any later input through this device (D72).
            end = getattr(self.device, 'end_session', None)
            if end is not None:
                end(ActionNodeFailed.reason)
            raise ActionNodeFailed('the action node %s reported %s'
                                   % (node, verdict.get('verdict')))
        return verdict

    def _flow(self, deadline, steps, observe_only):
        """Walk the named session flow, then report its records.

        Each step waits for its own token, clicks inside that token's box, and stops
        the whole flow the moment the page does not answer. One step is one input:
        the flow never guesses a coordinate for a control it has not recognised, and
        never sends a second input to a page that did not move.
        """
        if self.controller is None:
            raise RuntimeError('a named flow needs a controller')
        return run_flow(self.tasker, self.controller, self.journal, self.directory,
                        deadline, steps, observer=self.observer,
                        registry=self.registry,
                        observe_only=observe_only or self.settings.observe_only,
                        interval=self.settings.interval, rounds=self.settings.rounds)

    # -- the loop ----------------------------------------------------------
    def _admit_capacity(self, kind, payload):
        """Native evidence admission precedes domain input intents, not receipts."""
        admit = getattr(self.device, 'before_input', None)
        if admit is None:
            return None
        now = time.monotonic()
        observation = self.artifacts.get('last_page_observation') or {}
        stamp = dict(phase='evidence_admission', since=now, page=observation.get('page'))
        self.artifacts['admitting'] = stamp
        try:
            return admit(kind, payload)
        finally:
            stamp['lasted_seconds'] = round(time.monotonic() - now, 1)

    def _step_plan(self, tick):
        """Ask for the plan, note it, and make sure its proof can be stored."""
        tick.plan = plan_step(tick.page, controls=tick.plan_controls, arrows=tick.arrows,
                         difficulty=tick.difficulty,
                         start_box=tick.record.get('start_box'),
                         auto_assign=(None if tick.repeat_assignment
                                      else self._with_switch_state(tick.record.get('auto_assign_buttons'))),
                         battle_assignment=tick.settings.battle_assignment,
                         battle_previous=tick.state.get('battle_previous'),
                         battle_assigns=tick.state.get('battle_assigns') or 0,
                         battle_pairs=tick.state.get('battle_pairs') or 0,
                         candidates=tick.candidates, candidate_index=tick.choice_index,
                         team=tick.team, reward=tick.reward, gift=tick.gift, cards=tick.cards,
                         graces=tick.graces, initial=tick.initial, check=tick.check, defeat=tick.defeat,
                         search={'mode': tick.settings.gift_search},
                         shop=tick.shop,
                         bonus={'spend': tick.state['run_settled_itself']},
                         page_detail=tick.record.get('battle_detail'),
                         preview=tick.preview)
        if tick.page=='UNKNOWN_DIALOG' and self.floor_gift_transaction is not None:
            from ...gifts.floor_gift_transaction import refusal_confirm_target
            tick.d=self.floor_gift_transaction.data;p=tick.d.get('pending') if tick.d else None
            target=refusal_confirm_target(tick.record)
            if (tick.d and tick.d['scope']==self.run_id and p and p['kind']=='refuse_owned'
                and not p.get('confirm_sent') and target):
                tick.plan=dict(page=tick.page,action='click',target=target,node=None,
                    expect=['MAP','REWARD_CARD','UNKNOWN'],advance=False,
                    reason='confirm_proven_owned_gift_refusal')
        tick.entry = {'step': tick.state['step'], 'page_before': tick.page, 'scene_before': tick.record['scene'],
                 'frame': tick.frame, 'observation': tick.record, 'plan': tick.plan, 'team': tick.team,
                 'reward': tick.reward, 'gift': tick.gift, 'cards': tick.cards, 'graces': tick.graces,
                 'initial': tick.initial, 'search': {'mode': tick.settings.gift_search},
                 'battle_assignment':tick.settings.battle_assignment,
                 'check': tick.check, 'defeat': tick.defeat, 'shop': tick.shop,
                 'bonus': {'spend': tick.state['run_settled_itself']},
                 'arrows': tick.arrows, 'candidates': tick.candidates}
        if tick.plan['action'] not in ('click', SWIPE, NODE) or tick.settings.observe_only:
            tick.entry.update(step_result(tick.plan, sent=False, before=tick.page, after=None, page=tick.page))
            tick.entry['stopped'] = ('observe_only' if tick.settings.observe_only
                                else tick.plan['reason'])
            # A refusal that says the reading is missing can be the frame's fault rather
            # than the page's: live build/window-run86.json refused the picked skill check
            # because the frame it settled on was the roll's transition, and Commence
            # arrived on the next one. Looking again costs one interval, sends no input,
            # and page_tries bounds it.
            # D34: a missing control is a *class* of refusal, not 46 page-specific
            # endings.  An anchor miss is exactly as re-readable as a `no_...`
            # reading miss -- the frame may have settled mid-transition and the
            # button arrived on the next one -- so it spends the same bounded
            # reading retry instead of ending the run.  `page_tries` still bounds
            # it, and nothing is sent while we look again.
            retry_reading = reread_allowed(
                tick.plan, attempts=tick.state['page_attempts'],
                tries=tick.settings.page_tries, observe_only=tick.settings.observe_only)
            if (map_dispatch.is_map(tick.page) and not tick.candidates
                    and not tick.settings.observe_only
                    and int(tick.state.get('map_blank_retries', 0)) < 2):
                tick.state['map_blank_retries'] = int(tick.state.get('map_blank_retries', 0)) + 1
                retry_reading = True
            self.artifacts['steps'].append(tick.entry)
            if retry_reading:
                tick.state['page_attempts'] += 1
                tick.entry['stopped'] = 'page_reading_retried'
                self.note('window_page_retry', reason=tick.plan.get('reason'),
                          attempt=tick.state['page_attempts'],
                          **({'anchor': tick.plan['anchor']} if tick.plan.get('anchor') else {}))
                time.sleep(tick.settings.interval)
                return self._result(tick.page, tick.plan.get('target'), False, None, waiting=True)
            if tick.settings.observe_only and tick.state['step'] + 1 < tick.settings.steps:
                tick.state['step'] += 1
                time.sleep(tick.settings.interval)
                return self._result(tick.page, tick.plan.get('target'), False, None, waiting=True)
            return self._result(tick.page, tick.plan.get('target'), False, tick.entry['stopped'], done=True)
        self._page_checkpoint(tick.record, tick.plan)
        admission=self._admit_capacity('plan', (tick.plan['action'], tick.plan.get('target') or tick.plan.get('node')))
        refreshed=self._capacity_reobserve(admission,tick.entry,tick.plan)
        if refreshed is not None:
            self.artifacts['steps'].append(tick.entry)
            return refreshed
        return None

    def _step_book_intent(self, tick):
        """Write down what is about to be pressed, before it is pressed."""
        decided = self._step_book_choice(tick)
        if decided is not None:
            return decided
        self._step_book_purchase(tick)
        return None

    def _step_book_choice(self, tick):
        """Graces, gifts, the Hard switch, the theme pack and the team order."""
        if tick.plan.get('reason')==SHOP_LEAVE_REASON:
            if tick.state.get('shop_leaves',0)>=SHOP_LEAVE_TRIES:
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,tick.plan,'shop_could_not_be_left')
                return self._result(tick.page,None,False,stopped,done=True)
            tick.state['shop_leaves']=tick.state.get('shop_leaves',0)+1
        if tick.plan.get('reason')=='dungeon_team_confirm_brings_the_chosen_team_in' and self.store is not None:
            self.store.entry_intent(self.run_id,tick.team['selected'],frame_file(tick.directory))
        if tick.plan.get('reason')=='the_level_warning_proceeds_with_the_rotation_team' and self.store is not None:
            self.store.entry_warning_intent(self.run_id,frame_file(tick.directory))
        if tick.page=='STAR_GRACES' and (tick.plan.get('detail') or {}).get('card') and tick.transaction is not None:
            card=tick.plan['detail']['card']
            tick.transaction.intent(card,tick.board['costs'][card-1],tick.available,frame_file(tick.directory),
                               stock=int(tick.state.get('grace_stock_room') or 0))
        if tick.page=='INITIAL_GIFTS' and (tick.initial or {}).get('gift'):
            g=tick.initial['gift'];self.initial_transaction.intent(g['row'],g['title'],tick.count,frame_file(tick.directory))
        if tick.page=='GIFT_PICK' and (tick.gift or {}).get('title'):
            # Whether the card was a known duplicate explains a substituted receipt.
            picked=next((o for o in (tick.floor_offers or []) if o.title==tick.gift['title']),None)
            self.floor_gift_transaction.intent(tick.gift['title'],
                dict(chosen=tick.gift['chosen'],required=tick.gift['required']),frame_file(tick.directory),
                owned=bool(picked is not None and picked.owned))
        if tick.plan.get('reason')=='refuse_proven_owned_single_free_gift':
            self.floor_gift_transaction.refuse_owned(tick.floor_offers,
                dict(chosen=tick.gift['chosen'],required=tick.gift['required']),frame_file(tick.directory))
        if tick.plan.get('reason')=='confirm_proven_owned_gift_refusal':
            self.floor_gift_transaction.refusal_confirm_intent(self.run_id,frame_file(tick.directory))
        if tick.plan.get('reason')=='select_takes_the_picked_floor_gifts':
            self.floor_gift_transaction.commit(frame_file(tick.directory))
        if tick.floor_receipt and not tick.receipt_booked:
            # Only an outstanding commit expects a receipt, and never a page that has
            # just booked one above: this reader is a loose middle-band text match, so
            # the encounter reward page prints '2~3 E.G.O Gift' straight into it. An
            # intent the transaction cannot prove stops the run before any input.
            pending=(self.floor_gift_transaction.data or {}).get('pending') or {}
            if pending.get('kind')=='commit':
                try:
                    self.floor_gift_transaction.receipt_intent(tick.floor_receipt,frame_file(tick.directory),
                                                               on_notice_page=(tick.page=='GIFT_GET'))
                except ValueError as error:
                    tick.entry.update(passed=False,reason=str(error),
                                 stopped='unverified_floor_gift_receipt_intent')
                    self.artifacts['steps'].append(tick.entry)
                    return self._result(tick.page,None,False,tick.entry['stopped'],done=True)
        if tick.page=='GIFT_GET' and tick.state.get('initial_receipt'):
            from ...common.storage import write_json
            self.initial_transaction.data['receipt_pending']=tick.state['initial_receipt']
            write_json(self.initial_transaction.path,self.initial_transaction.data)
        if tick.plan.get('reason')=='enable_hard_on_proven_floor_one':
            from ...common.storage import write_json
            write_json(self._hard_switch_path(),dict(scope=self.run_id,pending=dict(before='normal',requested='hard',
                proof=str(frame_file(tick.directory)),attempts=hard_presses(tick.progress)+1)))
        if tick.plan.get('reason')=='the_floor_theme_pack_is_pulled_down_to_be_taken':
            # The floor on screen is being chosen now; a selection recorded by a dead
            # attempt for this same floor is history, not a reason to stop the launch.
            if self.theme_transaction.rebase_visible(self.run_id):
                self.note('theme_selection_rebased',floor=tick.theme_choice['floor'])
            self.theme_transaction.intent(self.run_id,tick.theme_choice['floor'],tick.theme_choice['name'],frame_file(tick.directory),
                                          unrecorded=bool(tick.theme_choice.get('new')))
        if tick.page=='PRE_BATTLE_TEAM' and tick.plan.get('reason') in ('clear_inherited_participant_order_before_saved_deployment','team_card_joins_the_next_unpicked_identity'):
            kind='clear' if tick.plan['reason'].startswith('clear_inherited') else 'card'
            if kind=='clear' and tick.team.get('reset_reopen_required'):
                path=frame_file(tick.directory)
                proof=dict(frame=str(path),record_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    image_sha256=tick.record.get('image_sha256'),participants=list(tick.team['participants']),
                    numbers=list(tick.team['numbers']))
                self.deployment_transaction.reserve_clear_reopen(self.run_id,tuple(tick.team['participants']),tick.team['numbers'],proof)
                self.note('deployment_reset_reopen_intent',proof=proof,
                          attempt=self.deployment_transaction.data['pending']['reopen_count'])
            else:
                tick.detail=tick.plan.get('detail') or {}
                self.deployment_transaction.intent(kind,tuple(tick.team['participants']),tick.detail.get('card_index'),
                                                   then=tick.detail.get('then') or ())
        return None

    def _step_send(self, tick):
        """Send the one input this step planned."""
        tick.state.setdefault('clicks', {})[tick.page] = dict(reason=tick.plan.get('reason'), at=time.monotonic())
        from ...battle.battle_chrome import remember as remember_battle_spot
        remember_battle_spot(tick.state.setdefault('battle_spots', {}), tick.plan)
        tick.delay = random.randint(350, 750)
        if tick.plan['action'] == NODE:
            self._step_send_node(tick)
        elif tick.plan['action'] == SWIPE:
            self._step_send_drag(tick)
        else:
            decided = self._step_send_click(tick)
            if decided is not None:
                return decided
        self._step_sent(tick)
        return None

    def _step_send_node(self, tick):
        """A node of the pipeline does the pressing."""
        self.note('window_intent', page=tick.page, node=tick.plan['node'],
                  reason=tick.plan['reason'], delay_ms=tick.delay)
        if self.tasker is None:
            raise RuntimeError('a node plan needs a Maa tasker')
        self._act(tick.plan['node'])

    def _step_send_drag(self, tick):
        """Drag from inside the planned box to its target."""
        # A drag's start point is jittered inside its anchored box just like a click,
        # and its end point is jittered around the anchored pull target (``to`` is a
        # point, not a box); MuMu only ever sees Maa's simulated touch.
        start = inset_box(tuple(tick.plan['target']), .3)
        tick.point = (random.randint(start[0], start[0] + max(1, start[2])),
                 random.randint(start[1], start[1] + max(1, start[3])))
        target_x, target_y = (int(value) for value in tick.plan['to'])
        drop = (target_x + random.randint(-8, 8), target_y + random.randint(-8, 8))
        duration = int(tick.plan.get('duration_ms') or 600)
        self.note('window_intent', page=tick.page, target=list(tick.plan['target']),
                  reason=tick.plan['reason'], point=list(tick.point), swipe_to=list(drop),
                  duration_ms=duration, delay_ms=tick.delay)
        self.device.swipe(tick.point[0], tick.point[1], drop[0], drop[1], duration)

    def _step_send_click(self, tick):
        """Press near the middle of the planned box."""
        box = inset_box(tuple(tick.plan['target']), .3)
        x, y, w, h = box
        # A click lands near the box's centre, not anywhere inside it (D438).  The
        # battle's START dial accepts only its middle: frame `-205402` kept
        # `turn_submitted: false` across eight inputs with points drawn from the whole
        # 86x79 box, while one adb tap on the centre advanced the turn (diff 10.14).
        _jx = max(1, int(round(w * 0.15)))
        _jy = max(1, int(round(h * 0.15)))
        _cx, _cy = x + w // 2, y + h // 2
        tick.point = (random.randint(_cx - _jx, _cx + _jx),
                 random.randint(_cy - _jy, _cy + _jy))
        if map_dispatch.is_progress_action(tick.plan):
            tick.state['map_resume_attempted']=dict(frame=tick.record.get('frame'),
                image_sha256=tick.record.get('image_sha256'))
            self.note('map_resume_recovery_reserved',attempt=1,maximum=1,
                hypothesis=True,frame=tick.record.get('frame'),frame_ref=tick.record.get('frame_ref'),
                input_sent=False)
        self.note('window_intent', page=tick.page, target=list(tick.plan['target']),
                  reason=tick.plan['reason'], point=list(tick.point), delay_ms=tick.delay,
                  expect=list(tick.plan.get('expect') or []),
                  target_role=tick.plan.get('target_role'), control_id=tick.plan.get('control_id'))
        if tick.plan.get('reason') == 'the_saved_team_is_selected_on_the_board':
            # Bounded: a header that has not cycled in SELECT_TEAM_TRIES presses is a
            # page the loop cannot fix from here, and the window refuses it instead
            # (D117).  The count lives beside the page so leaving it forgets it.
            tick.state['preset_tries'] = int(tick.state.get('preset_tries') or 0) + 1
        # Inert: when the click went out, and how many events preceded it. A later
        # round can ask `click_trace.classify` with these two numbers; nothing here
        # changes what gets clicked or when the run stops.
        # The click a label can be earned from: this is where input actually goes
        # out. It used to be remembered only on the retry branch, so a run whose
        # clicks all worked recorded no click verdicts at all.
        if map_dispatch.is_node_action(tick.plan):
            decided = self._step_mark_node_click(tick)
            if decided is not None:
                return decided
        self._clicked_at = time.monotonic()
        self._notes_at_click = self._note_count
        # Bracket the dispatch in a side channel.  A native crash (`access violation
        # reading 0xFFFFFFFFFFFFFFFF`, evidence/runtime/packaged-mirror-20261023-044354)
        # says nothing about which call died, and the maafw log for that run shows the
        # controller destroyed in the same second with no pipeline failure before it.
        # This cannot go through `note()`: `step()` returns the last noted event and
        # every caller reads it, so an extra event would change that contract (that is
        # exactly what `db6c9ba` reverted).  A file the run grows line by line keeps the
        # event stream intact and still survives a hard crash.
        def _bracket(phase):
            try:
                with (Path(tick.directory) / 'input-bracket.jsonl').open('a', encoding='utf-8') as handle:
                    handle.write(json.dumps(dict(phase=phase, page=tick.page,
                                                 target=list(tick.point),
                                                 reason=tick.plan.get('reason')),
                                            ensure_ascii=False) + '\n')
            except OSError:
                pass
        _bracket('begin')
        if not map_dispatch.is_node_action(tick.plan) or self._map_click_allowed(tick.point):
            self.device.click(*tick.point)
            # A plan may name further presses for the same step (the rest of a
            # saved deployment order); they go out in order, one settle read after.
            for extra in (tick.plan.get('detail') or {}).get('then_points') or ():
                time.sleep(BURST_GAP)
                self.device.click(int(extra[0]), int(extra[1]))
                self.artifacts['clicks_sent'] += 1
            if tick.plan.get('control_id')=='resume.resume_button' and tick.state.get('map_resume_attempted'):
                tick.state['map_resume_return_pending']=True
            if tick.event_result_page:
                tick.state['event_result_dispatched']=True
        _bracket('end')
        return None

    def _step_sent(self, tick):
        """The input is out: count it, and remember what was bought or clicked."""
        if page_vocabulary.is_battle_hud(tick.page) and tick.point is not None:
            # D103: the skill-detail overlay is opened by clicking a skill card and
            # closed by clicking the same card again. Measured over the retained
            # archive: 52 of 52 dismissals at the anchored empty-board point left the
            # page on `BATTLE_TIP`, so the toggle -- not the board -- is the way out.
            tick.state['battle_tip_from'] = [int(tick.point[0]), int(tick.point[1])]
        self.artifacts['clicks_sent'] += 1
        # When the input left, for the pause that follows a step: `interval` is the
        # spacing between the loop's own actions, and the settle reads after the
        # click are part of that spacing already (D93).
        self.artifacts['input_at'] = time.monotonic()
        self.artifacts['last_step_sent'] = True
        if tick.plan.get('reason') in ('buying_the_gift_the_gift_plan_asked_for',
                                  'spending_the_coins_this_visit_would_carry_out_on_the_shelf'):
            # The price is booked as spent the moment the click goes out: a purchase
            # the shop answers with its own question is still a purchase this run has
            # committed the currency to, and the next shop frame must not offer it
            # again after a refresh brings the same name back.
            bought = dict((tick.plan.get('detail') or {}), step=tick.state['step'],
                          frame=frame_file(tick.directory).name, point=None if tick.point is None else list(tick.point))
            self.note('shop_purchase_sent', gift=bought.get('name'), price=bought.get('price'),
                      why=bought.get('why'), currency=bought.get('currency'),
                      point=bought['point'],receipt_verified=False)
        elif tick.plan.get('reason') == 'refreshing_the_shelf_for_the_gift_the_plan_wants':
            tick.state['shop_refreshes']=tick.shop_tx.refreshes_used(self.run_id,tick.shop_tx.data['current_visit'])
            self.note('shop_shelf_refreshed', cost=(tick.plan.get('detail') or {}).get('cost'),
                      refreshes_used=tick.state['shop_refreshes'])
        elif tick.plan.get('control_id') == 'shop.confirm_purchase':
            self.note('shop_purchase_confirmed', point=None if tick.point is None else list(tick.point))
        elif tick.notice_ack is not None:
            # The notice's Confirm has gone out once.  The receipt is still unproven: only
            # the returning shelf's exact coin delta and complete offer list may clear it,
            # and no run state here may treat this click as payment.
            self.note('shop_notice_input_sent',target=list(tick.notice_ack),receipt_pending=True,
                      receipt_owner='returning_shelf_coin_delta_and_removed_offer')
        if map_dispatch.is_node_action(tick.plan) and tick.plan.get('target') is not None:
            # Whether or not the click opened anything, that spot has had its turn:
            # live run build/window-run76.json opened the same gift tray eight times
            # because a click that did open something was never remembered.
            tick.state['map_progress'].note_click(tick.plan['target'])
            if tick.state.get('map_pending') not in (None, list(tick.plan['target'])):
                # Two clicks planned before one page settled would leave the first one
                # unjudged, and an unjudged click cannot reach the refusal streak that
                # decides a suspended exploration (3 intents produced 1 verdict live).
                # Superseded, not rejected (D115): the board was re-read and offered a
                # different target, so the page staying on the map is not evidence about
                # this click. Counting it drove `map_refused_streak` to three off the
                # loop's own re-planning and sent a live run out of its exploration
                # (`packaged-mirror-20261024-102349`).
                self._map_verdict( target=tick.state['map_pending'], page=tick.page,
                          outcome='superseded', frame=tick.state.pop('map_click_frame', None),
                          reason='a_new_target_replaced_this_one_before_the_page_settled')
            tick.state['map_pending'] = list(tick.plan['target'])
            tick.state['map_pending_relative'] = map_dispatch.relative_destination(tick.record, tick.plan['target'])
            tick.state['map_pending_expect'] = list(tick.plan.get('expect') or [])
            tick.state['map_acted_once'] = True
            tick.state['map_pending_kind'] = (self.state.get('map_candidate_kinds') or {}).get(
                box_key(tick.plan['target']))
            kept = tick.record.get('frame') or frame_file(tick.directory)
            tick.state['map_click_frame'] = Path(kept).name if kept else None
        tick.entry.update(click_point=None if tick.point is None else list(tick.point), delay_ms=tick.delay)

    def _step_confirm(self, tick):
        """Look until the page answers the input, and write the step's result."""
        time.sleep(tick.delay / 1000)
        self._step_await_answer(tick)
        if tick.page=='DUNGEON_TEAM' and tick.settled_page!='DUNGEON_TEAM':tick.state['entry_reconciled']=False
        tick.entry.update(page_after=tick.settled_page, settled=tick.settled,
                     scene_after=tick.settled['scene'],
                     reads_failed=tick.reads_failed)
        if tick.settled_page not in (None, 'MAP', 'UNKNOWN'):
            # The step landed off the map, so this map visit is over and its spots may
            # be walked again when the page comes back: live window build/
            # window-run-continue-4.json returned from the event behind the "?" node to
            # the same map, where that node was still the forward step.
            tick.state['map_progress'].leave()
        tick.entry.update(step_result(tick.plan, sent=True, before=tick.page, after=tick.settled_page,
                                 page=tick.settled_page,
                                 frame_changed=(tick.settled.get('image_sha256')
                                                not in (None, tick.before_sha))))
        if not (tick.plan.get('expect') or ()):
            # The input just sent states no successor set, so `step_result` above could
            # only ever agree: for these words (28 at 2026-10-23, declared in
            # `pages.PLANS_WITHOUT_PROOF`) a swallowed tap and a landed one look the
            # same until the run wedges.  Journal every one of them -- with the page it
            # was sent on and the word that justified it -- so a later round can measure
            # how often they land instead of guessing a successor set.
            self.note('input_without_a_proof', page=tick.page, reason=tick.plan.get('reason'),
                      target=tick.plan.get('target') or tick.plan.get('node'))
        if tick.page=='MAP' and tick.settled_page=='UNKNOWN':
            tick.entry.update(passed=False,reason='map_successor_unidentified_after_wait')

    def _step_await_answer(self, tick):
        """Look at the page after the input until it answers, or the looks run out."""
        tick.settled, tick.settled_page = None, None
        tick.before_sha = tick.record.get('image_sha256')
        # The floor theme pack is pulled down into the floor and the game answers with a
        # black loading frame before the map is drawn, so that one step reads its
        # successor on the unknown budget instead of the ordinary settle rounds. Live
        # evidence/runtime/window-20261012-021508: the drag was sent at 02:17:11 and
        # frame-0020 (02:17:13) is that empty frame with no text at all, while the next
        # live probe found the game already on MAP — so the run had stopped on a page
        # that was merely still loading.
        patient = tick.plan.get('reason') == 'the_floor_theme_pack_is_pulled_down_to_be_taken'
        settle_budget = max(1, tick.settings.unknown_rounds if patient else
                            min(6,tick.settings.unknown_rounds) if tick.page=='MAP' else tick.settings.rounds)
        # A plan may say how much confirmation its input needs.  A mode toggle changes the
        # board's selection and not the page, so the settle rounds after it read the same
        # frame; the plan's own bound is a ceiling on the page budget, never a raise
        # (live `packaged-mirror-20261024-082246`, D108).
        settle_budget = min(settle_budget, max(1, int(tick.plan.get('settle_rounds') or settle_budget)))
        from ...gifts.floor_gift_transaction import refusal_fade_rounds, refusal_page_still_fading
        settle_budget = max(settle_budget, refusal_fade_rounds(tick.plan.get('reason')))
        map_successor_reads=0
        unreadable_rounds=0      # consecutive failed reads: what the small budget counts
        tick.reads_failed=0           # how many this step lost, for the step record
        for index in range(settle_budget):
            if index:
                time.sleep(tick.settings.interval)
            # The read after an input is the one that wedged: name it in the breadcrumb
            # the watchdog writes down, so a silent stop says *this* call and not "observe".
            try:
                tick.settled = self._observe(phase='settle')
            except ReadNeverReturned as error:
                # D59: the input is already out, so ending the step here would forfeit a
                # run whose click has landed.  This round produced no frame; the page is
                # unreadable for this round only, and both the settle budget and the run
                # deadline still bound how many rounds that can happen.
                #
                # D60: they are not the same bound.  The page budget counts rounds that
                # produced a frame and did not change it; a read that never came back is
                # a device event, and a device that failed once usually fails again -- at
                # the read window, thirty patient rounds is nine hundred seconds of a
                # four hundred second budget.  A frame that is only still loading answers
                # within a round or two, so this budget stays small and counts *consecutive*
                # failures: a round that read something clears it.
                unreadable_rounds=unreadable_rounds+1
                tick.reads_failed=tick.reads_failed+1
                reading=self.artifacts.get('reading') or {}
                self.note('settle_read_never_returned', page=tick.page, round=index + 1,
                          reason=error.reason, detail=str(error)[:160],
                          seconds=reading.get('lasted_seconds'),
                          limit_seconds=reading.get('limit_seconds'),
                          consecutive=unreadable_rounds, reads_failed=tick.reads_failed,
                          budget=tick.settings.unreadable_rounds)
                tick.settled = self._unreadable_frame(tick.before_sha)
                tick.settled_page = 'UNKNOWN'
                if unreadable_rounds > tick.settings.unreadable_rounds:
                    # The step stops asking and leaves the page unreadable, which the
                    # unknown budget already owns; this is not an ending.
                    break
                continue
            unreadable_rounds=0
            tick.settled_page = resolve_scene(self.registry, tick.directory, tick.settled)
            if tick.page=='MAP' and tick.settled_page in ('MAP','UNKNOWN'):
                # A fading map or hover animation is not an opened node.
                map_successor_reads=map_successor_reads+1 if tick.settled_page=='MAP' else 0
                # D184: one read is enough to know the page kept its name.  The second
                # read used to prove "not a fading map", but the click's own verdict is
                # settled by the *next* step's read since D76 (`_resolve_map_click`), so
                # the in-step second read bought nothing and cost one observer call per
                # map input -- 115 of them in the 106 current-era runs.
                if map_successor_reads>=1:break  # The map kept its name: hand the verdict on.
                continue
            if patient and tick.settled_page=='MAP':
                from ..theme_vision import ThemeCatalog
                header=map_header([Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])],tick.settled.get('size') or (1920,1080))
                if not self.theme_transaction.matches(self.run_id,header,ThemeCatalog(ROOT/'assets/resource/base')):
                    self.note('theme_successor_read_retry',attempt=index+1,input_sent=False,
                              expected=self.theme_transaction.data['pending'])
                    continue
            if refusal_page_still_fading(tick.plan.get('reason'), tick.settled_page):
                self.note('floor_gift_refusal_page_fading', round=index + 1, frame=tick.settled.get('frame'),
                          input_sent=False)
                continue
            if tick.settled_page not in (tick.page, 'UNKNOWN'):
                break
            # A tutorial card keeps the same page label but changes the pixels, so a
            # changed frame is the only evidence that the click landed.
            # Select can first show CONNECTING on the same gift offer. That pixel
            # change is not a named GET receipt; spend the remaining read-only
            # settle rounds without sending Select again.
            awaiting_gift_receipt = tick.plan.get('reason') == 'select_takes_the_picked_floor_gifts'
            # The pixel rule is about the page the run came from keeping its label; a
            # changed frame on a page it cannot name is a page still loading, not a
            # landed successor, so waiting continues under the budget above (the floor
            # theme pull answers with exactly that empty frame).
            if (not awaiting_gift_receipt and not patient
                    and tick.settled_page == tick.page
                    and tick.settled.get('image_sha256') not in (None, tick.before_sha)):
                break

    def _step_book_outcome(self, tick):
        """Book what the answer proves."""
        self._step_book_picks(tick)
        self._step_book_receipts(tick)
        decided = self._step_book_team(tick)
        if decided is not None:
            return decided
        self._step_book_progress(tick)
        return None

    def _step_book_progress(self, tick):
        """Retries, cards and an answer nobody expected."""
        tick.detail = tick.plan.get('detail') or {}
        if tick.entry['passed'] and tick.detail.get('slot'):
            # The loadout slot has been sent; the next step on this page must fall
            # through to Confirm instead of pressing the same slot again.
            tick.state['team_slot_picked'] = tick.detail['slot']
        if tick.entry['passed'] and tick.plan.get('reason') == 'the_wiped_stage_is_picked_for_a_retry':
            # The retry row is highlighted; the next step on this dialog sends its own
            # Confirm, and no further row is picked.
            tick.state['defeat_row_sent'] = True
        if tick.entry['passed'] and tick.plan.get('defeat_accept'):
            # The accept row is highlighted and the next step on this dialog sends its
            # Confirm; after that Confirm nothing more is owed here.
            tick.state['defeat_accept_sent'] = tick.plan['defeat_accept'] == 'row'
        if tick.entry['passed'] and tick.plan.get('reason') == 'the_retry_is_confirmed_and_the_stage_starts_over':
            # One retry is now committed; the budget counts finished retries.
            tick.state['defeat_attempts'] += 1
            tick.state['defeat_row_sent'] = False
        if tick.entry['passed'] and tick.detail.get('card'):
            # That grace is paid for; the next step buys the next affordable card.
            tick.state['grace_bought'].add(tick.detail['card'])
        if not tick.entry['passed'] and tick.entry['reason'] == 'unexpected_successor':
            # Live run build/window-run36 pressed To Battle! on a full 12/12 team page,
            # and the settle loop still read PRE_BATTLE_TEAM while the game had already
            # moved into the battle: the successor arrives after the transition, so one
            # more observation decides whether the input was swallowed or the frame was
            # merely early. No second input is sent.
            time.sleep(tick.settings.interval)
            late = self._observe()
            late_page = resolve_scene(self.registry, tick.directory, late)
            if late_page != tick.page:
                tick.entry.update(page_after=late_page, settled=late,
                             scene_after=late['scene'], late_observation=True)
                tick.entry.update(step_result(tick.plan, sent=True, before=tick.page, after=late_page,
                                         page=late_page,
                                         frame_changed=(late.get('image_sha256')
                                                        not in (None, tick.before_sha))))
                if tick.page=='MAP' and late_page=='UNKNOWN':
                    tick.entry.update(passed=False,reason='map_successor_unidentified_after_wait')
                elif tick.page=='MAP':
                    # 点完之后到了**另一页**（商店、礼物、事件…）：那是前进，不是失败（D363）。
                    # 之前的判定把它当 `unexpected_successor` 直接收场，正是“路径失败就停”
                    # 最典型的一种：地图上唯一合法输入把运行带到了下一页，而循环说“不像我猜的”。
                    tick.entry.update(passed=True,reason='the_map_moved_the_run_to_another_page')
                    self.note('map_successor_elsewhere', from_page=tick.page, to=late_page)
        if self.store is not None and not tick.settings.observe_only:
            if settle_entry_successor(self.store,self.run_id,
                    page=tick.entry.get('page_after') or tick.page,proof=frame_file(tick.directory)):
                self.note('entry_successor_observed',page=tick.entry.get('page_after') or tick.page,input_sent=False)

    def _capacity_reobserve(self,admission,entry,plan):
        """Storage work invalidates any unsent plan, including title login."""
        state=self.state;page=plan['page'];directory=self.directory
        if isinstance(admission,dict) and admission.get('storage_maintenance'):
            attempt=int(state.get('capacity_reobservations',0))+1
            state['capacity_reobservations']=attempt
            self.note('capacity_plan_discarded',kind='plan',attempt=attempt,input_sent=False,
                      before_frame=admission['before_frame'],
                      before_json_sha256=admission['before_json_sha256'],
                      before_image_sha256=admission['before_image_sha256'],
                      capacity_sequence=admission['capacity_sequence'])
            entry.update(step_result(plan,sent=False,before=page,after=None,page=page))
            entry.update(passed=False,handled_retry=attempt<=3,storage_reobserve_attempt=attempt)
            if attempt>3:
                entry['stopped']='evidence_capacity_unavailable_before_input'
                return self._result(page,plan.get('target'),False,entry['stopped'],done=True)
            # This plan was never submitted. Storage work finishes before a new
            # native observation; it cannot refresh old coordinates or quotes.
            if getattr(self.journal, 'history_maintenance', True):
                from ...evidence.capture_retention import prune_discarded_plan
                prune_discarded_plan(directory,admission['before_frame'])
            return self._result(page,None,False,None,waiting=True)
        state['capacity_reobservations']=0
        return None
