"""The pages between the big ones: events, healing, dialogs, summaries and the reward."""
from __future__ import annotations

import cv2
import random
import time
from pathlib import Path

from ...common.runtime_paths import ROOT
from ...mirror_map import map_dispatch
from ...mirror_map.map_vision import map_header
from ...screen import pages as page_vocabulary
from ...screen.vision import Text
from ..event_vision import choice_options, gift_hints, preferred_choice
from ..frames import frame_file
from ..loop_limits import map_escape_wanted
from ..page_facts import _gift_score_policy
from ..run_wiring import settle, settle_entry_successor


class OtherPages:
    """The pages between the big ones: events, healing, dialogs, summaries and the reward."""

    def _step_settle_ledgers(self, tick):
        """Bring the run's own records up to this page before anything is planned."""
        decided = self._step_settle_transactions(tick)
        if decided is not None:
            return decided
        decided = self._step_read_choices(tick)
        if decided is not None:
            return decided
        return None

    def _step_settle_transactions(self, tick):
        """Deployment, exploration, run, event and payout records follow the page."""
        # The participant screen (maalimbus/party_vision.py): a node opens it and
        # nothing leaves it until the party is full.  Read here, before the page
        # switch, so a frame the classifier has no name for is still answered --
        # the live loops used to walk into it, leave `Total Participants 0 / 12`
        # untouched, and then sit in front of a battle HUD that never advanced.
        deployment_data=self.deployment_transaction.data if self.deployment_transaction else {}
        tick.stop_requested = tick.settings.stop_page == tick.page
        if not tick.settings.observe_only and not tick.stop_requested:
            from ...battle import party_vision
            size = tick.record.get('size') or (1920, 1080)
            party_reads = [Text(t['text'], tuple(t['box']), t['score'])
                           for t in tick.record.get('ocr', [])]
            # The deployment transaction owns this page once it has seen it: it knows
            # the saved order and whether that order is already printed, which is more
            # than "fill the party" can say.  Only an unowned page falls through here.
            # These scenes already have an owner (the deployment reader, which knows
            # the saved order and whether that order is printed).  The party plan only
            # answers a page the classifier cannot name.
            party_plan = party_vision.plan(
                party_reads, size, tick.state.get('party_cards_clicked', 0),scene=tick.page,
                unresolved=bool((deployment_data or {}).get('pending')
                                or (deployment_data or {}).get('submit_pending')))
            if party_plan is None and party_vision.is_page(party_reads, size) is False:
                # Say why this frame was not answered instead of returning None
                # silently: an unread counter and a page that is not this one look
                # identical from the outside (D25's lesson, applied to the plan).
                counted = party_vision.participants(party_reads, size)
                if counted is not None or party_vision.looks_like_page(party_reads, size):
                    self.note('party_plan_refused', participants=list(counted) if counted else None,
                              reason='the_counter_and_the_label_did_not_both_read',
                              input_sent=False)
            if party_plan is not None:
                x,y,w,h=party_plan['target']
                tick.point=(random.randint(x+max(0,w//3),x+max(0,2*w//3)),
                       random.randint(y+max(0,h//3),y+max(0,2*h//3)))
                tick.delay=random.randint(350,750)
                self.note('party_intent', target=list(party_plan['target']),point=list(tick.point),delay_ms=tick.delay,
                          reason=party_plan['reason'],
                          selected=party_plan['selected'], total=party_plan['total'])
                self.device.click(tick.point[0], tick.point[1])
                self.artifacts['clicks_sent'] += 1
                if party_plan['action'] == 'select':
                    tick.state['party_cards_clicked'] = int(tick.state.get('party_cards_clicked', 0)) + 1
                time.sleep(tick.delay/1000+tick.settings.interval)
                return self._result(tick.page, list(tick.point), True, None)
        if (not tick.settings.observe_only and not tick.stop_requested and tick.page=='MAP' and self.exploration is not None
                and (not tick.candidates or tick.state['map_attempts']>=2
                     or self.exploration.current_room_ready(tick.record,frame_file(tick.directory))
                     or self.exploration.continuing_map_recovery(tick.record,frame_file(tick.directory)))):
            recovered=self._explore_unknown(tick.record,tick.frame,tick.candidates)
            if recovered is not None:
                tick.state['map_attempts']=0;tick.state['map_progress'].leave()
                return recovered
        if self.store is not None and not tick.settings.observe_only:
            active=self.store.data.get('active') or {}
            if settle_entry_successor(self.store,self.run_id,page=tick.page,proof=frame_file(tick.directory)):
                self.note('entry_successor_observed',page=tick.page,input_sent=False)
            if active.get('phase')=='entry_pending' and tick.page=='DUNGEON_TEAM':
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'entry_confirmation_pending_no_retry')
                return self._result(tick.page,None,False,stopped,done=True)
        tick.event_result_page = tick.page == 'EVENT_RESULT'
        if tick.event_result_page:
            from ..event_vision import result_stalled
            if result_stalled(tick.state,tick.record.get('ocr'),tick.record.get('size') or (1920,1080)):
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'event_result_semantic_progress_stalled')
                return self._result(tick.page,None,False,stopped,done=True)
        else:
            tick.state['event_unchanged']=0;tick.state['event_signature']=None
            tick.state.pop('event_result_dispatched',None)
        self._settle_battle_submission(tick.page)
        # Only the screens that *print a module cost* may be stopped for a budget
        # proof.  The closing dialog is the claim step -- it prints the floors and
        # `Last Mirror Complete`, no cost at all -- and gating it stopped every
        # cleared run at the doorway to its reward (live `packaged-mirror-20261025-052807`:
        # `RUN_REWARD_DIALOG` frame read `[HARD] Floor1 6/6 ... Last Mirror Complete`
        # and the run ended `reward_module_cost_not_proven`, 0 clicks).  The claim
        # button is still anchored by the page's own plan (`run_reward_claim_not_anchored`).
        # Only the enkephalin-module purchase screen is a cost gate.  The weekly-bonus
        # question is answered by the ledger (window.plan_step: `bonus.spend` picks
        # Confirm or Cancel and refuses by name when the control is not anchored), and
        # the closing dialog prints no cost at all (D248).  Gating the bonus screen on a
        # module cost stopped a cleared five-floor run at
        # `reward_module_cost_not_proven` (evidence/runtime/packaged-mirror-20261025-053045:
        # its frame reads "Spend your 'Weekly Bonuses, to claim the bonus rewards?" with
        # `Confirm` [1110,718,116,40] and `Claim` [1680,859,86,42]).
        if page_vocabulary.is_run_summary(tick.page):
            self._observe_clear_summary(tick.record)
        self._observe_lost_summary(tick.record)
        reward_result = self._paid_reward_handoff(tick.page, tick.record, tick.frame, tick.candidates)
        if reward_result is not None:
            return reward_result
        return None

    def _step_read_choices(self, tick):
        """An event's choices, the map's next node and the healing offer."""
        self._step_read_event(tick)
        decided = self._step_read_healing(tick)
        if decided is not None:
            return decided
        return None

    def _step_read_event(self, tick):
        """Which event choice to take."""
        tick.choice_index = 0
        if tick.page == 'EVENT_CHOICE':
            options = choice_options(tick.record.get('ocr'), tick.record.get('size'))
            tick.candidates = [box for box, _text in options]
            tick.choice_index = preferred_choice(options,
                                            gift_hints(tick.record.get('ocr'),
                                                       tick.record.get('size')))
            from ..event_vision import (cyborg_city_choice, garden_refusal_choice,
                                       refusal_choice)
            try:
                city_choice=cyborg_city_choice(tick.record.get('ocr'),tick.record.get('size'),options)
                garden_choice=garden_refusal_choice(tick.record.get('ocr'),tick.record.get('size'),options)
            except ValueError as error:
                # An event the loop has not been taught by name is not a stop: the page
                # still prints the controls it offers, and a page with exactly one
                # decline row can be declined without knowing which event it is.
                self.note('event_identity_not_known',reason=str(error),
                          answer='the page\'s own declining control, if it prints one')
                city_choice = garden_choice = None
            if city_choice is not None:
                tick.choice_index=city_choice
                self.note('cyborg_city_choice',answer='No',source='current exact city question and Yes/No labels',
                          strategy='three No answers disable the factory; each page is freshly identified')
            if garden_choice is not None:
                tick.choice_index=garden_choice
                self.note('garden_refusal_choice',answer='Refuse',
                          source='current exact garden dialogue and two high-confidence controls',
                          strategy='bounded refusal; no inferred gift/healing benefit')
            if city_choice is None and garden_choice is None:
                # One score per option (event_score): more gifts and surer ones first,
                # a fight for gifts like any gift option; the one declining row only
                # wins over rows nothing is known about (player, 2026-12-10). Until then
                # a declining row was taken even over a row announcing a gift.
                from .. import event_score
                from ..event_vision import hinted_options
                decline=refusal_choice(tick.record.get('ocr'),tick.record.get('size'),options)
                base=ROOT/'assets/resource/base'
                tick.choice_index,_scores=event_score.choose(
                    options,hinted=hinted_options(options,gift_hints(tick.record.get('ocr'),tick.record.get('size'))),
                    declining=decline,outcomes=event_score.load_outcomes(base),
                    policy=event_score.load_policy(base))
                self.note('event_option_scores',chosen=tick.choice_index,answer=options[tick.choice_index][1] if options else None,
                          scores=_scores,input_sent=False)
                if decline is not None and tick.choice_index==decline:
                    self.note('refusal_choice',answer=options[decline][1],
                              source='the declining row scored highest of the rows read',
                              strategy='bounded refusal; nothing else on the page scored above it')
            # A dialogue that asks several rounds greys out the answers already given,
            # and a greyed row does nothing when pressed. Live pi-20261129-115300: the
            # LCB Checkup boss's Hohenheim questions, the first row greyed, pressed every
            # six seconds for over an hour (the event's timer kept the frame changing, so
            # no repeat guard fired). event_vision.choose_live_option skips greyed rows and
            # moves on after two presses of the same row on the same set of rows.
            from ..event_vision import choose_live_option
            image=cv2.imread(str(frame_file(tick.directory).with_suffix('.png'))) if tick.directory else None
            picked,why=choose_live_option(options,tick.choice_index,image,tick.state.setdefault('event_choice_presses',{}))
            tick.candidates=[box for box,_text in options]   # a live card below the read rows may be added
            if picked!=tick.choice_index:
                self.note('event_choice_moved',was=tick.choice_index,now=picked,reason=why,
                          answer=options[picked][1],input_sent=False)
            tick.choice_index=picked

    def _step_read_healing(self, tick):
        """The map's own bookkeeping, then what may be healed here."""
        if map_dispatch.is_map(tick.page):
            if self.theme_transaction is not None and self.theme_transaction.data.get('pending'):
                from ..theme_vision import ThemeCatalog
                tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
                try:
                    self.theme_transaction.observe(self.run_id,map_header(tick.texts,tick.record.get('size') or (1920,1080)),
                                                   ThemeCatalog(ROOT/'assets/resource/base'),frame_file(tick.directory))
                except ValueError as error:
                    stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,str(error))
                    return self._result(tick.page,None,False,stopped,done=True)
            # A node the run has already sent a click to is not offered again on the
            # same floor: live run build/window-run76.json clicked one spot eight times,
            # each time opening the same gift tray over the map and confirming it away.
            # Only a *named* floor change starts a new floor and clears the tried set.
            header = map_header([Text(item['text'], tuple(item['box']), item['score'])
                                 for item in tick.record.get('ocr') or []],
                                tick.record.get('size') or (1920, 1080))
            tick.floor = getattr(header, 'floor', None)
            tick.state['map_progress'].note_floor(tick.floor)
            tick.state['floor_now'] = tick.floor
            if tick.state['map_points']:
                # The calibration path: the caller names the points, so a floor whose
                # nodes the frame does not read can still be walked while the reading
                # is being fixed. Scale is taken from the frame, not assumed.
                frame_width = (tick.record.get('size') or (1920, 1080))[0]
                scale = frame_width / 1280.0
                side = max(40, round(60 * scale))
                tick.candidates = []
                for x, y in tick.state['map_points']:
                    cx, cy = int(round(x * scale)), int(round(y * scale))
                    tick.candidates.append([cx - side // 2, cy - side // 2, side, side])
            offered = tick.candidates
            tick.candidates = tick.state['map_progress'].remaining(offered)
            if offered and not tick.candidates:
                # Every spot this frame offers has already had its turn, but the page
                # still shows those spots: the bookkeeping is stale, not the reading.
                # evidence/runtime/packaged-mirror-20261022-070445 stopped on
                # `no_candidate_node_observed` while its own last four frames read four
                # candidates each, because all four were already in `tried`.
                tick.state['map_progress'].tried.clear()
                tick.candidates = list(offered)
                self.note('map_tried_reset', offered=len(offered),
                          reason='every_offered_node_was_already_tried')
        tick.heal_options=None
        if tick.page=='HEAL_SINNERS' or tick.page in ('UNKNOWN','UNKNOWN_DIALOG'):
            # The shop's Heal Sinners modal is drawn over the shop page: its three
            # numbered options are read from this frame (live
            # window-20261012-212047/frame-0012.json, whose third option reads
            # '3. Revive a single Sinner.' with its own 100 badge at [1768,611,50,42]).
            # The classifier names the modal off its own title and structure, and this read
            # binds the option the plan may aim at; an UNKNOWN frame that shows the same
            # structure is named here as well, so a window started while the modal is open
            # still reaches the one input that brings a key saved slot back.
            from ...shop.shop_revive import heal_sinners_options
            tick.heal_options=heal_sinners_options(
                [Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])],
                tick.record.get('size') or (1920,1080))
            if tick.heal_options is not None:
                tick.page='HEAL_SINNERS'
        tick.sha = tick.record.get('image_sha256')
        if page_vocabulary.is_loading(tick.page):
            # The loader shares WAIT_PAGES for planning, but owns a separate
            # bounded clock in the running loop.
            tick.state['unknown_seen'] = 0
            tick.state['unknown_since'] = None
            result = self._loading_wait(tick.page, tick.settings)
            if not tick.settings.observe_only and result.get('waiting') and tick.record.get('scene') == tick.page == 'LOADING':
                if tick.record.get('frame'):
                    result['diagnostic_sample'] = ('mirror_loader', tick.page, tick.record['frame'], tick.sha)
            return result
        tick.state.pop('loading_since', None)
        self._a_page_that_reads_ends_the_submit_clock(tick.page)
        return None

    def _step_prepare(self, tick):
        """What this page needs known before its plan: the team, a defeat, a skill offer."""
        decided = self._step_read_team(tick)
        if decided is not None:
            return decided
        if tick.page=='PRE_BATTLE_TEAM' and tick.team is not None and tick.team.get('order'):
            decided = self._step_read_order(tick)
            if decided is not None:
                return decided
        decided = self._step_read_defeat(tick)
        if decided is not None:
            return decided
        decided = self._step_read_notice(tick)
        if decided is not None:
            return decided
        return None

    def _step_bind(self, tick):
        """Bind the controls only this page has, each to a box read from this frame."""
        decided = self._step_bind_common(tick)
        if decided is not None:
            return decided
        decided = self._step_bind_dialogs(tick)
        if decided is not None:
            return decided
        self._step_bind_healing(tick)
        return None

    def _step_bind_common(self, tick):
        """The library, fusion, resume, tutorial, event and team controls."""
        tick.plan_controls=dict(self.controls)
        _tip_box = self._battle_tip_control(tick.page, tick.state)
        if _tip_box is not None:
            tick.plan_controls['battle_tip.dismiss_point'] = _tip_box
        if tick.page=='TEAM_LIBRARY':
            # The Sinners page keeps the main screen's bar. Its "Drive" tab is bound from
            # this frame, and only with the rest of the bar read beside it: a dungeon's
            # team page mistaken for the library (it has happened, see map_vision) has no
            # such bar and stays a page with nothing to press.
            from ...daily import daily_pages
            _bar=daily_pages.drive_tab([Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])],
                                       tuple(tick.record.get('size') or (1920,1080)))
            if _bar is not None:tick.plan_controls['team_library.drive_tab']=[int(value) for value in _bar]
        # Shop fusion: which page this is and what may be pressed on it is decided in
        # fusion_vision, so this chain gains no page comparison of its own.
        from ...gifts.fusion_vision import bind as bind_fusion
        _fusion_box,_fusion_note=bind_fusion(
            tick.page,tick.record,tick.shop,tick.state.setdefault('fusion',{}),
            visit=(tick.shop_tx.data or {}).get('current_visit') if tick.shop_tx is not None else None,
            systems=tick.state.get('shop_keywords') or (),
            enabled=tick.settings.shop_fusion in ('recipes','keyword') and not tick.settings.observe_only,
            keyword_fusion=tick.settings.shop_fusion=='keyword',
            # What is fodder is a score under the cut line (gift_score); the final
            # floor only changes what an economic gift weighs (player, 2026-12-10).
            final_floor=self._final_floor_shop(tick.state),
            score_policy=_gift_score_policy(),
            load_image=lambda:cv2.imread(str(frame_file(tick.directory).with_suffix('.png'))))
        if _fusion_note is not None:
            self.note('shop_fusion',input_sent=False,**_fusion_note)
        if _fusion_box is not None:
            tick.plan_controls['fusion.next']=list(_fusion_box)
        if _fusion_note is not None and _fusion_note.get('scroll'):
            tick.plan_controls['fusion.scroll_from'],tick.plan_controls['fusion.scroll_to']=(
                list(box) for box in _fusion_note['scroll'])
        # Rejected targets can be a reader defect, not a suspended run. Resume is
        # one bounded hypothesis; HOME and a fresh Resume dialog do not prove it.
        if map_dispatch.resume_return_has_untried_path(tick.state,tick.record,tick.candidates):
            self.note('map_resume_return_offers_untried_path',frame=tick.record.get('frame'),input_sent=False)
        if tick.page=='MAP' and map_escape_wanted(tick.state):
            decided = self._step_bind_map_escape(tick)
            if decided is not None:
                return decided
        if tick.page=='TUTORIAL' and tick.record.get('overlay_dismissal',{}):
            closer=tick.record['overlay_dismissal']
            if closer.get('kind')=='tutorial_book':
                tick.plan_controls['tutorial.book_close']=closer['box']
        if tick.event_result_page:
            from ..event_vision import factory_result_panel, result_skip
            size=tick.record.get('size') or (1920,1080)
            box=factory_result_panel(tick.record.get('ocr'),size)
            if box:tick.plan_controls['factory_result.result_panel']=list(box)
            tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
            skip=result_skip(tick.texts,size,self.locale_dictionary())
            if skip:tick.plan_controls['event_result.skip_button']=list(skip.box)
        if tick.page=='DEPLOYMENT_RESET':
            from ...screen.vision import deployment_reset_confirm
            tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
            box=deployment_reset_confirm(tick.texts,tick.record.get('size') or (1920,1080))
            if box:tick.plan_controls['deployment_reset.confirm']=list(box)
        if tick.page=='PRE_BATTLE_TEAM':
            self._step_bind_team(tick)
        return None

    def _step_bind_dialogs(self, tick):
        """The progress page, the resume question and dialogs without a name."""
        if tick.page=='DUNGEON_PROGRESS':
            # The panel prints Progress / Forfeit / Continue / To Window / Config. Its
            # planner only ever presses Continue, but nothing bound that anchor, so a
            # resumed-in-progress run stopped here (`packaged-mirror-20261022-084358`:
            # the resume plan opened the panel, then `continue_button_not_anchored`).
            # Bind the row the panel actually draws, and never Forfeit.
            for row in (tick.record.get('ocr') or []):
                text=str(row.get('text') or '').strip().lower()
                if text=='continue':
                    tick.plan_controls['dungeon_progress.continue_button']=[int(v) for v in row['box']]
                elif text=='resume':
                    # The entry's own progress dialog offers Resume / Halt Exploration /
                    # Cancel; that Resume is the control that re-enters a suspended
                    # exploration (a paused panel's Continue only closes the panel and
                    # hands back the same map that refuses every node click).
                    tick.plan_controls['dungeon_progress.resume_button']=[int(v) for v in row['box']]
                elif text.endswith('window'):
                    # "To Window" / "Window": the pause panel's way back to the entry,
                    # where the run can actually be resumed.
                    tick.plan_controls['dungeon_progress.window_button']=[int(v) for v in row['box']]
            # One refused click is evidence enough: live, a run that opened with
            # `a_run_is_still_in_progress` refused twice and then wedged, never
            # reaching three.  The resume chain is reversible, so paying it once
            # early costs less than a run that never gets there.
            active_run=(self.store.data.get('active') or {}) if self.store is not None else {}
            if map_dispatch.resume_navigation_requested(tick.state,active_run,self.run_id):
                tick.state['resume_requested']=True
                tick.plan_controls['dungeon_progress.resume_via_entry']=True
        if tick.page=='RESUME_DIALOG':
            # The entry asks whether to rejoin the run that is still in progress.
            # The panel's own words are `Resume` [902,579,114,34] (live
            # `evidence/runtime/packaged-mirror-20261023-054332/frame-0027.json`,
            # 41 OCR rows), and the chain reaches this page only after it has
            # already left for the entry on purpose, so the answer is `Resume`.
            for row in (tick.record.get('ocr') or []):
                text=str(row.get('text') or '').strip().lower()
                if text=='resume' or text.endswith(' resume') or text.startswith('resume '):
                    tick.plan_controls['resume.resume_button']=[int(v) for v in row['box']]
                    break
        if tick.page=='UNKNOWN_DIALOG':
            decided = self._step_bind_unknown_dialog(tick)
            if decided is not None:
                return decided
        return None

    def _step_bind_unknown_dialog(self, tick):
        """A dialog nobody named: press only a button that is safe on every dialog."""
        # A modal that named no page is dismissed through its own close control,
        # bound from this frame: the modal is drawn wherever the page under it puts
        # it, and its other control (Confirm) spends a resource the run never chose.
        from ...screen.vision import dialog_dismissal, pause_exploration_confirm
        tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
        size=tick.record.get('size') or (1920,1080)
        from ...shop.shop_skill_vision import read_replacement_modal
        try:
            replacement=read_replacement_modal(tick.texts,size)
        except ValueError:
            replacement=None  # The chooser has only been measured at its proportional aspect ratio.
        if tick.skill_question is not None:
            # Only the question's own Confirm; never the generic dismissal (its Cancel).
            tick.plan_controls['shop.skill_question_confirm']=list(tick.skill_question['confirm_box'])
            replacement=None
        elif tick.skill_chooser and replacement is None:
            stopped = self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'shop_skill_chooser_controls_not_proven')
            return self._result(tick.page,None,False,stopped,done=True)
        if tick.skill_question is not None:
            box=None
        elif replacement is not None:
            from ...shop.shop_skill_policy import SKILL_MODES, eligible, propose_replacement
            from ...team.pre_battle_identity import submitted_identity
            deployment=self.deployment_transaction.data if self.deployment_transaction else None
            identity=submitted_identity(deployment,self.run_id,replacement.sinner)
            previews={}
            for mode in SKILL_MODES:
                choice=propose_replacement(replacement,mode,tick.settings.shop_reserve_coins)
                previews[mode]=None if choice is None else dict(
                    from_tier=choice.quote.from_tier,price=choice.quote.price,
                    counts_after=choice.counts_after,coins_after=choice.coins_after)
            self.note('shop_skill_choices_observed',frame=tick.record.get('frame'),
                      sinner=replacement.sinner,counts=replacement.counts,
                      coins=replacement.balance,reserve_coins=tick.settings.shop_reserve_coins,
                      active_mode=tick.settings.shop_skill_mode,
                      quotes=[dict(from_tier=q.from_tier,to_tier=q.to_tier,price=q.price,
                                   tiers_verified=q.tiers_verified) for q in replacement.quotes],
                      previews=previews,deployment_identity=identity,input_authorized=False)
            if (tick.skill_chooser and not tick.pending_skill.get('selection') and identity
                    and eligible(tick.settings.shop_skill_mode,identity['role'])
                    and tick.pending_skill['skill']['mode']==tick.settings.shop_skill_mode
                    and tick.pending_skill['skill']['reserve_coins']==tick.settings.shop_reserve_coins):
                choice=propose_replacement(replacement,tick.settings.shop_skill_mode,tick.settings.shop_reserve_coins)
                if choice:
                    tick.plan_controls['shop.skill_choice']=list(choice.quote.select_box)
            if (tick.skill_chooser and tick.pending_skill.get('selection') and not tick.pending_skill.get('cancel')
                    and not tick.pending_skill.get('confirm_unspent') and identity
                    and eligible(tick.settings.shop_skill_mode,identity['role'])
                    and tick.pending_skill['skill']['mode']==tick.settings.shop_skill_mode
                    and tick.pending_skill['skill']['reserve_coins']==tick.settings.shop_reserve_coins):
                # The card chosen on the step before is still the plan, on a chooser
                # that proved it unchanged: Confirm buys it. Never twice; a Confirm
                # that changed nothing is followed by Cancel.
                tick.plan_controls['shop.skill_confirm']=list(replacement.confirm_box)
            box=None if 'shop.skill_confirm' in tick.plan_controls else replacement.cancel_box
        else:
            box=dialog_dismissal(tick.texts,size,self.locale_dictionary())
        if box:
            control = 'shop.skill_cancel' if tick.skill_chooser else 'unknown_dialog.close'
            tick.plan_controls[control] = list(box)
        # One refused click is evidence enough: live, a run that opened with
        # `a_run_is_still_in_progress` refused twice and then wedged, never
        # reaching three.  The resume chain is reversible, so paying it once
        # early costs less than a run that never gets there.
        if int(tick.state.get('map_refused_streak') or 0)>=1 or tick.state.get('resume_requested'):
            # Leaving for the entry asks a confirmation of its own; the generic
            # dismissal would close it and hand back the same paused panel
            # (live: 09:24:16 `the_unexpected_dialog_is_dismissed_with_its_own_close`
            # returned to DUNGEON_PROGRESS twice in a row).
            confirm=pause_exploration_confirm(tick.texts,tick.record.get('size') or (1920,1080))
            if confirm is not None:
                tick.plan_controls['pause_exploration.confirm']=list(confirm)
                tick.plan_controls['leave_for_entry_pending']=True
        return None

    def _step_bind_healing(self, tick):
        """Healing, reviving and a notice's own button."""
        if tick.page=='HEAL_SINNERS' and tick.heal_options is not None:
            tick.plan_controls['heal_sinners.revive']=list(tick.heal_options.revive_box)
        if tick.page in ('REVIVE_PICK','REVIVE_DONE'):
            # The modal's second step asks for the Sinner itself (live
            # evidence/runtime/window-20261012-213008/frame-0002.json reads 'Select the
            # Sinner to revive.' [102,567,330,36] with the party bar along the bottom of the
            # screen, the dead card 6's portrait highlighted and its number the one this OCR
            # never reads), and its own bottom-right button then answers that pick.  Which
            # card is dead is the deployment page's own proof, so the bar box comes from the
            # deck that proof names; only one input leaves per picker frame, so a picker that
            # answers a click with itself gets the modal's own button answered next, never
            # its portrait clicked twice (a second click takes a selection back, live
            # window-20261012-214600).
            from ...shop.shop_revive import (key_losses,modal_bottom_control,picker_slot,saved_order,
                                      unavailable_sinners)
            store_state=(self.deployment_transaction.data
                         if self.deployment_transaction is not None else None)
            tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
            size=tick.record.get('size') or (1920,1080)
            words=self.locale_dictionary()
            if tick.page=='REVIVE_DONE':
                # Somebody is back ("<Sinner>, revived, returns to battle.") and the modal's
                # own button is now Leave, which hands the panel back to the shop.  The row
                # above it would heal again for another 100 and is never aimed at here.
                tick.state.pop('revive_pick_frames',None)
                box=modal_bottom_control(tick.texts,[words.get('leave',r'^Leave$')],size)
                if box is not None:
                    tick.plan_controls['revive_done.leave']=box
                    self.note('revive_done_leave_bound',box=box,
                              reason='the_modal_s_own_bottom_right_button_is_the_way_back',
                              input_sent=False)
            else:
                picked=tick.state.get('revive_pick_frames',0)
                tick.state['revive_pick_frames']=picked+1
                if picked:
                    box=modal_bottom_control(tick.texts,[words.get('select',r'^Select$')],size)
                    if box is not None:
                        tick.plan_controls['revive_pick.action']=box
                        self.note('revive_pick_confirm_bound',box=box,
                                  reason='the_modal_s_own_bottom_right_button_answers_the_pick',
                                  input_sent=False)
                else:
                    box=picker_slot(unavailable_sinners(store_state),saved_order(store_state),
                                    size)
                    if box is not None:
                        tick.plan_controls['revive_pick.slot']=list(box)
                        self.note('revive_pick_slot_bound',box=list(box),
                                  cards=key_losses(unavailable_sinners(store_state),
                                                   saved_order(store_state)),
                                  reason='the_picker_asks_for_the_card_the_deployment_page_could_not_field',
                                  input_sent=False)
        elif tick.state.pop('revive_pick_frames',None) is not None:
            pass
        if tick.page=='GIFT_GET' and tick.notice_ack is not None:
            # The notice's own Confirm was just re-proved against this very frame and
            # stored as the pending purchase's acknowledgement, so that box -- not the
            # static registry anchor -- is the only target this page may click.  It is
            # the one control on the notice that reads a gift back to the shelf; the
            # neighbouring control would spend currency the run never chose.
            tick.plan_controls['gift_get.confirm_button']=list(tick.notice_ack)

    def _paid_reward_handoff(self, page, record, frame, candidates):
        """Give every paid stage to the current-scope receipt executor."""
        from ...reward import reward_task
        from ...reward.paid_reward_action import scoped_module_cap, verified_offer
        from ...common.storage import read_json
        from types import SimpleNamespace

        if self.settings.observe_only:
            return None
        store = self.store
        config = store.path.parent if store is not None else ROOT/'config'
        action = 'home' if page_vocabulary.is_home(page) else reward_task.action_for(record)
        if page in reward_task.ACTIONS and action is None:
            action = reward_task.ACTIONS[page]
        if action is None and reward_task.entry_return(config, self.run_id, record):
            # A payout claimed from the dungeon list returns to the entry page, not the
            # lobby. Until its bookkeeping is finished this page must not start a new run.
            action = 'home'
        if action is None:
            return None
        active = (store.data.get('active') or {}) if store is not None else {}
        confirmed = False
        if action in ('receipt', 'pass', 'home'):
            path = config/'user-reward-claim-transaction.json'
            transaction = read_json(path) if active.get('id') == self.run_id and self.run_id and path.is_file() else {}
            confirmed = transaction.get('scope') == self.run_id and transaction.get('confirm_sent') is True
            if action == 'home' and not confirmed:
                return None

        reason = None
        from ...reward.paid_reward_action import lost_claim_allowed
        from ..run_wiring import payout_state
        outcome = payout_state(active)
        if (store is None or store.path.name != 'user-run-ledger.json' or not self.run_id
                or active.get('id') != self.run_id or outcome is None):
            reason = 'completed_mirror_run_required'
        elif action in ('claim', 'confirm'):
            path = config/'user-mirror-settings.json'
            policy = read_json(path) if path.is_file() else {}
            if scoped_module_cap(policy, self.run_id) is None:
                reason = 'reward_module_budget_pending'
            elif outcome == 'lost' and not lost_claim_allowed(policy):
                # The user's own choice: a lost run's partial rewards cost the same 5
                # modules, and "do not claim" stops here with the dialog untouched.
                reason = 'lost_run_claim_not_chosen'
        elif not confirmed:
            reason = 'reward_receipt_without_current_confirmation'
        if reason:
            detail = dict(action=action, quote=None)
            if action == 'claim' and record.get('frame_ref'):
                from ...evidence.native_evidence import observation_frame
                try:
                    _, _, raw = observation_frame(self.directory, record)
                    detail['quote'] = verified_offer(raw)
                except (OSError, ValueError, TypeError, KeyError):
                    pass
            self._record(page, record, frame, candidates, None, reason)
            self._detail(reward_handoff=detail)
            self.note('mirror_reward_blocked', reason=reason, page=page,
                      frame=record.get('frame'), input_sent=False, **detail)
            return self._result(page, None, False, reason)

        observer = SimpleNamespace(observe=self._observe, directory=self.directory)
        deadline = min(self.deadline or float('inf'), time.monotonic()+90)
        result = reward_task.execute(config, self.directory, observer, self.device, self.journal,
                                     deadline=deadline)
        self._record(page, record, frame, candidates, None, result['reason'])
        entry = self.artifacts['steps'][-1]
        sent = result.get('input_attempts', 0)
        self.artifacts['clicks_sent'] += sent
        self.artifacts['last_step_sent'] = sent > 0
        entry.update(action='reward_handoff', clicks_sent=sent)
        self._detail(reward_handoff=dict(action=action, quote=None))
        if not result.get('reward_received'):
            return self._result(page, None, sent > 0, result['reason'])

        store.data = read_json(store.path)
        self.state.update(page='HOME', claim_steps=0, run_settled_itself=False)
        self.state['step'] += 1
        # A lost run's payout brings the loop home like any other, but it is not a clear.
        cleared = not result.get('lost')
        entry.update(passed=True, stopped=None, page_after='HOME', scene_after='HOME',
                     verified_clear=cleared)
        if cleared:
            self.artifacts['verified_clear'] = True
        else:
            self.note('lost_run_paid_out', reason=result['reason'], input_sent=False)
        reached = self._run_count_reached()
        if reached:
            self.artifacts['run_count'] = reached
            self.note('run_count_reached', **reached)
            return self._result('HOME', None, sent > 0, None, done=True)
        return self._result('HOME', None, sent > 0, None)

    def _observe_lost_summary(self, record):
        """Record a lost run on the summary that says so, before a button covers it.

        The game's summary states a total progress below 100% when the run ended before
        the dungeon was cleared (pi-20261123-232359/frame-0002: `Floor 5 3/4`, `95%`).
        That frame is the proof the ledger keeps; without it the reward dialog that
        follows belongs to a run the ledger knows nothing final about.
        """
        if self.settings.observe_only or self.store is None or not record.get('frame_ref'):
            return
        active = self.store.data.get('active') or {}
        if (not self.run_id or active.get('id') != self.run_id or active.get('victory')
                or active.get('lost')):
            return
        from ..dungeon_progress import exploration_summary
        from ...evidence.native_evidence import observation_frame

        try:
            _, proof, raw = observation_frame(self.directory, record)
            texts = [Text(item['text'], tuple(item['box']), item['score']) for item in raw['ocr']]
            summary = exploration_summary(texts, proof.size) or {}
        except (OSError, ValueError, TypeError, KeyError):
            return
        percent = summary.get('total_percent')
        on_summary = (raw.get('scene') == 'EXPLORATION_COMPLETE'
                      and type(percent) is int and 0 <= percent < 100)
        # The reward dialog covers the percentage but prints the floor the run ended on
        # and how far it got there. A task that starts on the dialog (the previous one
        # stopped there) has only this to go by: `Floor 5 [HARD] 3/4`.
        from ...reward.reward_cost import floor_count
        count = floor_count(texts, proof.size) if raw.get('scene') == 'RUN_REWARD_DIALOG' else None
        on_dialog = count is not None and (count[0] < 5 or count[1] < count[2])
        if not on_summary and not on_dialog:
            return
        try:
            self.store.record(self.run_id, 'native-lost-summary', 'run_lost', Path(proof.record_path))
        except (OSError, ValueError) as error:
            self.note('lost_summary_not_recorded', reason=str(error), input_sent=False)
            return
        self.note('mirror_lost_summary_verified', frame=proof.frame_id, total_percent=percent,
                  floor_count=list(count) if count else None,
                  image_sha256=proof.png_sha256, input_sent=False)

    def _observe_clear_summary(self, record):
        """Record victory on its original summary before a button changes the page."""
        if self.settings.observe_only or self.store is None or not record.get('frame_ref'):
            return
        active = self.store.data.get('active') or {}
        if not self.run_id or active.get('id') != self.run_id or active.get('victory'):
            return
        from ..dungeon_progress import exploration_summary
        from ...evidence.native_evidence import observation_frame

        try:
            _, proof, raw = observation_frame(self.directory, record)
            texts = [Text(item['text'], tuple(item['box']), item['score']) for item in raw['ocr']]
            summary = exploration_summary(texts, proof.size) or {}
        except (OSError, ValueError, TypeError, KeyError):
            return
        if raw.get('scene') != 'RUN_CLAIM' or summary.get('total_percent') != 100:
            return
        events = settle(self.store, page='RUN_CLAIM', proof=Path(proof.record_path))
        if any(event.kind == 'final_victory' for event in events):
            self.state['run_settled_itself'] = True
            self.note('mirror_clear_summary_verified', frame=proof.frame_id,
                      image_sha256=proof.png_sha256, input_sent=False)
