"""The team page and the battle: the saved order, the start, and a lost fight."""
from __future__ import annotations

import cv2
import hashlib
import numpy as np
import time
from pathlib import Path

from ...common.runtime_paths import ROOT
from ...report.player_log import step_line
from ...screen import pages as page_vocabulary
from ...screen.vision import Text
from ..frames import frame_file, latest_frame
from ..loop_limits import (
    BATTLE_PAGES, DEPLOYMENT_PENDING_WAITS, SUBMIT_IGNORED_ATTEMPTS, battle_progress, submit_was_ignored)
from ..page_facts import pre_battle_identity_evidence, team_state, team_verdict
from ..run_records import record_ledger_event
from ..run_wiring import expire


class TeamSteps:
    """The team page and the battle: the saved order, the start, and a lost fight."""

    def _assign_already_sent(self, record):
        """True when this turn already got its auto-assignment.

        Measured on `packaged-mirror-20261024-195529`: 23 assignments for 12 submitted
        turns, up to 15 under one turn signature.  The reassignment cannot change
        anything -- the board's assignment is per turn -- so the second one is spent
        reading a board that is already assigned.  The turn badge (D113/D156) is what
        says "this is still the same turn".
        """
        signature = (record or {}).get('turn_signature')
        # A badge crop that never changes is not reading the badge: on
        # `packaged-mirror-20261025-014906` every battle frame carried the identical
        # 64-value vector, so "same signature" was true for the whole fight and this
        # method suppressed the assignment on an unassigned board -- the submit then
        # did nothing and the run stopped on the battle clock 32 s later.  A signal has
        # to have distinguished two turns at least once before its "no change" counts.
        known = self.state.setdefault('turn_signatures', set())
        if signature:
            known.add(tuple(signature))
        seen = self.state.get('assign_signature')
        if not signature or seen is None or len(known) < 2:
            return False
        return list(seen) == list(signature)

    def _turn_signal(self, page, record):
        """D113: the battle badge says whether the turn advanced, without any OCR.

        Measured on `evidence/runtime/packaged-mirror-20261024-095825`: the badge crop
        varies by <= 0.06 within one turn and by 13.56 across a turn boundary, while the
        caption's digit is not recognised at all (`turn` is None on 41 of 41 reads).  A
        new signature means the submit landed, so the pair counter D112 introduced is
        cleared by evidence instead of by hope.
        """
        from ...battle.battle_vision import turn_changed
        if not str(page or '').startswith('BATTLE'):
            return
        signature = (record or {}).get('turn_signature')
        if not signature:
            return
        before = self.state.get('turn_signature')
        if before is not None and turn_changed(before, signature):
            if int(self.state.get('battle_pairs') or 0) > 0:
                self.note('battle_turn_advanced', page=page,
                          pairs_cleared=int(self.state.get('battle_pairs') or 0))
            self.state['battle_pairs'] = 0
            self.state['battle_assigns'] = 0
            self.state['assign_signature'] = None
        self.state['turn_signature'] = signature

    def _check_team(self, team, *, page='PRE_BATTLE_TEAM'):
        """Only an explicit Teams caption may contradict the selected saved slot.

        A preset-only battle page supplies no global team identity and cannot
        replace the verified entry or the user's saved deployment preference.
        """
        verdict = team_verdict((team or {}).get('saved_team'),
                              self.store.team_slot if self.store is not None
                              else getattr(self.settings, 'team', None))
        if verdict['kind'] is not None:
            self.note(verdict['kind'] == 'verified' and 'team_verified' or 'team_mismatch',
                      page=page, word=(team or {}).get('saved_team_word'), **verdict)
        return verdict

    def _saved_team(self):
        """The saved record of the team that plays this run, or None.

        The one lookup behind every choice the team decides: starting gifts, shop, floor
        gifts and theme packs. It is read again each time, because one task plays run
        after run with different teams and the settings may change between two of them.
        A board that shows another team stops the run (`_check_team`), so the ledger's
        slot is the team in play.
        """
        from ...common.storage import ProfileStore
        return ProfileStore(self.store.path.parent/'user-team-profiles.json').team(self.store.team_slot)

    def _step_read_team(self, tick):
        """The team page: which team is shown, and which order it carries."""
        tick.state['unknown_seen'] = 0
        tick.state['unknown_since'] = None
        tick.resume_hold = False
        if tick.state.get('session_resume') and not tick.settings.observe_only:
            from ..session_resume import reconcile as resume_reconcile
            try:
                for action in resume_reconcile(self, tick.page, frame_file(tick.directory)):
                    self.note('session_resume_settled', input_sent=False, **action)
            except (ValueError, OSError) as error:
                self.note('session_resume_refused', page=tick.page, error=str(error)[:200], input_sent=False)
            tick.resume_hold = bool((tick.state.get('session_resume') or {}).get('hold'))
        if not tick.settings.observe_only and tick.page == 'TUTORIAL' and tick.sha in tick.state['tutorial_cards']:
            stopped = self._record(tick.page, tick.record, tick.frame, tick.candidates, None,
                                   'tutorial_card_repeated')
            return self._result(tick.page, None, False, stopped, done=True)
        if tick.page == 'TUTORIAL' and tick.sha:
            tick.state['tutorial_cards'].add(tick.sha)
        if tick.page in BATTLE_PAGES:
            # The battle is exempt from the repeated-plan guard because assigning and
            # submitting legitimately repeat the same two controls for many turns, but
            # it is not exempt from progress: the wave and turn readouts have to move.
            signature = (tick.record.get('wave'), tick.record.get('turn'))
            verdict = battle_progress(tick.state, signature, rounds=tick.settings.battle_rounds,
                                      frame=tick.frame,
                                      read_only_refresh=bool(tick.state.get('capacity_reobservations')))
            if verdict == 'stalled':
                stopped = self._record(tick.page, tick.record, tick.frame, tick.candidates, None,
                                       'battle_progress_stalled')
                return self._result(tick.page, None, False, stopped, done=True)
            if verdict == 'blind_long':
                waiter = dict(reason='battle_readouts_unreadable_for_a_whole_fight')
                recovered = self._recover(tick.page, tick.state, waiter, tick.candidates)
                if recovered is not None:
                    tick.state['battle_blind'] = 0
                    return recovered
                stopped = self._record(tick.page, tick.record, tick.frame, tick.candidates, None,
                                       'battle_readouts_unreadable_for_a_whole_fight')
                return self._result(tick.page, None, False, stopped, done=True)
        tick.team = team_state(tick.record, self.controls) if tick.page == 'PRE_BATTLE_TEAM' else None
        if tick.page=='DEPLOYMENT_RESET':
            tick.d=self.deployment_transaction.data if self.deployment_transaction else None
            pending=tick.d.get('pending') if tick.d else None
            tick.team={'reset_pending':bool(tick.d and tick.d['scope']==self.run_id and pending
                  and pending['kind']=='clear' and not pending.get('confirm_sent'))}
        if tick.team is not None:
            # Any page that produced a team reading is asked which saved team it
            # shows; only the pre-battle page and the deployment-reset stand-in ever
            # do, and the stand-in carries no header, so it writes nothing (D90).
            verdict = self._check_team(tick.team, page=tick.page)
            if (verdict or {}).get('kind') == 'mismatch':
                # A real TEAMS contradiction cannot silently substitute a different
                # saved build. Preset-only pages do not produce this verdict.
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,
                    'the_board_shows_a_different_saved_team_than_the_plan_deploys')
                self._detail(expected=verdict['wanted'],observed=verdict['seen'])
                return self._result(tick.page,None,False,stopped,done=True)
            tick.team['shown'] = (verdict or {}).get('seen')
        if tick.team is not None:
            from ...common.storage import ProfileStore, SINNERS
            slot = self.store.team_slot if self.store is not None else tick.settings.team
            from ...common.runtime_paths import data_directory
            saved = ProfileStore(data_directory(ROOT) / 'user-team-profiles.json').team(slot)
            if saved is not None and saved.deployment:
                tick.team['order'] = [SINNERS.index(sinner) + 1 for sinner in saved.deployment]
        if (tick.page=='PRE_BATTLE_TEAM' and tick.team is not None and not tick.team.get('order')
                and tick.team.get('numbers') and not tick.state.get('team_order_recorded')):
            # No saved order: the run follows the order the game shows for this team. What it
            # read is written down with its frame, because the settings cannot show it back.
            from ...common.runtime_paths import data_directory as _data_directory
            from ...team import team_order_record
            try:
                slot=self.store.team_slot if self.store is not None else tick.settings.team
                tick.entry=team_order_record.record(_data_directory(ROOT),slot,tick.team['numbers'],frame_file(self.directory))
            except (OSError,ValueError,TypeError):
                tick.entry=None
            if tick.entry:
                tick.state['team_order_recorded']=True
                self.note('deployment_order_read_from_game',slot=slot,order=tick.entry['order'],
                          frame=tick.entry['frame'],changed=tick.entry['changed'],input_sent=False)
                step_line(getattr(self,'journal',None),team_order_record.line(slot,tick.entry))
        return None

    def _step_read_order(self, tick):
        """The order on the page against the saved one: deploy, reset, or submit."""
        # Badges verify reuse of the saved order; they do not replace the user's
        # desired order merely because another permutation is readable.
        from ...team.team_order import order_from_badges
        read_order, read_reason = order_from_badges(tick.team.get('numbers') or ())
        if read_order is not None:
            if read_order != list(tick.team['order']):
                self.note('deployment_order_from_badges', order=read_order,
                          configured=list(tick.team['order']),
                          reason='observed_order_must_match_the_saved_order_for_reuse')
            tick.state['deployment_order_source'] = ('saved_verified_on_page'
                if read_order==list(tick.team['order']) else 'config')
        elif tick.team.get('numbers'):
            self.note('deployment_order_badges_unreadable', reason=read_reason,
                      configured=list(tick.team['order']))
            tick.state['deployment_order_source'] = 'config'

        if self.deployment_transaction is None:
            stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'deployment_transaction_or_counter_missing')
            return self._result(tick.page,None,False,stopped,done=True)
        if not tick.team.get('participants'):
            # The counter rolls up while it changes, so a frame that carries none is
            # a frame rather than a page (see _unread_deployment_retry): spend a
            # bounded round re-reading before the run gives up on the deployment.
            retry=self._unread_deployment_retry(tick.state,tick.page,'deployment_counter_not_read')
            if retry is not None:
                return retry
            stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'deployment_transaction_or_counter_missing')
            return self._result(tick.page,None,False,stopped,done=True)
        try:
            availability=tick.team.get('availability')
            if availability:
                if hashlib.sha256(frame_file(tick.directory).with_suffix('.png').read_bytes()).hexdigest()!=tick.record.get('image_sha256'):
                    raise ValueError('Deployment availability frame bytes differ')
                availability=dict(availability,frame=str(frame_file(tick.directory)),image_sha256=tick.record.get('image_sha256'))
            if tick.team['participants'][1]!=len(tick.team['order']) and not tick.team.get('unavailable'):
                retry=self._unread_deployment_retry(tick.state,tick.page,'deployment_availability_not_read')
                if retry is not None:return retry
            pending=self.deployment_transaction.data.get('pending') if self.deployment_transaction.data else None
            if pending and self.deployment_transaction.data['scope']==self.run_id:
                if pending['kind']=='clear' and tick.team['participants'][0]==0:
                    self.deployment_transaction.observe(tuple(tick.team['participants']))
                elif pending['kind']=='card' and pending.get('then'):
                    landed=self.deployment_transaction.observe_burst(tuple(tick.team['participants']),tick.team['states'])
                    self.note('deployment_burst_booked',landed=landed,
                              participants=list(tick.team['participants']),input_sent=False)
                elif (pending['kind']=='card' and tick.team['participants'][0]==pending['before']+1
                      and tick.team['states'][pending['card']-1] in ('selected','backup')):
                    self.deployment_transaction.observe(tuple(tick.team['participants']))
                elif (pending['kind']=='card' and pending.get('before')==0
                      and tuple(tick.team['participants'])==(pending['capacity']-1,pending['capacity'])
                      and tick.team['states'][pending['card']-1] not in ('selected','backup')):
                    # The page had not shown the saved team yet when the card was
                    # clicked; the whole board now says what the click really did.
                    self.deployment_transaction.reconcile_toggled_off(self.run_id,
                        tuple(tick.team['participants']),tick.team['states'],str(frame_file(tick.directory)))
                    self.note('deployment_click_took_a_card_off_a_loaded_team',card=pending['card'],
                              participants=list(tick.team['participants']),input_sent=False)
                elif pending['kind']=='card' and pending['card'] in tick.team.get('unavailable',[]):
                    self.deployment_transaction.reconcile_unavailable(self.run_id,tuple(tick.team['participants']),
                                                                     tick.team['unavailable'],availability)
                    self.note('deployment_unavailable_attempt_reconciled',card=pending['card'],proof=availability)
            tick.team.update(self.deployment_transaction.prepare(self.run_id,tick.team['order'],
                tuple(tick.team['participants']),tick.team.get('numbers'),tick.team.get('unavailable',[]),availability))
            if tick.team.get('order_uncertain'):
                retry=self._unread_deployment_retry(tick.state,tick.page,'deployment_order_digits_incomplete')
                if retry is not None:return retry
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'deployment_order_digits_incomplete_after_retries')
                return self._result(tick.page,None,False,stopped,done=True)
        except ValueError as error:
            text=str(error)
            if text=='Unverified deployment input remains pending':
                # The input went out and the page still looks like it did: what is
                # pending is the *verification*, not a decision. Ending the run here
                # costs everything after the deployment (`packaged-mirror-20261024-
                # 105501` stopped at 35 s on the first deployment it clicked), so the
                # loop waits a bounded number of reads for the page to answer and only
                # then names the pending input (D116).
                tick.waited=int(tick.state.get('deployment_pending_waits') or 0)+1
                tick.state['deployment_pending_waits']=tick.waited
                if tick.waited<=DEPLOYMENT_PENDING_WAITS:
                    self.note('deployment_input_awaiting_verification', page=tick.page,
                              waits=tick.waited, limit=DEPLOYMENT_PENDING_WAITS)
                    return self._result(tick.page,None,False,None,waiting=True,
                                        pause=self.settings.transition_interval)
                tick.state['deployment_pending_waits']=0
            stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,text)
            return self._result(tick.page,None,False,stopped,done=True)
        return None

    def _step_read_defeat(self, tick):
        """The dungeon team, a lost battle, and a skill question still open in the shop."""
        if tick.page == 'DUNGEON_TEAM':
            from ...team.team_vision import selected_saved_team
            # A click is intent; the fresh TEAMS header proves which slot is selected.
            tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
            tick.team = {'wanted': self.store.team_slot if self.store is not None
                    else tick.settings.team,
                    'selected': selected_saved_team(tick.texts,tick.record.get('size') or (1920,1080))}
        else:
            tick.state['team_slot_picked'] = None
        tick.defeat = None
        if tick.page == 'BATTLE_DEFEAT':
            # A wipe is the one page where the run's survival is decided. The row is
            # sent once, then its own Confirm; a retry is counted only when that Confirm
            # has landed, so --defeat-tries counts finished retries and a retry in
            # flight is never cut in half. Once the tries are spent nothing is sent at
            # all and the decision goes back to the player, unless --defeat-accept.
            spent = (not tick.state['defeat_row_sent']
                     and tick.state['defeat_attempts'] >= max(1, tick.settings.defeat_tries))
            tick.defeat = {'row_sent': tick.state['defeat_row_sent'], 'spent': spent,
                      'accept': bool(tick.settings.defeat_accept),
                      'accept_sent': bool(tick.state.get('defeat_accept_sent'))}
            if spent:
                self.note('window_defeat', page=tick.page, retries=tick.state['defeat_attempts'],
                          sent=bool(tick.settings.defeat_accept))
        else:
            tick.state['defeat_row_sent'] = False
            tick.state['defeat_accept_sent'] = False
        tick.shop = None
        tick.shop_gave_up = False
        tick.shop_tx=self.shop_transaction
        tick.notice_ack=None
        tick.skill_chooser=False
        tick.skill_question=None
        tick.pending_skill=(tick.shop_tx.data or {}).get('pending') if tick.shop_tx is not None else None
        if not tick.settings.observe_only and tick.pending_skill and tick.pending_skill['kind'] in ('skill_service','skill_replacement'):
            # The game left the shop before anything could be bought (an opened chooser, or
            # the chooser's Confirm whose question was never answered): nothing was spent.
            # The transaction decides from the frame's own page; elsewhere it answers None.
            try:
                retired=tick.shop_tx.retire_unanswered_skill_away(self.run_id,tick.pending_skill['visit'],frame_file(tick.directory))
            except (ValueError,OSError) as error:
                retired=None
                self.note('shop_skill_retire_refused',page=tick.page,error=str(error),input_sent=False)
            if retired is not None:
                self.note('shop_skill_retired_unspent',page=tick.page,sinner=tick.pending_skill['skill'].get('sinner'),
                          stage=tick.pending_skill.get('stage'),settled_on=retired['settled_on'],input_sent=False)
                tick.pending_skill=None
        if not tick.settings.observe_only and tick.pending_skill and tick.pending_skill['kind'] in ('skill_service','skill_replacement'):
            try:
                if tick.pending_skill['kind']=='skill_service':
                    outcome=tick.shop_tx.reconcile_skill_service(self.run_id,tick.pending_skill['visit'],frame_file(tick.directory))
                    tick.skill_chooser=outcome=='chooser'
                    self.note('shop_skill_service_observed',outcome=outcome,input_sent=False)
                else:
                    receipt=tick.shop_tx.reconcile_skill_replacement(self.run_id,tick.pending_skill['visit'],frame_file(tick.directory))
                    if receipt.get('question'):
                        # "Spend N Cost to replace this Skill?": the purchase is its Confirm.
                        tick.skill_question=receipt
                        self.note('shop_skill_question_observed',sinner=tick.pending_skill['skill'].get('sinner'),
                                  price=tick.pending_skill.get('price'),target=receipt['confirm_box'],input_sent=False)
                    elif receipt.get('unspent'):
                        self.note('shop_skill_confirm_spent_nothing',settled_on=receipt['settled_on'],input_sent=False)
                        if receipt['settled_on']=='chooser':
                            # The open intent is back; the next, independent chooser frame is
                            # read as its own and answered with Cancel.
                            return self._result(tick.page,None,False,None,waiting=True)
                    else:
                        self.note('shop_skill_receipt_verified',receipt=receipt,input_sent=False)
                        step_line(getattr(self,'journal',None),'商店技能替换已购买：%s 的 %d 阶技能换成 3 阶，花费 %d 金币，剩 %d。'%(
                            receipt['sinner'],receipt['from_tier'],receipt['price'],receipt['coins_after']))
            except (ValueError,OSError) as error:
                waits=tick.state.setdefault('shop_settle_waits',{})
                tick.key=tick.pending_skill['kind']+':'+str(tick.pending_skill['before'].get('png_sha256','unknown'))
                waits[tick.key]=waits.get(tick.key,0)+1
                self.note('shop_skill_receipt_unproven',page=tick.page,frame=tick.record.get('frame'),error=str(error),
                          attempt=waits[tick.key],input_sent=False)
                if waits[tick.key]<=tick.settings.transaction_waits:
                    return self._result(tick.page,None,False,None,waiting=True)
                return self._accept_shop_mismatch(tick.shop_tx,tick.page,tick.record,tick.directory,
                                                  'shop_skill_receipt_successor_not_proven',str(error))
        return None

    def _step_bind_team(self, tick):
        """The team page's own buttons."""
        from ...mirror_map.map_vision import pre_battle_team_page
        tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
        current_team=pre_battle_team_page(tick.texts,tick.record.get('size') or (1920,1080))
        if current_team is not None:
            # Clear Selection is a page identity anchor, not a static control.
            # Bind its fresh, paired caption before asking the planner to reset.
            tick.plan_controls['pre_battle.clear_selection']=list(current_team.clear_selection.box)
        # The saved deployment is only really on the screen when an independent
        # teacher reads all twelve slots that way, and that reading is journaled
        # per distinct frame. It never sends input and never certifies itself:
        # a slot whose card was not measured there, or whose caption did not
        # resolve, is reported as a gap rather than counted as a match.
        tick.sha=tick.record.get('image_sha256')
        if tick.sha and tick.sha!=tick.state.get('identity_sha'):
            saved_order=(tick.team or {}).get('order') or ()
            badges=(tick.team or {}).get('numbers') or ()
            evidence=pre_battle_identity_evidence(tick.directory,tick.record,saved_order,badges)
            if evidence is not None:
                tick.state['identity_sha']=tick.sha
                tick.state['identity_evidence']=evidence
                self.note('pre_battle_identity_report',**evidence)

    def _step_book_battle(self, tick):
        """Write down the battle's start with its team."""
        from ...common.storage import read_json,write_json
        from ...evidence.native_evidence import frame_reference
        from ...team.pre_battle_identity import DEPLOYMENT_SIZES, alias_index, deployment_roles, submitted_identities
        deployment=self.deployment_transaction.data
        deployment.pop('identity_witness',None)
        deployment['submit_pending']=True
        evidence=tick.state.get('identity_evidence')
        size=tuple(tick.record.get('size') or ())
        native=getattr(self,'run_recognition_direct',None)
        native_titles=(native is not None and tick.settings.shop_skill_mode!='off'
                       and self.locale=='en' and size in DEPLOYMENT_SIZES)
        resolved=(list(evidence['resolved']) if evidence is not None
                  and tick.state.get('identity_sha')==tick.record.get('image_sha256') else [])
        if resolved or native_titles:
            roles=deployment_roles(tick.record['ocr'],size)
            badges=(tick.team or {}).get('numbers') or ()
            caption_reads=[]
            try:
                proof,_=frame_reference(frame_file(tick.directory))
                if proof.png_sha256==tick.record.get('image_sha256'):
                    known={row['grid_slot'] for row in resolved if row.get('method')=='exact_alias'}
                    needed=[slot for slot,role in roles.items() if role=='frontline' and slot not in known]
                    if native_titles and needed and proof.size==size:
                        from ...team.deployment_identity_native import read_frontline_titles
                        from ...evidence.native_image_archive import read_png
                        try:
                            pixels=read_png(Path(proof.record_path).with_suffix('.png'))
                            if hashlib.sha256(pixels).hexdigest()==proof.png_sha256:
                                image=cv2.imdecode(np.frombuffer(pixels,dtype=np.uint8),cv2.IMREAD_COLOR)
                                index=read_json(ROOT/'assets/resource/base/identity-index.json')
                                recovered,caption_reads=read_frontline_titles(native,image,needed,alias_index(index,('en',)))
                                recovered_slots={row['grid_slot'] for row in recovered}
                                resolved=[row for row in resolved if row['grid_slot'] not in recovered_slots]+recovered
                        except (OSError,ValueError,TypeError,RuntimeError,cv2.error) as error:
                            self.note('deployment_caption_recovery_unavailable',reason=str(error),input_sent=False)
                    roster=submitted_identities(resolved,deployment['order'],badges,roles)
                    if roster:
                        deployment['identity_witness']=dict(roster=roster,record=proof.record_path,
                            json_sha256=proof.json_sha256,png_sha256=proof.png_sha256,caption_reads=caption_reads)
            except (OSError,ValueError,TypeError,RuntimeError,cv2.error) as error:
                self.note('deployment_identity_witness_unavailable',reason=str(error),input_sent=False)
        write_json(self.deployment_transaction.path,deployment)

    def _step_remember_turn(self, tick):
        """Remember which battle input went out."""
        # Remember which of the two battle intents went out, so a page that comes back
        # with the same turn can be answered with the other one instead of a repeat.
        if tick.page in ('BATTLE_HUD','BATTLE_PLANNING'):
            if str(tick.plan.get('reason', '')).endswith('_is_the_proven_auto_assign_control'):
                self.state['assign_signature'] = self.state.get('turn_signature')
            if tick.plan.get('speed'):
                # The press either opened the selector (its MAX is pressed on the next
                # read) or chose MAX. At most three presses a battle: a selector that
                # will not answer must not hold the fight up.
                tick.state['battle_speed_presses'] = int(tick.state.get('battle_speed_presses') or 0) + 1
                if not tick.state.pop('battle_speed_opening', False) or tick.state['battle_speed_presses'] >= 3:
                    tick.state['battle_speed']='on'
            if str(tick.plan.get('reason','')).endswith('_is_the_proven_auto_assign_control'):
                # An assign that follows a submit is the pair the board may not answer:
                # neither the turn caption nor the frame can say whether it advanced
                # (D112), so this count is the only bound on repeating the pair.
                if tick.state.get('battle_previous')=='submit':
                    tick.state['battle_pairs']=int(tick.state.get('battle_pairs') or 0)+1
                tick.state['battle_previous']='assign'
                tick.state['battle_assigns']=int(tick.state.get('battle_assigns') or 0)+1
        else:
            tick.state['battle_previous']=None
            tick.state['battle_assigns']=0
            tick.state['battle_pairs']=0
        if tick.plan.get('reason')=='start_button_submits_the_assigned_turn':
            tick.state['battle_previous']='submit'
            tick.state['battle_assigns']=0
            # All twelve sinners can animate for longer than the ordinary page
            # read budget. Wait at most two minutes after the submitted turn;
            # this does not send another START or manufacture a HUD identity.
            tick.state['turn_wait_until']=time.monotonic()+120
            # The page name cannot tell a submitted turn from an ignored one: the plan's
            # `expect` holds BATTLE_HUD, BATTLE_PLANNING and UNKNOWN, so the page coming
            # back looking like itself is "success" either way, and `advance` is False on
            # this plan so the swallowed-click detector at the end of this method can never
            # fire.  The HUD's own turn counter is the only fact that separates the two,
            # and it is read every frame, so remember it here and judge it on the next one.
            if submit_was_ignored(tick.state.get('submit_turn'),tick.record.get('turn'),
                    time.monotonic()-float(tick.state.get('submit_turn_at') or 0)):
                # Submitting again from the same turn number is the measured stall: the
                # previous submit was ignored.  This sends nothing and changes no page; it
                # only makes the stall a recorded fact instead of a silent one.
                ignored=tick.state.setdefault('submit_ignored',{})
                tick.key=str(tick.record.get('turn')).strip()
                ignored[tick.key]=ignored.get(tick.key,0)+1
                self.note('battle_submit_not_accepted',turn=tick.record.get('turn'),
                          waited_s=round(time.monotonic()-float(tick.state.get('submit_turn_at') or 0),1),
                          attempts=ignored[tick.key],
                          reason='the_hud_turn_did_not_change_after_the_submit')
                if ignored[tick.key]>=SUBMIT_IGNORED_ATTEMPTS:
                    # Three submits from one turn is not a slow animation: the board is
                    # refusing the click.  Stop feeding it and let the cell that watches
                    # for stalled progress take the page over, so this ends in a recovery
                    # attempt with a recorded cause instead of an unbounded re-click loop.
                    self.note('battle_submit_ignored_repeatedly',turn=tick.record.get('turn'),
                              attempts=ignored[tick.key],
                              reason='the_board_refused_three_submits_of_the_same_turn')
                    tick.state['turn_wait_until']=0.0
            tick.state['submit_turn']=tick.record.get('turn')
            tick.state['submit_turn_at']=time.monotonic()

    def _step_book_team(self, tick):
        """The team order, the start of a battle and the run's own record."""
        if ((tick.page=='PRE_BATTLE_TEAM' and tick.plan.get('reason') in ('clear_inherited_participant_order_before_saved_deployment','team_card_joins_the_next_unpicked_identity'))
                or tick.plan.get('reason')=='confirm_pending_deployment_reset_once'):
            try:
                post_records=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])]
                if not (tick.plan['reason']=='clear_inherited_participant_order_before_saved_deployment' and tick.settled_page=='DEPLOYMENT_RESET'):
                    size=tick.settled.get('size') or (1920,1080)
                    from ...battle.party_vision import deployment_count
                    post_image,_=latest_frame(tick.directory)
                    tick.count=deployment_count(post_records,size,
                                           run_direct=getattr(self,'run_recognition_direct',None),
                                           image=post_image)
                    if tick.count is None:
                        retry=self._unread_deployment_retry(tick.state,tick.page,tick.plan.get('reason'))
                        if retry is not None:
                            return retry
                    pending=self.deployment_transaction.data.get('pending') or {}
                    burst=pending.get('then')
                    if burst and tick.count is not None and tuple(tick.count)!=(pending['before']+1+len(burst),pending['capacity']):
                        # Fewer cards than pressed: the next read of the page books the
                        # ones its card states show (DeploymentTransaction.observe_burst).
                        self.note('deployment_burst_short',pressed=[pending['card']]+list(burst),
                                  participants=list(tick.count),input_sent=False)
                    else:
                        self.deployment_transaction.observe(tick.count)
                    if tick.plan['reason']=='team_card_joins_the_next_unpicked_identity' and not self.deployment_transaction.data.get('pending'):
                        from ...team.deployment_evidence import selection_commit
                        try:
                            before_path=Path(tick.directory)/(Path(tick.record['frame']).stem+'.json')
                            after_path=Path(tick.directory)/(Path(tick.settled['frame']).stem+'.json')
                            deployment=self.deployment_transaction.data
                            commit=selection_commit(before_path,after_path,self.run_id,
                                deployment['order'],deployment['sequence'])
                        except (OSError,ValueError,KeyError,TypeError) as error:
                            self.note('deployment_diagnostic_commit_unavailable',error=str(error),input_sent=False)
                        else:self.note('deployment_selection_committed',commit=commit,input_sent=False)
                    tick.state['deployment_read_attempts']=0
            except ValueError as error:tick.entry.update(passed=False,reason=str(error),stopped='unverified_deployment_input')
        if tick.plan.get('reason')=='battle_button_submits_the_team' and self.deployment_transaction is not None:
            from ...common.storage import write_json
            submitted = tick.settled_page in ('BATTLE_HUD','DEPLOYMENT')
            self.deployment_transaction.data['submitted'] = submitted
            self.deployment_transaction.data['submit_pending'] = not submitted
            write_json(self.deployment_transaction.path,self.deployment_transaction.data)
        if self.store is not None and tick.entry['passed']:
            # Every completed step is offered to the ledger; only the page that proves
            # an event (a floor's map, the run summary, the reward modal's Confirm, the
            # loadout Confirm) settles one -- and a page may settle two, in order.
            ledger = [] if page_vocabulary.is_run_summary(tick.page) else record_ledger_event(
                self.store, self.run_id, tick.directory, tick.page, tick.plan,
                tick.state['floor_now'], self.journal, collect_learning=False)
            if ledger:
                tick.entry['ledger_events'] = [dict(kind=event.kind, floor=event.floor)
                                          for event in ledger]
                if any(event.kind in ('final_victory', 'reward_received')
                       for event in ledger):
                    # This run reached its payout, so the weekly-bonus question that
                    # follows the claim may spend one. Only three exist per week and they
                    # do not carry over, so a run that was given up asks the other way
                    # round and keeps them.
                    tick.state['run_settled_itself'] = True
            # An expired session is not a completion: the game threw the run away and
            # this Confirm claims what it left behind, so the run is filed as abandoned
            # and the rotation stays on the same team.
            expired = expire(self.store, page=tick.page, reason=tick.plan.get('reason'),
                             proof=frame_file(tick.directory),
                             on_event=lambda run: self.note(
                                 'run_expired', run=run.get('id'),
                                 evidence=str(frame_file(tick.directory))))
            if expired is not None:
                tick.entry['ledger_expired'] = expired.get('id')
                tick.state['run_settled_itself'] = False
            # A run the game no longer holds is filed too: the loadout picker is only
            # drawn for a new dungeon, so seeing it while the ledger still calls a run
            # active means that run ended without a receipt and the ledger would
            # otherwise never open the next one.
            # The player's own number of complete runs. This window keeps walking into the
            # next run -- every scope pays from its own budget -- until the launch has
            # delivered what it was asked for, and only then hands control back.
            reached = self._run_count_reached()
            if reached is not None:
                tick.entry['reason'] = 'run_count_reached'
                tick.entry['stopped'] = 'run_count_reached'
                tick.entry['verified_runs'] = reached
                self.artifacts['run_count'] = reached
                self.note('run_count_reached', **reached)
                result = self._result(tick.page, tick.plan.get('target'), True, 'run_count_reached',
                                      done=True)
                # ``_result`` reads the last appended step, and this step's record is
                # appended after the ledger block, so the stop names itself here.
                result['reason'] = 'run_count_reached'
                result['verified_runs'] = reached
                return result
        return None

    def _settle_battle_submission(self, page):
        if self.settings.observe_only:
            return
        if page in ('BATTLE_HUD','DEPLOYMENT') and self.deployment_transaction is not None:
            data=self.deployment_transaction.data
            if not data or data.get('scope')!=self.run_id:
                return
            changed=False
            if data.get('submit_pending'):
                data.update(submitted=True,submit_pending=False,
                            battle_proof=str(frame_file(self.directory)))
                changed=True
            witness=data.get('identity_witness')
            if page=='BATTLE_HUD' and data.get('submitted') and witness and not witness.get('battle_hud'):
                from ...evidence.native_evidence import frame_reference
                try:
                    proof,record=frame_reference(frame_file(self.directory))
                    if record.get('scene')=='BATTLE_HUD' and proof.png_sha256!=witness['png_sha256']:
                        witness['battle_hud']=dict(record=proof.record_path,json_sha256=proof.json_sha256,
                                                  png_sha256=proof.png_sha256)
                        changed=True
                except (OSError,ValueError,TypeError,KeyError):
                    pass  # Preserve the submit result even when diagnostic evidence is unavailable.
            if changed:
                from ...common.storage import write_json
                write_json(self.deployment_transaction.path,data)

    def _unread_deployment_retry(self, state, page, reason):
        """Wait out a participant counter this frame did not carry.

        The page's own counter rolls up while it changes and the settled frame can be
        read without it at all: live evidence/runtime/window-20261012-022454/frame-0026
        is a PRE_BATTLE_TEAM frame whose counter band held only the 'Chai' label under
        it, while the frames either side read 7/12, so the run stopped on 'Deployment
        successor participant count not proven' although its click had landed. Re-reading
        sends nothing, and page_tries bounds it; the round that gives up still stops with
        the reason the log has always shown.
        """
        if state['deployment_read_attempts'] + 1 >= max(1, self.settings.page_tries):
            return None
        state['deployment_read_attempts'] += 1
        self.note('deployment_counter_reread', page=page,
                  attempt=state['deployment_read_attempts'], reason=reason,
                  input_helpers=self.input_helper_line())
        time.sleep(self.settings.interval)
        return self._result(page, None, False, None, waiting=True)

    def _battle_tip_control(self, page, state):
        """The box that closes the skill-detail overlay, or ``None`` (D103).

        The overlay has no close control of its own and is a toggle on the skill card
        that opened it.  The anchored point -- the empty board under the toggles -- was
        measured over the retained archive and **closed the overlay 0 times in 52
        attempts** (`packaged-mirror-20261024-070705` sent 43 of them at one frame per
        click), so the loop now answers the same card instead.
        """
        if not page_vocabulary.is_battle_tip(page):
            return None
        point = state.get('battle_tip_from')
        if not point:
            # D106: a run that started with the overlay already open has no card in hand;
            # the user's rule is that a skill slot is a harmless tap, so the measured slot
            # point dismisses it instead of the board (which closed it 0 times in 52).
            from ...battle.battle_vision import SKILL_ROW_POINT
            point = SKILL_ROW_POINT
        return [int(point[0]) - 2, int(point[1]) - 2, 4, 4]
