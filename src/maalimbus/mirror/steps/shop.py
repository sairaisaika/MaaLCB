"""The shop: read the shelf, choose, buy, and prove what was bought."""
from __future__ import annotations

import cv2
import hashlib
import numpy as np
import time
from pathlib import Path

from ...common.runtime_paths import ROOT
from ...gifts.gift_plan import wanted as wanted_gifts
from ...screen.vision import Text
from ...shop.shop_settings import carry_cap_for_visit
from ..frames import frame_file
from ..loop_limits import MISMATCH_REREADS, SHOP_LEAVE_REASON
from ..page_facts import _gift_score_policy, shop_state, unfit_shop


class ShopSteps:
    """The shop: read the shelf, choose, buy, and prove what was bought."""

    def _learn_unknown_offers(self, shop, catalog, facts, directory, state):
        """Count unrecognised gift offers; learn one after three reads, two alike.

        The player's rule (2026-12-10). A slot is a shelf position in this visit; a
        skill service ("Replace ...'s Skill") is not a gift and is not counted. The tier
        and badge are read off the card's icon, which has the fusion grid's layout.
        """
        from ...gifts import learned_gifts
        from ...gifts.fusion_grid import tier_of, badge_of
        image = None
        memory = state.setdefault('unknown_gift_reads', {})
        for offer in shop.get('offers') or ():
            name = str(offer.get('name') or '').strip()
            if not name or learned_gifts.is_service(name):
                continue
            known = facts.of(name) is not None or catalog.text_identity(name) is not None
            tier = badge = None
            if not known:
                if image is None:
                    image = cv2.imread(str(frame_file(directory).with_suffix('.png')))
                box = offer.get('click') or ()
                if image is not None and len(box) == 4:
                    cx, cy = box[0] + box[2] // 2, box[1] + box[3] // 2
                    size = (image.shape[1], image.shape[0])
                    for dx, dy in ((5, -7), (0, 0), (5, 0), (0, -7), (8, -10), (-5, -7)):
                        tier = tier_of(image, cx + dx, cy + dy, size)
                        if tier is not None:
                            badge = badge_of(image, cx + dx, cy + dy, size)
                            break
            slot = '%s:%s' % ((self.shop_transaction.data or {}).get('current_visit')
                              if getattr(self, 'shop_transaction', None) else None, offer.get('index'))
            learned = learned_gifts.observe(memory, slot, dict(text=name, keyword=badge, tier=tier), known)
            if learned is not None:
                new = learned_gifts.record(self.store.path.parent, learned, frame_file(directory))
                learned_gifts.add_to_facts(facts, [learned])
                self.note('unknown_gift_learned', gift=learned['name'], badge=learned['badge'],
                          tier=learned['tier'], reads=learned['reads'], new=new, input_sent=False)

    def _accept_shop_mismatch(self, shop_tx, page, record, directory, reason, error):
        """After the re-reads, close the shop's pending action as unproven and go on."""
        visit = (shop_tx.data or {}).get('current_visit')
        accepted = shop_tx.accept_unproven(self.run_id, visit, frame_file(directory), reason)
        self.note('mismatch_accepted_and_continued', page=page, reason=reason, error=error,
                  frame=record.get('frame'), accepted=accepted, input_sent=False)
        return self._result(page, None, False, None, waiting=True)

    def _shop_leave_swallowed(self, page, plan, entry):
        """Wait for another look after a Leave the shop did not answer; None for other plans.

        Leave spends nothing and the page still shows the shop, so the next look may press
        it again. `SHOP_LEAVE_TRIES` bounds that, not the viewport ladder: the ladder is
        kept per page name, so one lost press in an earlier shop could have spent it.
        """
        if plan.get('reason') != SHOP_LEAVE_REASON or entry.get('reason') != 'unexpected_successor':
            return None
        entry['handled_retry'] = True
        entry['stopped'] = 'click_was_swallowed_by_the_game'
        self.note('window_click_swallowed', page=page, target=list(plan['target']),
                  attempt=self.state.get('shop_leaves'), reason=plan.get('reason'),
                  input_helpers=self.input_helper_line())
        time.sleep(self.settings.interval)
        return self._result(page, plan.get('target'), True, None, waiting=True)

    def _final_floor_shop(self, state):
        """Whether this shop is on floor 5 of the open run (shop_settings.final_floor_shop)."""
        from ...shop.shop_settings import final_floor_shop
        if self.store is None:
            return False
        return final_floor_shop(active=(self.store.data or {}).get('active') or {},
                                scope=self.run_id, observed_floor=state.get('floor_now'))

    def _shop_review_samples(self, visit, names, keywords):
        key = (self.run_id, visit, tuple(sorted(names)), tuple(sorted(keywords)))
        cached, samples = getattr(self, '_shop_review_cache', (None, []))
        if key == cached:
            return samples
        from ...learning.shop_learning import verified_samples
        try:
            samples = verified_samples(self.store.path.parent.parent/'build/learning-review/shop',
                                       names, keywords)
        except (ValueError, OSError) as error:
            samples = []
            self.note('shop_learning_unavailable', reason=str(error), input_sent=False)
        self._shop_review_cache = key, samples
        return samples

    def _step_read_notice(self, tick):
        """A skill chooser or a notice over the page, and the map's own preparation."""
        if not tick.skill_chooser and tick.skill_question is None and not tick.resume_hold and not tick.settings.observe_only and tick.shop_tx is not None and tick.shop_tx.data and tick.shop_tx.data.get('pending') and tick.page not in ('SHOP','SHOP_PURCHASE'):
            pending=tick.shop_tx.data['pending']
            # A purchase's own ``E.G.O Gift GET!`` notice is the one successor a pending
            # purchase may be answered through, and it is answered exactly once: the
            # acknowledgement is written down before the click goes out, so a run that
            # restarts on the notice it already acknowledged stops instead of clicking the
            # same notice twice.  Anything else -- another pending kind, a purchase whose
            # notice was already acknowledged, an unread notice, observe-only -- keeps the
            # pending bytes untouched and stops the run where it stands.
            answerable=(tick.page=='GIFT_GET' and not tick.settings.observe_only
                        and pending.get('kind')=='purchase'
                        and pending.get('stage')=='confirm_intent'
                        and not pending.get('overlay_acknowledgement'))
            # A purchase intent's own click can land on a service modal instead of the
            # shop's question: the live window-20261012-210547 spent its surplus on the
            # shelf offer "Replace Don Qubote's Sil" and got the skill-replacement
            # chooser.  The shelf whose receipt has to be read is behind that modal, so
            # the modal is dismissed through its own close control (the next step's
            # UNKNOWN_DIALOG plan) and the page after it is where the intent is either
            # booked or dropped unspent.  Nothing else is allowed through: any other
            # successor still keeps the pending bytes untouched and stops the run.
            recoverable=(tick.page=='UNKNOWN_DIALOG' and not tick.settings.observe_only
                         and pending.get('kind')=='purchase'
                         and pending.get('stage')=='card_intent')
            if answerable:
                from ...shop.shop_transaction import ShopNoticeNameUnproven
                try:
                    tick.notice_ack=tick.shop_tx.preview_overlay_acknowledgement(
                        self.run_id,pending['visit'],frame_file(tick.directory))
                except ShopNoticeNameUnproven as error:
                    waits=tick.state.setdefault('shop_settle_waits',{})
                    tick.key='shop_notice_name:'+pending['before']['png_sha256']
                    waits[tick.key]=waits.get(tick.key,0)+1
                    self.note('shop_notice_name_wait',page=tick.page,frame=tick.record.get('frame'),item=pending['name'],
                              attempt=waits[tick.key],input_sent=False)
                    if waits[tick.key]<=tick.settings.transaction_waits:
                        return self._result(tick.page,None,False,None,waiting=True)
                    return self._accept_shop_mismatch(tick.shop_tx,tick.page,tick.record,tick.directory,
                                                      'shop_notice_name_unproven',str(error))
                except (ValueError,OSError) as error:
                    waits=tick.state.setdefault('shop_settle_waits',{})
                    tick.key='shop_notice:'+str(error)+':'+str(pending.get('before',{}).get('png_sha256'))
                    waits[tick.key]=waits.get(tick.key,0)+1
                    if waits[tick.key]<=MISMATCH_REREADS:
                        self.note('mismatch_reread',page=tick.page,reason=str(error),attempt=waits[tick.key],input_sent=False)
                        return self._result(tick.page,None,False,None,waiting=True)
                    return self._accept_shop_mismatch(tick.shop_tx,tick.page,tick.record,tick.directory,str(error),str(error))
            elif recoverable:
                self.note('shop_receipt_recovery_modal',page=tick.page,stage=pending.get('stage'),
                          reason='the_intent_click_opened_a_modal_and_the_shop_is_behind_it',
                          input_sent=False)
            else:
                self.note('shop_receipt_blocked',page=tick.page,frame=tick.record.get('frame'),
                          pending_kind=pending.get('kind'),pending_stage=pending.get('stage'),
                          scope=pending.get('scope'),visit=pending.get('visit'),
                          item=pending.get('name'),price=pending.get('price'),
                          expected_page='SHOP',input_sent=False)
                waits=tick.state.setdefault('shop_settle_waits',{})
                tick.key='shop_blocked:'+str(tick.page)+':'+str(pending.get('before',{}).get('png_sha256'))
                waits[tick.key]=waits.get(tick.key,0)+1
                if waits[tick.key]<=MISMATCH_REREADS:
                    self.note('mismatch_reread',page=tick.page,reason='shop_receipt_successor_not_proven',
                              attempt=waits[tick.key],input_sent=False)
                    return self._result(tick.page,None,False,None,waiting=True)
                return self._accept_shop_mismatch(tick.shop_tx,tick.page,tick.record,tick.directory,
                                                  'shop_receipt_successor_not_proven',None)
        if tick.page=='MAP':
            tick.state.pop('shop_leaves',None)
            if not tick.settings.observe_only and tick.shop_tx is not None and tick.shop_tx.data:
                tick.visit=tick.shop_tx.data['current_visit']
                if not tick.shop_tx.data['visits'][tick.visit].get('closed'):
                    tick.shop_tx.close_visit(self.run_id,tick.visit,frame_file(tick.directory))
        return None

    def _step_shop(self, tick):
        """The shop: open its record, read the shelf, choose what to buy."""
        tick.on_shelf = tick.page == 'SHOP'
        tick.names=wanted_gifts(tick.state['gift_plan'],tick.settings.gift_keyword,fallback=())
        tick.keywords=[]
        tick.gift_vocabulary=()
        tick.profile=None
        tick.gift_facts=tick.catalog=None
        if self.store is not None:
            self._step_shop_wishes(tick)
        try:
            if not tick.settings.observe_only:
                decided = self._step_shop_visit(tick)
                if decided is not None:
                    return decided
        except (ValueError,OSError) as error:
            # The player's rule (2026-12-10, again 2026-12-11): a shop reading that
            # does not fit never ends the run. The page is read twice more; then
            # whatever the shop left pending is booked unproven and this visit buys
            # nothing more -- the plan leaves (or cancels a question), which spends
            # nothing. Live 2026-12-11 01:49 stopped here on a Super Shop counter.
            # A record this run cannot own (no scope, another run's scope) is no
            # reading: no input is sent without the run's own shop record.
            if isinstance(error,OSError) or 'scope' in str(error):
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,str(error))
                return self._result(tick.page,None,False,stopped,done=True)
            waits=tick.state.setdefault('shop_settle_waits',{})
            tick.key='shop_refused:'+str(error)
            waits[tick.key]=waits.get(tick.key,0)+1
            if waits[tick.key]<=MISMATCH_REREADS:
                self.note('mismatch_reread',page=tick.page,reason=str(error),attempt=waits[tick.key],input_sent=False)
                return self._result(tick.page,None,False,None,waiting=True)
            waits.pop(tick.key,None)
            accepted=None
            if tick.shop_tx is not None and (tick.shop_tx.data or {}).get('pending'):
                try:
                    accepted=tick.shop_tx.accept_unproven(self.run_id,tick.shop_tx.data.get('current_visit'),
                                                     frame_file(tick.directory),str(error))
                except (ValueError,OSError,KeyError,TypeError) as unbooked:
                    accepted=dict(unbooked=str(unbooked))
            self.note('mismatch_accepted_and_continued',page=tick.page,reason=str(error),
                      accepted=accepted,leaving_the_shop=True,input_sent=False)
            tick.shop_gave_up=True
            tick.shop=unfit_shop(tick.record)
        if not tick.shop_gave_up and not tick.settings.observe_only and tick.shop_tx.gave_up(tick.visit):
            # The visit's own record says so, so a restart in this shop leaves too.
            tick.shop_gave_up=True
            tick.shop=unfit_shop(tick.record)
            self.note('shop_visit_buys_nothing_more',page=tick.page,visit=tick.visit,
                      unproven=tick.shop_tx.unproven_total(tick.visit),leaving_the_shop=True,input_sent=False)
        if not tick.shop_gave_up:
            self._step_shop_shelf(tick)
        return None

    def _step_shop_wishes(self, tick):
        """What this team wants from a shelf: its gifts, keywords and recipes."""
        from ...gifts.gift_plan import shop_wanted
        from ...gifts.gift_vision import GiftCatalog
        tick.profile=self._saved_team()
        if tick.profile is None:raise ValueError('Current saved shop team absent')
        tick.catalog=GiftCatalog(ROOT/'assets/resource/base')
        from ...gifts.gift_fusion import FILE as FUSION_FILE,load as load_fusion_recipes
        fusion_recipes=load_fusion_recipes(ROOT/'assets/resource/base'/FUSION_FILE)
        # The carry cap spends only on names it knows are gifts; the recipe table
        # names gifts the pinned catalogue does not.
        from ...gifts.gift_facts import load as load_gift_facts
        tick.gift_facts=load_gift_facts(ROOT/'assets/resource/base')
        # Gifts learned from three reads join the facts under their system and
        # tier (learned_gifts), so the shop sorts them like any other.
        from ...gifts import learned_gifts
        learned_gifts.add_to_facts(tick.gift_facts,learned_gifts.load(self.store.path.parent))
        tick.gift_vocabulary=(tuple(tick.catalog.entries)+tuple(fusion_recipes.names)
                         +tuple(row['name'] for row in tick.gift_facts.by_name.values()))
        from ...shop.shop_priority import load as load_shop_priorities
        tick.explicit_priorities=load_shop_priorities(ROOT/'assets/resource/base/shop-priorities.json',tick.catalog)
        # The player's own weights from the Mirror task settings (shop_weights).
        from ...shop import shop_weights
        economic=set(tick.explicit_priorities)   # every packaged preset is an economic gift
        players,unread=shop_weights.load(self.store.path.parent,tick.catalog)
        tick.explicit_priorities=shop_weights.overlay(tick.explicit_priorities,players)
        final=self._final_floor_shop(tick.state)
        if final:
            tick.explicit_priorities=shop_weights.demote_economy(
                tick.explicit_priorities,economic,
                weight=_gift_score_policy()['economy_final_floor'])
        said=(self.run_id,final,tuple(sorted(players.items())),len(unread))
        if said!=getattr(self,'_shop_weights_said',None):
            self._shop_weights_said=said
            self.note('shop_manual_weights_applied',weights=players,problems=unread,
                      final_floor_economy_demoted=sorted(economic) if final else [],
                      input_sent=False)
        tick.names=shop_wanted(tick.profile,tick.catalog,tick.explicit_priorities,fusion_recipes,tick.gift_facts)
        tick.keywords=sorted(tick.profile.keywords)
        # Most important first (keyword_order.priority): fusion looks under the
        # first one, and every keyword here is kept out of a keyword fusion.
        from ...gifts.keyword_order import priority as keyword_priority
        tick.state['shop_keywords']=list(keyword_priority(tick.profile))
        self.note('shop_saved_team_plan',team=tick.profile.slot,keywords=tick.keywords,
                  wanted=tick.names,blocked=sorted(tick.profile.block),input_sent=False,
                  manual_priorities=tick.explicit_priorities,manual_weights_are_learned=False)

    def _step_shop_visit(self, tick):
        """This visit's record: settle a purchase still open, then count refreshes and purchases."""
        if tick.shop_tx is None:
            raise ValueError('shop_transaction_scope_missing')
        tick.d=tick.shop_tx.data
        if tick.d and tick.d.get('pending') and tick.on_shelf:
            decided = self._step_shop_settle_open(tick)
            if decided is not None:
                return decided
        tick.d=tick.shop_tx.data
        if tick.on_shelf:
            tick.visit=(tick.d['current_visit'] if tick.d and not tick.d['visits'][tick.d['current_visit']].get('closed')
                   else str(len(tick.d['visits'])+1 if tick.d else 1))
            # A faint counter on the first look is read again; the same faint
            # value on two looks opens the visit (shop_transaction.faint_reading).
            from ...shop.shop_transaction import faint_reading
            entry_looks=tick.state.get('shop_entry_faint') or {}
            if entry_looks.get('visit')!=(self.run_id,tick.visit):
                entry_looks=tick.state['shop_entry_faint']=dict(visit=(self.run_id,tick.visit),looks=[])
            faint_looks=entry_looks['looks']
            try:
                tick.shop_tx.begin_visit(self.run_id,tick.visit,frame_file(tick.directory),
                    learning_context=dict(keywords=tick.keywords,wanted=sorted(tick.names),reserve_coins=tick.settings.shop_reserve_coins),
                    agreed_coins=faint_looks[-1] if len(faint_looks)>=2 and faint_looks[-1]==faint_looks[-2] else None)
            except ValueError as error:
                reading=faint_reading([Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])],
                                      tick.record.get('size') or (1920,1080))
                if str(error)!='Unique high-confidence shop currency not proven':
                    raise
                if len(faint_looks)>=MISMATCH_REREADS:
                    # The reading seen most often is tried once more; if it
                    # still does not open the visit, the catch below leaves
                    # the shop without its own re-reads (already spent here).
                    tick.seen=[value for value in faint_looks+[reading] if value is not None]
                    tick.state.setdefault('shop_settle_waits',{})['shop_refused:'+str(error)]=MISMATCH_REREADS
                    if not tick.seen:
                        raise
                    chosen=max(set(tick.seen),key=lambda value:(tick.seen.count(value),len(tick.seen)-tick.seen[::-1].index(value)))
                    tick.shop_tx.begin_visit(self.run_id,tick.visit,frame_file(tick.directory),
                        learning_context=dict(keywords=tick.keywords,wanted=sorted(tick.names),reserve_coins=tick.settings.shop_reserve_coins),
                        agreed_coins=chosen)
                    self.note('mismatch_resolved_by_majority',reason=str(error),reads=faint_looks+[reading],
                              chosen=chosen,input_sent=False)
                    tick.state['shop_settle_waits'].pop('shop_refused:'+str(error),None)
                else:
                    faint_looks.append(reading)
                    self.note('mismatch_reread',page=tick.page,reason=str(error),attempt=len(faint_looks),
                              read=reading,input_sent=False)
                    return self._result(tick.page,None,False,None,waiting=True)
            tick.state.pop('shop_entry_faint',None)
        else:
            if not tick.d or not tick.d.get('pending') or tick.d['pending']['kind']!='purchase' or tick.d['pending']['stage']!='card_intent':
                raise ValueError('shop_purchase_question_has_no_unsent_matching_intent')
            tick.visit=tick.d['current_visit']
        tick.state['shop_refreshes']=tick.shop_tx.refreshes_used(self.run_id,tick.visit)
        tick.state['shop_bought']=list(tick.shop_tx.data['bought'])
        # A card this visit opened and cancelled twice is left on the shelf.
        held=tick.shop_tx.held_back(tick.visit)
        if held!=tick.state.get('shop_held_back'):
            self.note('shop_offers_held_back_after_repeated_cancels',names=held,
                      visit=tick.visit,input_sent=False)
        tick.state['shop_held_back']=held
        return None

    def _step_shop_settle_open(self, tick):
        """An input of this visit is still open: did the shelf answer it?"""
        shop_reconcile=(tick.shop_tx.reconcile_purchase if tick.d['pending']['kind']=='purchase' else tick.shop_tx.reconcile_refresh)
        kind=tick.d['pending']['kind']
        try:
            reconciled=shop_reconcile(self.run_id,tick.d['current_visit'],frame_file(tick.directory))
        except (ValueError,OSError) as error:
            # A refresh's successor frame can be caught while the shelf is still
            # being redrawn.  The live window of 2026-10-14 (run
            # pi-20261014-193945, frame-0004) read two of the six slots and the
            # counter still showed the pre-refresh coins, so that one frame
            # proved neither the delta nor the changed shelf.  Wait for a
            # settled frame instead of stopping -- bounded, and only for a
            # refresh: the pending intent stays unclaimed through the wait, so
            # nothing is booked by waiting, and an unchanged page still stops.
            tick.key=f'{kind}:{tick.d["current_visit"]}'
            waits=tick.state.setdefault('shop_settle_waits',{})
            if kind=='purchase':
                # The player's rule (2026-12-10): a mismatch is read twice
                # more, then the purchase is closed as unproven and the run
                # goes on. Live pi-20261210-112638 stopped here on
                # "Exact shop purchase currency delta not proven".
                pkey='shop_purchase_delta:'+str(tick.d['pending'].get('before',{}).get('png_sha256'))
                waits[pkey]=waits.get(pkey,0)+1
                if waits[pkey]<=MISMATCH_REREADS:
                    self.note('mismatch_reread',page=tick.page,reason=str(error),
                              attempt=waits[pkey],input_sent=False)
                    return self._result(tick.page,None,False,None,waiting=True)
                return self._accept_shop_mismatch(tick.shop_tx,tick.page,tick.record,tick.directory,
                                                  'shop_purchase_delta_unproven',str(error))
            if kind!='refresh':
                raise
            if waits.get(tick.key,0)>=3:
                return self._accept_shop_mismatch(tick.shop_tx,tick.page,tick.record,tick.directory,
                                                  'shop_refresh_delta_unproven',str(error))
            waits[tick.key]=waits.get(tick.key,0)+1
            self.note('shop_refresh_settling',page=tick.page,kind=kind,
                      reason='the_refresh_successor_frame_is_mid_change',
                      error=str(error),attempt=waits[tick.key],input_sent=False)
            return self._result(tick.page,None,False,None,waiting=True)
        if not reconciled:
            tick.key='shop_currency:'+tick.d['pending']['before']['png_sha256']
            waits=tick.state.setdefault('shop_settle_waits',{})
            waits[tick.key]=waits.get(tick.key,0)+1
            self.note('shop_purchase_receipt_wait',page=tick.page,frame=tick.record.get('frame'),
                      item=tick.d['pending']['name'],attempt=waits[tick.key],input_sent=False)
            if waits[tick.key]<=tick.settings.transaction_waits:
                return self._result(tick.page,None,False,None,waiting=True)
            return self._accept_shop_mismatch(tick.shop_tx,tick.page,tick.record,tick.directory,
                                              'shop_purchase_balance_unreadable',None)
        self.note('shop_receipt_verified',kind=kind,input_sent=False)
        return None

    def _step_shop_shelf(self, tick):
        """Read the shelf and rank it."""
        learning=[]
        if (tick.on_shelf and tick.settings.shop_policy=='learned' and
                not tick.settings.observe_only and self.store is not None):
            learning=self._shop_review_samples(tick.visit,tick.names,tick.keywords)
        active = ((self.store.data or {}).get('active') or {}) if self.store else {}
        tick.visit_cap = carry_cap_for_visit(tick.settings.shop_carry_cap_coins, tick.settings.shop_reserve_coins,
                                        active=active, scope=self.run_id,
                                        observed_floor=tick.state['floor_now'])
        tick.shop = shop_state(tick.record, tick.names,
                          # A read-only window asks the shop record nothing but its data.
                          known_coins=(tick.shop_tx.held_coins() if tick.shop_tx is not None
                                       and not tick.settings.observe_only else ()),
                          bought=[entry['name'] for entry in tick.state['shop_bought']]
                                 +list(tick.state.get('shop_held_back') or ()),
                          refreshes_used=tick.state['shop_refreshes'],
                          refresh_limit=tick.settings.shop_refreshes,reserve_coins=tick.settings.shop_reserve_coins,
                          free_refresh_only=bool(tick.settings.shop_free_refresh_only),
                          policy=tick.settings.shop_policy,learning=learning,
                          blocked=sorted(tick.profile.block) if tick.profile else (),
                          carry_cap_coins=tick.visit_cap,
                          gift_names=tick.gift_vocabulary,
                          value_context=dict(floor=tick.state['floor_now'],keywords=tick.keywords))
        if tick.on_shelf and tick.shop and self.store is not None and tick.gift_facts is not None:
            try:
                self._learn_unknown_offers(tick.shop,tick.catalog,tick.gift_facts,tick.directory,tick.state)
            except Exception as error:  # learning is an extra: it never ends a run
                self.note('unknown_gift_learning_skipped', error=type(error).__name__,
                          detail=str(error)[:200], input_sent=False)
        if tick.on_shelf and not tick.settings.observe_only and tick.shop and tick.settings.shop_skill_mode!='off':
            from ...shop.shop_skill_policy import choose_skill_service
            from ...shop.shop_skill_vision import named_skill_services
            deployment=self.deployment_transaction.data if self.deployment_transaction else None
            current=tick.shop['buy'] or {}
            if current.get('why')!='gift_plan':
                attempted=tick.shop_tx.data['visits'][tick.visit].get('skill_service_attempts', ())
                service=choose_skill_service(named_skill_services(tick.record['ocr'],tick.record['size']),
                                             tick.shop['currency'],tick.settings.shop_reserve_coins,
                                             deployment,self.run_id,attempted,tick.profile.block if tick.profile else (),
                                             mode=tick.settings.shop_skill_mode)
                if service is not None:
                    tick.shop['buy']=service
        if tick.on_shelf and tick.settings.shop_skill_mode != 'off' and tick.record.get('frame_ref'):
            from ...evidence.native_image_archive import read_png
            from ...shop.shop_skill_vision import identity_skill_search
            if any(row['text'].strip().casefold() == 'id skill search' for row in tick.record['ocr']):
                try:
                    png = read_png(Path(tick.directory) / (tick.record['frame'] + '.png'))
                    if hashlib.sha256(png).hexdigest() == tick.record['image_sha256']:
                        pixels = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_COLOR)
                        search = identity_skill_search(tick.record['ocr'], pixels)
                        if search is not None:
                            self.note('shop_identity_skill_search_observed', frame=tick.record['frame'],
                                      image_sha256=tick.record['image_sha256'], **search, input_sent=False)
                except (OSError, ValueError, cv2.error):
                    pass  # The optional read cannot change the shop's plan.
        if tick.on_shelf and tick.shop:
            self._step_shop_judge(tick)
        self._step_shop_card(tick)

    def _step_shop_judge(self, tick):
        """Judge every offer on the shelf by the player's policy."""
        # A revive planned at this shop is booked from the shop's own counter: the
        # Heal Sinner service is paid for with the run's in-run currency, so the
        # step back onto the panel has to show it lower by exactly the price the
        # modal printed.  The receipt is consumed once, and a panel that does not
        # prove it is recorded instead of believed.
        receipt=tick.state.pop('revive_receipt',None)
        if receipt:
            before=receipt.get('coins_before'); cost=receipt.get('cost')
            after=tick.shop.get('currency')
            proof=dict(source='shop_currency_delta',
                       image_sha256=tick.record.get('image_sha256'))
            if (self.deployment_transaction is not None and isinstance(before,int)
                    and isinstance(after,int) and isinstance(cost,int)
                    and before-after==cost):
                self.deployment_transaction.book_revive(
                    receipt['card'],cost,before,after,proof=proof)
                self.note('shop_revive_booked',card=receipt['card'],cost=cost,
                          coins_before=before,coins_after=after,proof=proof,
                          reason='the_shop_s_own_counter_moved_by_the_price_the_modal_printed',
                          input_sent=False)
            else:
                self.note('shop_revive_receipt_not_proven',card=receipt.get('card'),
                          cost=cost,coins_before=before,coins_after=after,proof=proof,
                          reason='the_shop_s_counter_did_not_show_the_revive_price',
                          input_sent=False)
        # A key slot the deployment page's own proof could not field comes back
        # before the visit spends anything else: the operator's standing rule is
        # that a Sinner in the first seven slots of the saved order must be
        # revived, and the shop's Heal Sinner service is the only way back.  The
        # card list is the deployment transaction's own proof, never a guess at
        # a portrait, and the click box is the service's own two label tokens.
        from ...shop.shop_revive import heal_sinner,key_losses,saved_order,unavailable_sinners
        store_state=self.deployment_transaction.data if self.deployment_transaction is not None else None
        lost=key_losses(unavailable_sinners(store_state),saved_order(store_state))
        service=heal_sinner([Text(t['text'],tuple(t['box']),t['score']) for t in tick.record['ocr']],
                            tick.record.get('size')) if lost else None
        if service is not None:
            tick.shop['revive']={'box':list(service.box),'cost':service.cost,
                            'cost_box':list(service.cost_box) if service.cost_box else None,
                            'cards':lost}
            tick.state['revive_receipt']=dict(card=lost[0],cost=service.cost,
                                         coins_before=tick.shop.get('currency'))
            self.note('shop_revive_planned',cards=lost,cost=service.cost,
                      coins_before=tick.shop.get('currency'),
                      reason='a_key_saved_slot_is_dead_and_the_shop_sells_the_way_back',
                      input_sent=False)

    def _step_shop_card(self, tick):
        """Follow the opened card, and note what the shop offered."""
        self.note('shop_policy',mode=tick.settings.shop_policy,refresh_limit=tick.settings.shop_refreshes,
                  reserve_coins=tick.settings.shop_reserve_coins,
                  carry_cap_coins=tick.visit_cap,
                  decision=tick.shop.get('policy_trace'),input_sent=False)
        if tick.page=='SHOP' and tick.shop:
            chosen=tick.shop.get('buy') or {};offers=tick.shop.get('offers') or []
            from ...shop.shop_vision import wanted_offers,Offer
            # Reuse the exact matching/order function that chose the purchase.
            matches=wanted_offers([Offer(o['index'],o['name'],(),o['price'],None,tuple(o['click']) if o.get('click') else None) for o in offers],tick.names,
                [entry['name'] for entry in tick.state['shop_bought']])
            ranks={o.index:len(matches)-n for n,o in enumerate(matches)}
            rows=[]
            for offer in offers:
                price=offer['price'];eligible=offer['index'] in ranks
                affordable=price is not None and tick.shop['currency'] is not None and price<=tick.shop['currency']-tick.settings.shop_reserve_coins
                rows.append(dict(name=offer['name'],price=price,manual_weight=(tick.explicit_priorities if tick.profile else {}).get(offer['name'],0),
                    score=ranks.get(offer['index']),status='可购买' if eligible and affordable else '不在候选队列' if not eligible else '超过可用金币',
                    chosen=chosen.get('index')==offer['index']))
            self.note('shop_decision_ranking',ranking=rows,currency=tick.shop['currency'],reserve=tick.settings.shop_reserve_coins,
                refresh_limit=tick.settings.shop_refreshes,refreshes_used=tick.state['shop_refreshes'],
                carry_cap_coins=tick.visit_cap,reason=tick.shop['reason'],learning=tick.shop.get('policy_trace'),input_sent=False)
        if tick.page=='SHOP_PURCHASE' and tick.shop:
            from ...shop.shop_vision import (matching_purchase_question, native_purchase_dialog,
                                      purchase_dialog_answer)
            tick.texts=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record['ocr']]
            pending=tick.shop_tx.data.get('pending') if tick.shop_tx is not None else None
            # The gate below decides whether this frame can answer the dialog at
            # all, and its three conditions live in two different objects (the
            # ledger's pending record and this frame's OCR). Write which one was
            # missing, so a cancelled purchase says why instead of looking like a
            # shop that refused to buy (D418).
            self.note('shop_pending_at_dialog',
                      present=pending is not None,
                      keys=sorted(pending) if isinstance(pending, dict) else None,
                      has_name=bool(pending and pending.get('name')),
                      has_price=bool(pending and pending.get('price')),
                      visit=tick.shop_tx.data.get('current_visit') if tick.shop_tx is not None else None)
            if pending and pending.get('name') and pending.get('price'):
                answer=purchase_dialog_answer(tick.texts,pending['name'],pending['price'],tick.record['size'],
                                              coins=pending.get('coins'))
                if answer is None:
                    tick.shop['confirm']=matching_purchase_question(tick.texts,pending['name'],pending['price'],tick.record['size'],coins=pending.get('coins'))
                    if tick.shop['confirm'] is None:
                        # The generic "Purchase E.G.O Gifts?" question prints no item
                        # name and no price, so a matcher that looks for both finds
                        # nothing and the loop cancels a purchase it had reserved
                        # (-185214: ten rounds of buy -> this dialog -> cancel). The
                        # dialog's own Purchase control is still the answer (D419).
                        dialog=native_purchase_dialog(tick.texts,tick.record['size'])
                        if dialog and dialog.get('purchase') is not None:
                            tick.shop['confirm']=dialog['purchase']
                            self.note('shop_generic_dialog_confirm',
                                      text=getattr(dialog['purchase'],'text',None),
                                      box=list(getattr(dialog['purchase'],'box',()) or ()))
                elif answer[0]=='purchase':
                    tick.shop['confirm']=answer[1]
                else:
                    # The modal's own Cancel answers a question this project did not
                    # reserve, so the shelf is re-read on the next frame instead of
                    # the run ending over one unreadable band or a drifted counter.
                    tick.shop['cancel']=answer[1]
                    tick.shop['cancel_reason']='the_dialog_does_not_name_the_reserved_gift_at_its_price'
            else:
                # A question nobody reserved (the operator's own click, or a run that
                # died mid-dialog): nothing may authorize a purchase this project did
                # not plan, so the modal's own Cancel is the only input offered here.
                dialog=native_purchase_dialog(tick.texts,tick.record['size'])
                if dialog is not None:
                    tick.shop['cancel']=list(dialog['cancel'].box)
                    tick.shop['cancel_reason']='a_purchase_question_this_run_never_reserved'
        self.note('shop_offers', currency=tick.shop['currency'] if tick.shop else None,
                  reason=tick.shop['reason'] if tick.shop else 'shop_page_not_read',
                  buy=tick.shop['buy'] if tick.shop else None,
                  refresh=tick.shop['refresh'] if tick.shop else None,
                  confirm=tick.shop['confirm'] if tick.shop else None,
                  offers=tick.shop['offers'] if tick.shop else [])

    def _step_book_purchase(self, tick):
        """Purchases, skill replacements and the start of a battle."""
        tick.point = None
        if tick.page == 'SHOP_PURCHASE' and tick.plan.get('reason') == (
                'the_dialogs_own_cancel_answers_a_question_this_project_did_not_reserve'):
            # The modal is not the question this project reserved, so the reservation
            # is retired with the Cancel that answers it (shop_transaction.
            # retire_pending): a stale intent would otherwise keep the shelf from
            # being bought from at all -- every purchase would be refused as already
            # reserved -- and the run would loop on this one dialog.
            if tick.shop_tx is not None and tick.shop_tx.data.get('pending'):
                tick.shop_tx.retire_pending(self.run_id, tick.shop_tx.data['current_visit'],
                                       (tick.plan.get('detail') or {}).get('why'))
        if tick.page in ('SHOP','SHOP_PURCHASE') and tick.plan.get('reason') in (
                'buying_the_gift_the_gift_plan_asked_for',
                'spending_the_coins_this_visit_would_carry_out_on_the_shelf',
                'open_verified_frontline_skill_service',
                'refreshing_the_shelf_for_the_gift_the_plan_wants',
                'confirming_the_purchase_the_shop_asked_about'):
            self._step_book_shelf(tick)
        if tick.page=='GIFT_GET' and tick.notice_ack is not None:
            if list(tick.plan['target'])!=list(tick.notice_ack):
                raise ValueError('Shop notice target differs from the proved current control')
            tick.notice_ack=tick.shop_tx.reserve_overlay_acknowledgement(
                self.run_id,tick.shop_tx.data['pending']['visit'],frame_file(tick.directory),
                expected_target=tick.notice_ack)
            self.note('shop_notice_intent',page=tick.page,target=list(tick.notice_ack),
                      reason=tick.plan['reason'],receipt_pending=True,
                      acknowledgement=tick.shop_tx.data['pending']['overlay_acknowledgement'],
                      receipt_owner='returning_shelf_coin_delta_and_removed_offer')
        self._step_book_skill(tick)
        if tick.plan.get('reason')=='confirm_pending_deployment_reset_once':
            self.deployment_transaction.confirm_clear(self.run_id)
        if tick.plan.get('reason')=='battle_button_submits_the_team' and self.deployment_transaction is not None:
            self._step_book_battle(tick)

    def _step_book_shelf(self, tick):
        """Write down the purchase before its button is pressed."""
        tick.visit=tick.shop_tx.data['current_visit']
        if tick.plan['reason']=='open_verified_frontline_skill_service':
            target=tick.shop_tx.reserve_skill_service(self.run_id,tick.visit,tick.plan['detail']['name'],frame_file(tick.directory),
                tick.settings.shop_skill_mode,tick.settings.shop_reserve_coins,self.deployment_transaction.data)
            self.note('shop_skill_service_intent',sinner=tick.shop_tx.data['pending']['skill']['sinner'],
                      target=target,input_sent=False)
        elif tick.plan['reason'] in ('buying_the_gift_the_gift_plan_asked_for',
                              'spending_the_coins_this_visit_would_carry_out_on_the_shelf'):
            target=tick.shop_tx.reserve_purchase(self.run_id,tick.visit,tick.plan['detail'],tick.shop['currency'],frame_file(tick.directory),
                reserve_coins=tick.settings.shop_reserve_coins,decision_context=dict(team=self.store.team_slot,
                keywords=tick.keywords,floor=tick.state['floor_now'],
                # Names, not the records: a record carries its own decision context, so
                # embedding them made each purchase embed the last and the store passed
                # the 2 MiB state guard after seven of them (live pi-20261014-082856
                # could then no longer start: the loop raised on its own shop store).
                owned_bought=[row.get('name') for row in tick.state['shop_bought']],
                wanted=list(tick.shop['wanted']),
                policy=tick.settings.shop_policy,policy_trace=tick.shop.get('policy_trace'),
                reserve_coins=tick.settings.shop_reserve_coins,refresh_limit=tick.settings.shop_refreshes,
                refreshes_used=tick.state['shop_refreshes'],offers=tick.shop['offers'],
                why=(tick.plan['detail'] or {}).get('why'),
                carry_cap_coins=tick.visit_cap))
        elif tick.plan['reason']=='refreshing_the_shelf_for_the_gift_the_plan_wants':
            target=tick.shop_tx.reserve_refresh(self.run_id,tick.visit,tick.plan['detail']['cost'],tick.shop['currency'],tick.settings.shop_refreshes,frame_file(tick.directory),reserve_coins=tick.settings.shop_reserve_coins)
        else:
            target=tick.shop_tx.reserve_confirm(self.run_id,tick.visit,frame_file(tick.directory))
        if list(target)!=list(tick.plan['target']):
            raise ValueError('Shop transaction target differs from planned current control')

    def _step_book_skill(self, tick):
        """Write down a skill replacement before its button is pressed."""
        if tick.skill_chooser and tick.plan.get('control_id') == 'shop.skill_cancel':
            tick.shop_tx.reserve_skill_service_cancel(self.run_id,tick.pending_skill['visit'],frame_file(tick.directory),
                                                 tick.plan['target'])
        if tick.skill_chooser and tick.plan.get('control_id') == 'shop.skill_confirm':
            target=tick.shop_tx.reserve_skill_confirm(self.run_id,tick.pending_skill['visit'],frame_file(tick.directory),
                tick.settings.shop_skill_mode,tick.settings.shop_reserve_coins,self.deployment_transaction.data,tick.plan['target'])
            self.note('shop_skill_confirm_intent',sinner=tick.shop_tx.data['pending']['skill']['sinner'],
                      price=tick.shop_tx.data['pending']['price'],target=target,input_sent=False)
        if tick.skill_question is not None and tick.plan.get('control_id') == 'shop.skill_question_confirm':
            target=tick.shop_tx.reserve_skill_question_confirm(self.run_id,tick.pending_skill['visit'],frame_file(tick.directory),
                                                          tick.plan['target'])
            self.note('shop_skill_question_confirm_intent',sinner=tick.shop_tx.data['pending']['skill']['sinner'],
                      price=tick.shop_tx.data['pending']['price'],target=target,input_sent=False)
        if tick.skill_chooser and tick.plan.get('control_id') == 'shop.skill_choice':
            selection=tick.shop_tx.reserve_skill_selection(self.run_id,tick.pending_skill['visit'],frame_file(tick.directory),
                tick.settings.shop_skill_mode,tick.settings.shop_reserve_coins,self.deployment_transaction.data,tick.plan['target'])
            self.note('shop_skill_selection_intent',selection=selection,confirm_authorized=False,input_sent=False)
