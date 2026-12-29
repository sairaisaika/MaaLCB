"""E.G.O gifts on a floor: rank the cards, take one, and prove which one was taken."""
from __future__ import annotations

import time
from pathlib import Path

from ...common.runtime_paths import ROOT
from ...gifts.floor_gift_transaction import RECEIPT_SUCCESSOR_PAGES, receipt_owed
from ...mirror_map.map_vision import map_header
from ...reward.reward_vision import gift_cards
from ...screen import pages as page_vocabulary
from ...screen.vision import Text
from ..frames import _gift_picture, frame_file, latest_frame
from ..grace_vision import available_starlight
from ..loop_limits import MISMATCH_REREADS, REREAD_PAUSE
from ..page_facts import gift_state, reward_state, unselected_reward_successor


class GiftSteps:
    """E.G.O gifts on a floor: rank the cards, take one, and prove which one was taken."""

    def _step_gifts(self, tick):
        """A reward card, a floor gift, or a gift already taken."""
        tick.reward = reward_state(tick.record) if tick.page == 'REWARD_CARD' else None
        if tick.reward is not None:
            clicked = (tick.state.get('clicks') or {}).get(tick.page) or {}
            tick.reward['last_click'] = dict(reason=clicked.get('reason'), page=tick.page if clicked else None,
                                        left=bool(clicked.get('left')),
                                        back_for=(round(time.monotonic() - clicked['returned_at'], 1)
                                                  if clicked.get('returned_at') else None))
        tick.gift, tick.cards = None, None
        tick.floor_offers=None
        if tick.page == 'GIFT_PICK':
            decided = self._step_floor_gift(tick)
            if decided is not None:
                return decided
        else:
            tick.state['gift_picks'] = 0
            tick.state.pop('gift_clears', None)
        decided = self._step_floor_receipt(tick)
        if decided is not None:
            return decided
        return None

    def _step_floor_gift(self, tick):
        """The floor gift page: read its cards and rank them for this team."""
        tick.gift = gift_state(tick.record, image=latest_frame(tick.directory)[0],
                          select_box=self.controls.get('gift_pick.select_button'),
                          picks=tick.state['gift_picks'])
        tick.cards = gift_cards([Text(item['text'], tuple(item['box']), item['score'])
                            for item in tick.record.get('ocr') or []],
                           tick.record.get('size') or (1920, 1080))
        from ...gifts import floor_gifts
        try:
            decided = self._step_rank_floor_gifts(tick)
            if decided is not None:
                return decided
        except (ValueError,FileNotFoundError) as error:
            from ...gifts.floor_gift_transaction import UNATTRIBUTED_PICK
            picked=None
            if str(error)==UNATTRIBUTED_PICK and tick.floor_offers:
                # Live pi-20261210-204830 21:42: a stray press selected a card this
                # run never ranked, and every later run met that page and stopped.
                # When the outlines name exactly the picks the counter shows, the
                # first one is pressed again to clear it (at most twice per page);
                # the next read must show the counter lower before anything else.
                picked=floor_gifts.picked_by_outline(_gift_picture(tick.directory,self.observer),tick.floor_offers)
                if (picked is None or len(picked)!=int(tick.gift.get('chosen') or 0)
                        or int(tick.state.get('gift_clears',0))>=2):
                    picked=None
            if not picked:
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,str(error))
                return self._result(tick.page,None,False,stopped,done=True)
            tick.state['gift_clears']=int(tick.state.get('gift_clears',0))+1
            tick.gift['clear']=list(picked[0].box)
            self.note('floor_gift_unattributed_pick_cleared',title=picked[0].title,
                      picked=[o.title for o in picked],chosen=tick.gift.get('chosen'),
                      attempt=tick.state['gift_clears'],input_sent=False)
        return None

    def _step_rank_floor_gifts(self, tick):
        """Rank the cards against the saved team, and settle a pick still open."""
        from ...gifts import floor_gifts
        decided = self._step_open_floor_record(tick)
        if decided is not None:
            return decided
        pending=(self.floor_gift_transaction.data or {}).get('pending')
        if pending and pending.get('kind')=='pick':
            self._step_settle_floor_pick(tick)
        elif pending and pending.get('kind')=='refuse_owned':
            outlived=self.floor_gift_transaction.reconcile_outlived_refusal(
                self.run_id,tick.floor_offers,frame_file(tick.directory))
            if outlived:
                self.note('floor_gift_pending_refusal_outlived',input_sent=False,**outlived)
        elif pending and pending.get('kind')=='commit':
            # A commit the old attempt clicked and never judged cannot be replayed,
            # and keeping it refused every later run (measured 2026-10-25:
            # floor_gift_previous_transaction_unresolved on a fresh page).  Retire
            # the record -- no input, evidence kept in history -- and let the
            # normal path prepare this page (D293).
            retired=self.floor_gift_transaction.retire_stale_commit(self.run_id)
            if retired:
                self.note('floor_gift_stale_commit_retired',input_sent=False,**retired)
            elif (self.floor_gift_transaction.data or {}).get('offer')!=self.floor_gift_transaction.signature(tick.floor_offers):
                # This run's own commit whose last notice never came, met on a
                # different shelf: that notice cannot come any more. Live
                # 2026-12-11 00:53: the floor-1 gift owed since a stopped list
                # refused the floor-3 shelf. It is booked unproven and closed.
                booked=self.floor_gift_transaction.accept_unproven_receipt(
                    tick.page,None,frame_file(tick.directory),'a_new_floor_gift_shelf_replaced_it')
                self.note('mismatch_accepted_and_continued',reason='floor_gift_previous_transaction_unresolved',
                          reads=[],chosen=None,booked=booked,input_sent=False)
        elif pending and pending.get('kind')=='receipt':
            # The notice that pick produced was never booked before the attempt that
            # made it ended. A fresh floor gift page proves that receipt's successor
            # the same way the settling path would, and the retained notice frame is
            # re-read by hash, so nothing is assumed and no input is replayed
            # (dist/MaaLimbus/evidence/runtime/pi-20261015-172554 stopped with
            # floor_gift_previous_transaction_unresolved on exactly this page).
            self._resolve_floor_receipt(self.floor_gift_transaction,'GIFT_PICK','',
                                        tick.directory,tick.record)
        tick.d=self.floor_gift_transaction.prepare(self.run_id,tick.floor_offers,tick.gift,frame_file(tick.directory))
        tick.profile=self._saved_team()
        if tick.profile is None:raise ValueError('floor_gift_saved_team_missing')
        from ...gifts.gift_facts import GiftFacts
        from ...gifts.gift_fusion import FILE as FUSION_FILE,load as load_fusion_recipes
        # A gift a wanted recipe still needs counts for more (the player's rule,
        # 2026-11-29); what the run owns is what its gift ledger booked.
        from ...gifts import learned_gifts
        floor_facts=GiftFacts(ROOT/'assets/resource/base')
        learned_gifts.add_to_facts(floor_facts,learned_gifts.load(self.store.path.parent))
        ranking=floor_gifts.rank(tick.floor_offers,tick.profile,tick.d['selected'],
                                 floor_facts,
                                 recipes=load_fusion_recipes(ROOT/'assets/resource/base'/FUSION_FILE),
                                 owned=[o.canonical for o in tick.floor_offers if o.owned])
        for offer in tick.floor_offers:
            if offer.unpriced:
                from ...screen.unknown_exploration import queue_trial
                proposal=queue_trial(frame_file(tick.directory),offer,self.run_id,
                    self.store.path.parent.parent/'build/learning-review')
                self.note('unclassified_trial_review_queued',**proposal,title=offer.title,input_sent=False)
        if not ranking and tick.gift['chosen']<tick.gift['required']:
            ranking=floor_gifts.exploration_rank(tick.floor_offers,tick.profile,tick.d['selected'])
            self.note('floor_gift_bounded_exploration_ranking',ranking=ranking,
                reason='player_authorized_unknown_game_choices',learned_applied=False)
        tick.gift['ranking']=ranking
        owned_single=(len(tick.floor_offers)==1 and tick.floor_offers[0].owned
            and tick.floor_offers[0].selection_source=='single_free_select_button'
            and tick.gift['chosen']==0 and not tick.d['selected'])
        if owned_single:
            from ...screen.vision import find
            refuse=find(tick.texts,r'^Refuse Gift$',(.68,.77,.80,.84),tick.record['size'],.9)
            if len(refuse)!=1:raise ValueError('owned_gift_refuse_control_missing')
            tick.gift.update(refuse_owned=True,refuse_target=list(refuse[0].box))
        elif tick.gift['chosen']<tick.gift['required']:
            if not ranking:
                unpriced=[o.title for o in tick.floor_offers if o.unpriced]
                raise ValueError('floor_gift_unpriced_choices_insufficient'
                                 if unpriced else 'floor_gift_no_allowed_offer')
            selected=next(o for o in tick.floor_offers if o.title==ranking[0]['title'])
            tick.gift.update(target=list(selected.box),title=selected.title)
        self.note('floor_gift_ranking',team=tick.profile.slot,ranking=ranking,
                  unpriced=[dict(title=o.title,printed=o.unpriced)
                            for o in tick.floor_offers if o.unpriced],
                  selected=tick.d['selected'],selection_source=tick.floor_offers[0].selection_source,
                  proof=str(frame_file(tick.directory)))
        return None

    def _gift_catalog(self):
        """The gift pictures, read once per loop: nothing changes them while it runs."""
        if getattr(self, 'floor_gift_catalog', None) is None:
            from ...gifts.gift_vision import GiftCatalog
            self.floor_gift_catalog = GiftCatalog(ROOT/'assets/resource/base')
        return self.floor_gift_catalog

    def _step_open_floor_record(self, tick):
        """Open the floor gift record and read the cards."""
        from ...gifts import floor_gifts
        if self.floor_gift_transaction is None:
            raise ValueError('floor_gift_transaction_missing')
        self._gift_catalog()
        tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
        def _observe_gifts(texts, size, record):
            """The gift layout, with one fresh read when the picture is missing.

                    The reader needs pixels for the outline, and a run directory can hold
                    a frame record without its picture.  One bounded re-read asks the
                    pipeline for a frame again instead of stopping a healthy run on a
                    wiring gap (D133); the second miss is refused by name.
                    """
            picture = _gift_picture(tick.directory, self.observer)
            try:
                return floor_gifts.observe(texts, size, self.floor_gift_catalog,
                                           image=picture,
                                           select_box=self.controls.get('gift_pick.select_button'))
            except ValueError as error:
                if 'picture_missing' not in str(error):
                    raise
                again = self._observe(phase='gift_picture')
                self.note('gift_picture_reread', page=again.get('scene'),
                          frame=again.get('frame'))
                retry_texts = [Text(t['text'], tuple(t['box']), t['score'])
                               for t in again.get('ocr', [])]
                return floor_gifts.observe(retry_texts, again.get('size') or size,
                                           self.floor_gift_catalog,
                                           image=_gift_picture(tick.directory, self.observer),
                                           select_box=self.controls.get('gift_pick.select_button'))
        try:
            tick.floor_offers,tick.gift=_observe_gifts(tick.texts, tick.record.get('size') or (1920,1080), tick.record)
        except ValueError as error:
            # What the page could not prove is looked at again before it is refused
            # by name: the cards, the counter and Select each arrive on their own
            # while the page fades in (pi-20261210-061439 frame-0357, then -0358).
            # A page that has moved on by then is simply the next step's page.
            again=self._reread_or_none(tick.page,str(error))
            if again is not None:
                return again
            raise
        # A record left by a run that ended without completing is not this run's
        # debt: prepare would refuse every new attempt with it (measured
        # 2026-10-25, `floor_gift_previous_transaction_unresolved` on a fresh
        # GIFT_PICK page).  Retire it -- no input, evidence kept -- and continue (D295).
        leased=self.floor_gift_transaction.retire_stale_run(
            self.run_id,self.floor_gift_transaction.signature(tick.floor_offers))
        if leased:
            self.note('floor_gift_stale_record_retired',input_sent=False,**leased)
        return None

    def _step_settle_floor_pick(self, tick):
        """The last pick is still open: does this page prove it?"""
        self.floor_gift_transaction.recover_pick(self.run_id,tick.floor_offers,tick.gift,
            frame_file(tick.directory),self.floor_gift_catalog)
        self.note('floor_gift_pending_pick_reconciled',input_sent=False,
                  successor=str(frame_file(tick.directory)),count=tick.gift)

    def _step_floor_receipt(self, tick):
        """The gift page after a pick: is this the gift that was taken?"""
        tick.floor_receipt=None
        tick.receipt_booked=False
        floor_tx=self.floor_gift_transaction
        if floor_tx is not None and floor_tx.data and floor_tx.data['scope']==self.run_id and floor_tx.data['commit_sent'] and not floor_tx.data['completed']:
            from ...gifts import initial_gifts
            tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
            tick.floor_receipt=initial_gifts.receipt_name(tick.texts,tick.record.get('size') or (1920,1080))
            tick.d=floor_tx.data
            remaining=[n for n in tick.d['selected'] if n not in [r['title'] for r in tick.d['receipts']]]
            def _attributed(data):
                pending=data.get('pending') or {}
                printed=pending.get('granted')
                left=[n for n in data['selected'] if n not in [r['title'] for r in data['receipts']]]
                return (pending.get('kind')=='commit' and bool(tick.floor_receipt)
                        and (any(initial_gifts.same_name(tick.floor_receipt,n) for n in left)
                             or bool(printed and initial_gifts.same_name(tick.floor_receipt,printed))))
            # A notice page whose own name plate answers no pick still proves the press:
            # live run pi-20261014-072228 printed 'Dark Vestige' for a selection the run
            # really made. The receipt stage labels that name; reading it as an
            # unattributable page here is what stopped the run.
            notice=_attributed(tick.d) or (tick.page=='GIFT_GET'
                                      and floor_tx.notice_matches_a_pick(tick.floor_receipt))
            if tick.page!='GIFT_GET' or not notice:
                # An outstanding receipt whose own confirm already landed is resolved from
                # the retained pair: the notice the run booked, its hash-checked frame, and
                # this fresh successor. It books what the page printed instead of stopping.
                # The successor is any page the settling rule itself honours, not only
                # another notice: a cleared notice usually lands on the encounter reward
                # page, and demanding a notice there stranded the receipt on every later
                # step. A notice successor still has to attribute the next commit, because
                # that page is the one the run goes on to click.
                booked=(tick.page in RECEIPT_SUCCESSOR_PAGES
                        and (tick.d.get('pending') or {}).get('kind')=='receipt'
                        and self._resolve_floor_receipt(floor_tx,tick.page,tick.floor_receipt,tick.directory,tick.record)
                        and (_attributed(floor_tx.data) if tick.page=='GIFT_GET'
                             else bool(floor_tx.data['completed'])))
                if not booked and receipt_owed(tick.d):
                    # D150: a receipt can only be printed by a page that prints one
                    # (`E.G.O Gift GET!`).  Measured 2026-10-24
                    # (`packaged-mirror-20261024-174857`): the debt was raised on a
                    # BATTLE_HUD page in the middle of a fight, where no notice can
                    # ever appear, and the run stopped with 9 clicks sent and the
                    # battle still going.  So the debt waits for a printing page
                    # instead of ending the run -- the page budget and the run
                    # deadline still bound how long it may wait.
                    if not page_vocabulary.prints_a_gift_receipt(tick.page):
                        self.note('floor_receipt_awaits_a_printing_page',page=tick.page,
                                  reason='a_receipt_can_only_be_printed_by_the_gift_get_page')
                    else:
                        stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'floor_gift_receipt_unknown_repeated_or_pending')
                        return self._result(tick.page,None,False,stopped,done=True)
                tick.receipt_booked=True
        return None

    def _step_book_picks(self, tick):
        """Graces, starting gifts and floor gifts."""
        if tick.page=='STAR_GRACES' and (tick.plan.get('detail') or {}).get('card') and tick.transaction is not None:
            try:
                observed=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])]
                after_available=available_starlight(observed,tick.settled.get('size') or (1920,1080))
                for attempt in range(1,4):
                    if after_available is not None or tick.settled_page!='STAR_GRACES':break
                    self.note('grace_successor_balance_read_retry',attempt=attempt,input_sent=False,
                              pending_card=tick.transaction.data['pending']['card'])
                    tick.settled=self._observe();tick.settled_page=tick.settled.get('scene')
                    observed=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])]
                    after_available=available_starlight(observed,tick.settled.get('size') or (1920,1080))
                    tick.entry.update(settled=tick.settled,page_after=tick.settled_page,scene_after=tick.settled_page)
                if tick.settled_page!='STAR_GRACES':raise ValueError('Grace purchase left selection unexpectedly')
                if after_available is None and tick.transaction.is_zero_expected():
                    # The purchase spent everything, so the counter is a lone zero that only
                    # reads weakly. Book it when two separate observations both show zero
                    # and nothing else in the counter's place. No input is sent.
                    from ..grace_vision import zero_successor
                    proof=zero_successor(tick.settled,self._observe)
                    self.note('grace_zero_balance_corroborated',first=proof['first'],
                              second=proof['second'],input_sent=False,
                              pending_card=tick.transaction.data['pending']['card'])
                    tick.settled=proof['settled'];tick.settled_page=tick.settled.get('scene')
                    tick.entry.update(settled=tick.settled,page_after=tick.settled_page,scene_after=tick.settled_page)
                    if not proof['on_page']:
                        raise ValueError('Grace purchase left selection unexpectedly')
                    if proof['zero']:after_available=0
                tick.transaction.observe(after_available,frame_file(tick.directory))
            except ValueError as error:
                tick.entry.update(passed=False,reason=str(error),stopped='unverified_grace_purchase')
        if tick.page=='INITIAL_GIFTS' and (tick.initial or {}).get('gift'):
            try:
                from ...gifts import initial_gifts
                post_records=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])]
                post_count=initial_gifts.counter(post_records,tick.settled.get('size') or (1920,1080))
                post_image,_=latest_frame(tick.directory)
                self.initial_transaction.observe(post_count,initial_gifts.selected_rows(post_image),frame_file(tick.directory))
            except ValueError as error:
                tick.entry.update(passed=False,reason=str(error),stopped='unverified_initial_gift_selection')
        if tick.page=='GIFT_PICK' and (tick.gift or {}).get('title'):
            try:
                self._book_floor_pick(tick.settled,tick.settled_page,tick.directory,tick.entry)
            except ValueError as error:
                tick.entry.update(passed=False,reason=str(error),stopped='unverified_floor_gift_selection')
        if tick.plan.get('reason')=='select_takes_the_picked_floor_gifts':
            from ...gifts import initial_gifts
            post_records=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])]
            title=initial_gifts.receipt_name(post_records,tick.settled.get('size') or (1920,1080))
            # The press is proven by the notice page and its own name plate, not by the
            # plate agreeing with the run's picks: live run pi-20261014-072228 pressed
            # 'Select 2/2' for 'Prejudice'/'Uncapped Defibrilator' and the device answered
            # 'Dark Vestige'. The receipt stage keeps that name as a labelled substitution;
            # refusing it here is what stopped the run after the press had already landed.
            if not (tick.settled_page=='GIFT_GET' and bool(title)
                    and self.floor_gift_transaction.notice_matches_a_pick(title)):
                tick.entry.update(passed=False,reason='floor_gift_commit_receipt_not_proven',stopped='unverified_floor_gift_commit')
            elif not any(initial_gifts.same_name(title,n) for n in self.floor_gift_transaction.data['selected']):
                self.note('floor_gift_notice_outside_selection',printed=title,
                          selected=list(self.floor_gift_transaction.data['selected']),
                          successor=str(frame_file(tick.directory)),input_sent=False)
        if tick.plan.get('reason') in ('refuse_proven_owned_single_free_gift','confirm_proven_owned_gift_refusal'):
            try:
                from ...gifts.floor_gift_transaction import refusal_confirm_target, refusal_map_floor
                from ..theme_vision import ThemeCatalog
                map_floor,floor_source=refusal_map_floor(tick.settled_page,tick.settled,self.theme_transaction,self.run_id,
                                                         lambda:ThemeCatalog(ROOT/'assets/resource/base'))
                if floor_source:
                    self.note('floor_gift_refusal_map_floor_from_pack',pack=tick.settled.get('pack'),
                              floor=map_floor,input_sent=False)
                self.floor_gift_transaction.observe_refusal(tick.settled_page,frame_file(tick.directory),
                    map_floor=map_floor,
                    next_reward_offer=unselected_reward_successor(tick.settled) if tick.settled_page=='REWARD_CARD' else None,
                    confirm_question=refusal_confirm_target(tick.settled) is not None)
            except ValueError as error:
                tick.entry.update(passed=False,reason=str(error),stopped='unverified_floor_gift_refusal')

    def _step_book_receipts(self, tick):
        """Gift receipts, the Hard switch and the theme pack."""
        if tick.floor_receipt:
            title=next_free=next_reward=None
            from ...gifts import initial_gifts
            try:
                post_records=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])]
                title=initial_gifts.receipt_name(post_records,tick.settled.get('size') or (1920,1080))
                next_free,next_reward=self._receipt_successor_offers(tick.settled,tick.settled_page,tick.directory)
                label=self.floor_gift_transaction.observe_receipt(tick.settled_page,title,frame_file(tick.directory),
                    next_free_offer=next_free,
                    next_reward_offer=next_reward)
                if label:
                    # The page answered the pick with a different gift. Keep what the
                    # device printed as a labelled observation instead of a silent guess.
                    self.note('floor_gift_receipt_substituted',expected=label['expected'],
                              printed=label['printed'],expected_owned=label['expected_owned'],
                              successor=label['proof'],input_sent=False)
            except ValueError as error:
                # Re-read twice, try the reading seen most often, then go on (player,
                # 2026-12-10): a mismatch no longer stops the run.
                from ...gifts.floor_gift_transaction import majority_title
                titles=[title]
                for attempt in range(MISMATCH_REREADS):
                    again=self._observe()
                    again_records=[Text(t['text'],tuple(t['box']),t['score']) for t in again.get('ocr',[])]
                    titles.append(initial_gifts.receipt_name(again_records,again.get('size') or (1920,1080)))
                    self.note('mismatch_reread',page=tick.settled_page,reason=str(error),attempt=attempt+1,
                              read=titles[-1],input_sent=False)
                chosen=majority_title(titles)
                try:
                    self.floor_gift_transaction.observe_receipt(tick.settled_page,chosen,frame_file(tick.directory),
                        next_free_offer=next_free,next_reward_offer=next_reward)
                    self.note('mismatch_resolved_by_majority',reason=str(error),reads=titles,chosen=chosen,
                              input_sent=False)
                except ValueError as again_error:
                    booked=self.floor_gift_transaction.accept_unproven_receipt(
                        tick.settled_page,chosen,frame_file(tick.directory),str(again_error))
                    self.note('mismatch_accepted_and_continued',reason=str(again_error),reads=titles,
                              chosen=chosen,booked=booked,input_sent=False)
        if tick.page=='GIFT_GET' and tick.state.get('initial_receipt'):
            from ...gifts import initial_gifts
            from ...common.storage import write_json
            post_records=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])]
            post_title=initial_gifts.receipt_name(post_records,tick.settled.get('size') or (1920,1080))
            current=tick.state['initial_receipt']['title']
            successor=(tick.settled_page in ('GIFT_SEARCH','THEME_PACKS','MAP') or
                       (tick.settled_page=='GIFT_GET' and post_title and not initial_gifts.same_name(post_title,current)))
            if successor:
                tick.d=self.initial_transaction.data
                tick.d.setdefault('acknowledged',[]).append(dict(title=current,receipt=tick.state['initial_receipt']['proof'],successor=str(frame_file(tick.directory))))
                tick.d['receipt_pending']=None;write_json(self.initial_transaction.path,tick.d)
                tick.state['initial_receipt']=None
            else:
                # Not proven: re-read twice, then book it and go on (player, 2026-12-10).
                reads=[post_title]
                for attempt in range(MISMATCH_REREADS):
                    again=self._observe()
                    again_page=again.get('scene')
                    again_title=initial_gifts.receipt_name(
                        [Text(t['text'],tuple(t['box']),t['score']) for t in again.get('ocr',[])],
                        again.get('size') or (1920,1080))
                    reads.append(again_title)
                    self.note('mismatch_reread',page=again_page,reason='initial_gift_receipt_successor_not_proven',
                              attempt=attempt+1,read=again_title,input_sent=False)
                    if (again_page in ('GIFT_SEARCH','THEME_PACKS','MAP') or
                            (again_page=='GIFT_GET' and again_title and not initial_gifts.same_name(again_title,current))):
                        break
                tick.d=self.initial_transaction.data
                tick.d.setdefault('acknowledged',[]).append(dict(title=current,receipt=tick.state['initial_receipt']['proof'],
                    successor=str(frame_file(tick.directory)),accepted_unproven=dict(reads=reads)))
                tick.d['receipt_pending']=None;write_json(self.initial_transaction.path,tick.d)
                tick.state['initial_receipt']=None
                self.note('mismatch_accepted_and_continued',reason='initial_gift_receipt_successor_not_proven',
                          reads=reads,input_sent=False)
        if tick.plan.get('reason')=='enable_hard_on_proven_floor_one' and not self._hard_switch_landed(tick.settled,tick.directory,tick.entry):
            tick.entry.update(passed=False,reason='hard_switch_successor_not_proven',stopped='unverified_hard_switch')
        if tick.plan.get('reason')=='the_floor_theme_pack_is_pulled_down_to_be_taken':
            from ..theme_vision import ThemeCatalog
            tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.settled.get('ocr',[])]
            try:
                self.theme_transaction.observe(self.run_id,map_header(tick.texts,tick.settled.get('size') or (1920,1080)),
                                               ThemeCatalog(ROOT/'assets/resource/base'),frame_file(tick.directory))
            except ValueError as error:
                tick.entry.update(passed=False,reason=str(error),stopped='unverified_theme_drag')

    def _receipt_successor_offers(self,record,page,directory):
        """The fresh offers that prove a floor-gift receipt's successor on this page.

        Both the settling path and the retained-evidence recovery path read the same
        page through here, because a proof one of them accepts and the other does not
        is how a cleared notice leaves a receipt that can never be booked.
        """
        next_free=None
        if page=='GIFT_PICK':
            from ...gifts.floor_gifts import observe as observe_gifts
            records=[Text(t['text'],tuple(t['box']),t['score']) for t in record.get('ocr',[])]
            offers,count=observe_gifts(records,record.get('size') or (1920,1080),self.floor_gift_catalog,
                image=latest_frame(directory)[0],select_box=self.controls.get('gift_pick.select_button'))
            if (count==dict(chosen=0,required=1) and offers
                    and all(o.selection_source.endswith('_free_select_button') for o in offers)):
                next_free=dict(count=count,source=offers[0].selection_source,
                    offer=self.floor_gift_transaction.signature(offers))
        next_reward=unselected_reward_successor(record) if page=='REWARD_CARD' else None
        return next_free,next_reward

    def _resolve_floor_receipt(self,floor_tx,page,name,directory,record=None):
        """Book an outstanding floor-gift receipt from retained evidence.

        Never re-sends input: the booked notice's own frame is re-read and its image
        hash checked, so the resolution rests on what the device already produced.
        The successor page has to prove itself the same way the settling path reads
        it; the recovery path is not a weaker rule, it is the same rule over a frame
        the run no longer has in hand.
        """
        from ...gifts import initial_gifts
        from ...gifts.floor_gift_transaction import retained_notice_name
        if record is None:return False
        from ...gifts.floor_receipt_recovery import recover_closed_receipts
        try:
            recovered=recover_closed_receipts(floor_tx,self.run_id,Path(directory).parent)
        except (ValueError,KeyError,TypeError,OSError):recovered=None
        if recovered:
            self.note('floor_gift_retained_chain_recovered',**recovered,input_sent=False)
            return True
        pending=floor_tx.data.get('pending') or {}
        try:
            retained=retained_notice_name(pending['proof'],Path(directory).parent)
        except (ValueError,KeyError,TypeError,FileNotFoundError,OSError):
            return False
        if not retained or not initial_gifts.same_name(retained,pending.get('printed') or pending['title']):return False
        next_free,next_reward=self._receipt_successor_offers(record,page,directory)
        try:
            label=floor_tx.observe_receipt(page,name,frame_file(directory),
                next_free_offer=next_free,next_reward_offer=next_reward)
        except ValueError:
            return False
        self.note('floor_gift_receipt_recovered',title=pending['title'],before=str(pending['proof']),
                  successor=str(frame_file(directory)),printed=name,substituted=label)
        return True

    def _book_floor_pick(self, settled, settled_page, directory, entry):
        """Book a sent pick from the page it led to, looking again while that page reads short.

        The press is out and is never repeated here. Raises the reading's or the
        transaction's own reason when the looks are spent or the page disagrees.
        """
        from ...gifts import floor_gifts
        tx = self.floor_gift_transaction
        for look in range(MISMATCH_REREADS + 1):
            if settled_page not in ('GIFT_PICK',) + tx.POST_PICK_PAGES:
                raise ValueError('floor_gift_selection_left_page')
            if settled_page != 'GIFT_PICK':
                # The pick took the page with it, which is what a taken pick does
                # (13 of 13 archived selects end on GIFT_GET); the successor page is
                # the receipt, so the count on a page that no longer exists cannot be
                # the evidence (D135).
                tx.observe_pick_left(settled_page, frame_file(directory))
                return
            try:
                offers, count = floor_gifts.observe(
                    [Text(t['text'], tuple(t['box']), t['score']) for t in settled.get('ocr', [])],
                    settled.get('size') or (1920, 1080), self.floor_gift_catalog,
                    image=_gift_picture(directory, self.observer),
                    select_box=self.controls.get('gift_pick.select_button'))
            except ValueError as error:
                if look == MISMATCH_REREADS:
                    raise
                self.note('mismatch_reread', page=settled_page, reason=str(error), attempt=look + 1,
                          input_sent=False)
                time.sleep(REREAD_PAUSE)
                settled = self._observe()
                settled_page = settled.get('scene')
                entry.update(settled=settled, page_after=settled_page, scene_after=settled_page)
                continue
            tx.observe_pick(offers, count, frame_file(directory))
            return
