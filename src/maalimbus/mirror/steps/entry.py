"""Entering a run: starting gifts, the team, Grace of Stars, Hard mode and the theme pack."""
from __future__ import annotations

import cv2
import json
import time

from ...common.runtime_paths import ROOT
from ...gifts.gift_plan import wanted as wanted_gifts
from ...screen import pages as page_vocabulary
from ...screen.vision import Text, node_preview
from ..frames import frame_file, latest_frame
from ..grace_vision import available_starlight, plan_purchases
from ..loop_limits import HARD_SWITCH_ATTEMPTS, MISMATCH_REREADS, REREAD_PAUSE, hard_presses
from ..page_facts import arrows_of, check_of
from ..run_wiring import entry_visit_over, reconcile, start_run_state


class EntrySteps:
    """Entering a run: starting gifts, the team, Grace of Stars, Hard mode and the theme pack."""

    def _starting_gift_systems(self):
        """The systems this run's starting gifts are taken for, '+'-joined, first one first.

        The player's own choice in the Mirror task wins. Left at "saved", they are the
        systems of the team that plays this run. Until 2026-12-20 they were looked up once
        per task, in the client's settings file: a rotation kept the first team's systems
        for every later run, and an old installation's file was read as well (live
        pi-20261210-104132: team 1, Bleed, opened its gifts with team 2's systems).
        """
        if not self.settings.gift_from_team or self.store is None:
            return self.settings.gift_keyword
        from ...gifts.initial_gifts import SYSTEMS
        from ...gifts.keyword_order import priority
        systems=priority(self._saved_team())
        # Only a system with a column on that page can be opened there.
        chosen=('+'.join(name for name in systems if name in SYSTEMS).lower()
                or self.settings.gift_keyword)
        said=(self.run_id,chosen)
        if said!=getattr(self,'_starting_systems_said',None):
            self._starting_systems_said=said
            self.note('starting_gift_systems',team=self.store.team_slot,systems=list(systems),
                      keyword=chosen,input_sent=False)
        return chosen

    def _step_entry(self, tick):
        """The pages of entering a run: starting gifts, the team, the graces."""
        tick.initial = None
        if tick.page == 'INITIAL_GIFTS':
            decided = self._step_initial_gifts(tick)
            if decided is not None:
                return decided
        decided = self._step_entry_team(tick)
        if decided is not None:
            return decided
        decided = self._step_grace_receipt(tick)
        if decided is not None:
            return decided
        if tick.page == 'STAR_GRACES':
            decided = self._step_graces(tick)
            if decided is not None:
                return decided
        elif tick.page!='STAR_CONFIRM':
            tick.state['grace_bought'] = set()
        return None

    def _step_initial_gifts(self, tick):
        """The starting gifts: which keyword, and which three."""
        from ...gifts import initial_gifts
        tick.records = [Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
        size=tick.record.get('size') or (1920,1080)
        tick.count=initial_gifts.counter(tick.records,size)
        image,_=latest_frame(tick.directory)
        if tick.count is None and self.initial_transaction is not None:
            again=self._reread_or_none(tick.page,'initial_gift_counter_or_transaction_missing')
            if again is not None:
                return again
        if tick.count is None or self.initial_transaction is None:
            stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'initial_gift_counter_or_transaction_missing')
            return self._result(tick.page,None,False,stopped,done=True)
        try:
            # A revived scope reuses its id while the counter on screen belongs to the
            # attempt being shown now; adopt it instead of claiming a mismatch.
            if self.initial_transaction.rebase_visible(self.run_id,tick.count,frame_file(tick.directory)):
                self.note('initial_gift_rebased',counter=list(tick.count))
            systems=self._starting_gift_systems()
            tick.d=self.initial_transaction.prepare(self.run_id,systems,tick.count,frame_file(tick.directory))
        except ValueError as error:
            stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,str(error))
            return self._result(tick.page,None,False,stopped,done=True)
        chosen,required=tick.count
        tick.point=reason=tick.gift=None
        rows=[initial_gifts.row_target(tick.records,size,i) for i in (1,2,3)]
        if chosen<required:
            preferences=wanted_gifts(tick.state['gift_plan'],systems,fallback=())
            # The plan's names count only when it has a list for the team's first
            # keyword: for Burn > Charge > Tremor the plan knows Charge alone, and a
            # tray left on the Charge column must not start a Burn team on Charge.
            first=str(systems or '').split('+')[0].strip().lower()
            if '+' in str(systems or '') and first not in {
                    str(k).strip().lower() for k in (tick.state['gift_plan'] or {}).get('teams',{})}:
                preferences=[]
            selected={x['title'] for x in tick.d['selected']}
            candidates_by_name={r[1]:(i+1,r[0]) for i,r in enumerate(rows) if r is not None}
            match=next((n for n in preferences if n in candidates_by_name and n not in selected),None)
            if match is None and (chosen or tick.state.get('initial_preview_requested')):
                # The plan names no gift this tray shows. The player's rule
                # (2026-11-29): take as many as the counter allows, from the team's
                # first keyword. A row is taken, top first, when the game's own
                # table files its gift under one of the team's keywords
                # (initial_gifts.keyword_row).
                from ...gifts.gift_facts import load as load_gift_facts
                match=initial_gifts.keyword_row(rows,selected,systems,
                                                load_gift_facts(ROOT/'assets/resource/base'))
            if match:
                row,box=candidates_by_name[match]
                tick.point=(box[0]+box[2]//2,box[1]+box[3]//2)
                tick.gift=dict(row=row,title=match)
                reason='the_starting_gift_row_is_taken_from_the_tray'
            elif not chosen and not tick.state.get('initial_preview_requested'):
                # A resumed catalogue may display another system's preview.
                # Open the configured group once before calling its offers
                # missing. Never clear or switch an already-selected gift.
                box=initial_gifts.group_target(tick.records,size,systems.title())
                if box:
                    tick.point=(box[0]+box[2]//2,box[1]+box[3]//2)
                    tick.state['initial_preview_requested']=True
                    self.note('initial_gift_preview_requested',keyword=systems,
                              previous_rows=[r[1] for r in rows if r is not None],
                              selection_count=chosen,attempt=1)
            else:
                again=self._reread_or_none(tick.page,'configured_initial_gift_not_offered')
                if again is not None:
                    return again
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'configured_initial_gift_not_offered')
                return self._result(tick.page,None,False,stopped,done=True)
        elif initial_gifts.selected_rows(image)!=sorted(x['row'] for x in tick.d['selected']):
            again=self._reread_or_none(tick.page,'initial_gift_selected_rows_not_proven')
            if again is not None:
                return again
            stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'initial_gift_selected_rows_not_proven')
            return self._result(tick.page,None,False,stopped,done=True)
        # `reason` is not part of this hand-off any more: the window layer writes the
        # two legal words itself, because a reason carried through a state dict was
        # invisible to the index that gates plan successors (D64).
        tick.initial=dict(chosen=chosen,required=required,point=tick.point,
                     keyword=systems if tick.gift is None else None,gift=tick.gift)
        return None

    def _step_entry_team(self, tick):
        """The gifts received, the record of a new run, and the team to enter with."""
        if tick.page=='GIFT_GET' and self.initial_transaction is not None:
            tick.d=self.initial_transaction.data
            if tick.d and tick.d['scope']==self.run_id and len(tick.d.get('acknowledged',[]))<len(tick.d['selected']):
                from ...gifts import initial_gifts
                tick.records=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
                title=initial_gifts.receipt_name(tick.records,tick.record.get('size') or (1920,1080))
                expected=tick.d['selected'][len(tick.d.get('acknowledged',[]))]['title']
                if not tick.d.get('receipt_pending') and not initial_gifts.same_name(title,expected):
                    again=self._reread_or_none(tick.page,'initial_gift_receipt_not_proven_or_pending',read=title)
                    if again is not None:
                        return again
                if tick.d.get('receipt_pending') or not initial_gifts.same_name(title,expected):
                    stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'initial_gift_receipt_not_proven_or_pending')
                    return self._result(tick.page,None,False,stopped,done=True)
                tick.state['initial_receipt']=dict(title=expected,proof=str(frame_file(tick.directory)))
        if tick.state.get('entry_reconciled') and entry_visit_over(tick.page):
            tick.state['entry_reconciled']=False
        if tick.page=='DUNGEON_TEAM' and self.store is not None and not tick.settings.observe_only and not tick.state.get('entry_reconciled'):
            previous_scope=self.run_id
            reconcile(self.store,page=tick.page,proof=frame_file(tick.directory))
            if not (self.store.data or {}).get('active'):
                # A new run is about to start: the team settings held for the run that
                # just ended (kept_for_the_run) are applied first (the Agent binds this).
                hook=getattr(self,'on_new_run',None)
                if hook is not None:
                    hook()
                # The payout and the queue the player set are in the file, not in this copy.
                self.store.reload_between_runs()
            self.run_id=self.store.start()
            tick.team['wanted']=self.store.team_slot
            self.result['run_ledger']=dict(path=str(self.store.path),run=self.run_id,
                                          team=self.store.team_slot,rotation=self.store.data['rotation'])
            if previous_scope!=self.run_id:
                # These files are named by scope. Preserve the old run's pending
                # evidence; never book the next run into an old shop/review file.
                from ...shop.shop_transaction import ShopTransaction
                from ...screen.unknown_exploration import Exploration
                self.shop_transaction=ShopTransaction(self.store.path.parent/f'user-shop-{self.run_id}.json')
                self.exploration=Exploration(self.store.path.parent/f'user-exploration-{self.run_id}.json',
                    self.store.path.parent.parent/'build/learning-review/transitions',self.run_id)
                start_run_state(tick.state)
                self.note('mirror_run_scope_changed',previous=previous_scope,current=self.run_id,
                          team=self.store.team_slot,rotation=self.store.data['rotation'],old_evidence_preserved=True)
            tick.state['entry_reconciled']=True
            tick.state['run_settled_itself']=False
            if self.grace_transaction is not None:
                # A launch reads the balance it can see: the previous session's number is
                # history once nothing is pending, and a run that resumed a dead session
                # would otherwise refuse every later frame as "changed outside purchases".
                stale = self.grace_transaction.data
                if not stale or stale.get('scope') != self.run_id:
                    self.grace_transaction.begin(self.run_id,tick.state['grace_wanted'],
                                                 tick.settings.grace_budget,frame_file(tick.directory))
                else:
                    # Same scope, resumed: keep the record of what was bought, drop the
                    # dead session's balance so this frame's number can be adopted.
                    self.grace_transaction.reset_baseline('the_session_resumed')
        if tick.page=='DUNGEON_TEAM' and tick.team and tick.team['selected']!=tick.team['wanted']:
            from ...team.team_navigation import prepare
            rows=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
            location=prepare((self.store.path.parent if self.store else tick.directory)/'user-team-navigation.json',
                             self.run_id,rows,tick.record.get('size') or (1920,1080),tick.team['wanted'])
            tick.team.update(visible_rows=location.get('rows',[]),visible_target=location.get('target'),navigation=location)
            self.note('team_list_search',wanted=tick.team['wanted'],selected=tick.team['selected'],navigation=location)
        return None

    def _step_grace_receipt(self, tick):
        """Graces already bought or still waiting for their proof."""
        tick.graces = None
        tick.transaction=self.grace_transaction
        if tick.page in ('STAR_GRACES','STAR_CONFIRM') and tick.transaction is not None:
            tick.records=[Text(t['text'],tuple(t['box']),t['score']) for t in tick.record.get('ocr',[])]
            tick.available=available_starlight(tick.records,tick.record.get('size') or (1920,1080),
                                          expect_zero=tick.transaction.is_zero_expected())
            try:
                if tick.page=='STAR_GRACES' and tick.transaction.data and tick.transaction.data.get('pending'):
                    recovered=tick.transaction.recover(self.run_id,tick.state['grace_wanted'],tick.settings.grace_budget,
                                                  tick.available,frame_file(tick.directory))
                    self.note('grace_purchase_recovered',card=recovered['card'],cost=recovered['cost'],
                              available=tick.available,input_sent=False,proof=str(frame_file(tick.directory)))
                if tick.settings.grace_auto:
                    priorities=[int(n) for n in tick.settings.graces.split(',') if n]
                    tick.costs=None
                    if tick.page=='STAR_GRACES':
                        from ..grace_vision import observed_board
                        image,_=latest_frame(tick.directory)
                        tick.board=observed_board(image,tick.records,priorities) if image is not None else None
                        if tick.board is None:raise ValueError('Automatic star candidate costs not proven')
                        tick.costs=tick.board['costs']
                    tick.state['grace_wanted']=tick.transaction.seal_auto(self.run_id,priorities,
                        tick.settings.grace_budget,tick.available,tick.costs,frame_file(tick.directory))
                tick.d=tick.transaction.validate(self.run_id,tick.state['grace_wanted'],tick.settings.grace_budget,tick.available)
                tick.state['grace_bought']=set(tick.d['selected'])
            except ValueError as error:
                # An unread balance is not a changed one, whatever the books call it.
                reason='starlight_available_balance_not_proven' if tick.available is None else str(error)
                unread=tick.available is None or reason.startswith('Automatic star candidate costs')
                again=self._reread_or_none(tick.page,reason,books=str(error)) if unread else None
                if again is not None:
                    return again
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,reason)
                return self._result(tick.page,None,False,stopped,done=True)
        if tick.page=='STAR_CONFIRM' and tick.transaction is not None:
            from ..grace_vision import conversion_state
            image,_=latest_frame(tick.directory)
            tick.graces=conversion_state(image,tick.records,ROOT/'assets/resource/base/image/navigation')
            complete=set(tick.transaction.data['selected'])==set(tick.state['grace_wanted'])
            tick.graces.update(complete=complete,incomplete=not complete)
        return None

    def _step_graces(self, tick):
        """The grace board: what is affordable and still wanted."""
        tick.records = [Text(item['text'], tuple(item['box']), item['score'])
                   for item in tick.record.get('ocr') or []]
        tick.available = available_starlight(tick.records, tick.record.get('size') or (1920, 1080),
                                        expect_zero=(tick.transaction is not None
                                                     and tick.transaction.is_zero_expected()))
        if tick.available is None:
            retry = self._unread_grace_retry(tick.state, tick.page,
                                             'starlight_available_balance_not_proven')
            if retry is not None:
                return retry
            stopped = self._record(tick.page, tick.record, tick.frame, tick.candidates, None,
                                   'starlight_available_balance_not_proven')
            self._detail(requested=tick.state['grace_wanted'],
                         bought=sorted(tick.state['grace_bought']))
            return self._result(tick.page, None, False, stopped, done=True)
        decided = self._step_grace_board(tick)
        if decided is not None:
            return decided
        decided = self._step_grace_buy(tick)
        if decided is not None:
            return decided
        return None

    def _step_grace_board(self, tick):
        """Read the board and plan the purchases inside the allowance."""
        from ..grace_vision import observed_board
        image, _ = latest_frame(tick.directory)
        tick.board=observed_board(image,tick.records,tick.state['grace_wanted']) if image is not None else None
        if tick.board is None:
            retry = self._unread_grace_retry(tick.state, tick.page,
                                             'configured_grace_costs_not_proven')
            if retry is not None:
                return retry
            stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'configured_grace_costs_not_proven')
            self._detail(requested=tick.state['grace_wanted'],
                         bought=sorted(tick.state['grace_bought']))
            return self._result(tick.page,None,False,stopped,done=True)
        from ..grace_vision import cost_at, owned_starlight
        tick.levels = tick.state.get('grace_levels') or {}
        stock_room = 0
        if int(tick.settings.grace_stock or 0) > 0:
            # The player allowed this plan to draw on the owned stock: read the stock
            # and what this page already takes from it.
            owned = owned_starlight(tick.records, tick.record.get('size') or (1920, 1080))
            if owned is None:
                retry = self._unread_grace_retry(tick.state, tick.page, 'starlight_owned_balance_not_proven')
                if retry is not None:
                    return retry
                stopped = self._record(tick.page, tick.record, tick.frame, tick.candidates, None,
                                       'starlight_owned_balance_not_proven')
                self._detail(requested=tick.state['grace_wanted'], bought=sorted(tick.state['grace_bought']))
                return self._result(tick.page, None, False, stopped, done=True)
            stock_room = max(0, min(int(tick.settings.grace_stock), owned[0]) - owned[1])
        tick.state['grace_stock_room'] = stock_room
        tick.state['grace_read_attempts'] = 0
        # What every card costs once it stands at the level asked for; a bought card
        # costs what it shows. The page's own number is checked again before a press.
        tick.costs = list(tick.board['costs'])
        for index in tick.state['grace_wanted']:
            if index not in tick.state['grace_bought']:
                tick.costs[index - 1] = cost_at(index, tick.levels.get(index, 0))
        spent = sum(tick.board['costs'][index-1] for index in tick.state['grace_bought'])
        # `available` is the allowance left less what is taken from the stock, so past
        # the allowance it is negative; the stock room is what may still be taken.
        tick.total_budget = min(tick.settings.grace_budget, spent + max(0, tick.available) + stock_room)
        tick.wanted = plan_purchases(tick.state['grace_wanted'], tick.total_budget,
                                bought=tick.state['grace_bought'], costs=tick.costs)
        tick.points = tick.board['points']
        self.journal.record('grace_purchase_plan', requested=tick.state['grace_wanted'],
                            bought=sorted(tick.state['grace_bought']), available=tick.available,
                            budget=tick.settings.grace_budget, costs=tick.board['costs'], next=tick.wanted,
                            levels={str(index): tick.levels.get(index, 0) for index in tick.state['grace_wanted']},
                            target_costs=tick.costs, stock_room=stock_room)
        return None

    def _step_grace_buy(self, tick):
        """Bind the next grace, or leave a board with nothing left to buy."""
        from ..grace_vision import level_of
        remaining = set(tick.state['grace_wanted']) - tick.state['grace_bought']
        if remaining and not tick.wanted:
            # The page's balance is the hard limit on how much of the configured set
            # one run can buy: live 2026-10-12 the Graces page offered 60 starlight
            # against a 100-starlight selection, so 2,4,5 were bought and the run
            # then refused the page forever (config/user-grace-transaction.json,
            # selected [2,4,5], spent 60). The wish list narrows onto the affordable
            # prefix -- the same freeze an automatic plan gets -- so the run can
            # leave the page, and what Enter verifies is that narrowed plan.
            try:
                narrowed=tick.transaction.seal_affordable(
                    self.run_id,[int(n) for n in str(tick.settings.graces).split(',') if n.strip()],
                    tick.settings.grace_budget,tick.total_budget,tick.costs,frame_file(tick.directory))
            except ValueError as error:
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,
                                     'configured_graces_incomplete_within_budget')
                self._detail(requested=tick.state['grace_wanted'],
                             bought=sorted(tick.state['grace_bought']), available=tick.available,
                             budget=tick.total_budget, unaffordable=sorted(remaining),
                             costs={index: tick.board['costs'][index - 1]
                                    for index in tick.state['grace_wanted']},
                             error=str(error))
                return self._result(tick.page,None,False,stopped,done=True)
            self.note('grace_selection_narrowed_to_the_affordable_prefix',
                      requested=sorted(tick.state['grace_wanted']),affordable=narrowed,
                      bought=sorted(tick.state['grace_bought']),available=tick.available,
                      budget=tick.total_budget,unaffordable=sorted(remaining))
            tick.state['grace_wanted']=narrowed
            tick.wanted=plan_purchases(tick.state['grace_wanted'],tick.total_budget,
                                  bought=tick.state['grace_bought'],costs=tick.costs)
        if tick.wanted and tick.wanted[0] in tick.points:
            card = tick.wanted[0]
            asked = tick.levels.get(card, 0)
            shown = level_of(card, tick.board['costs'][card - 1])
            if shown is None:
                # Neither one, two nor three times the card's base cost: the season's
                # cost table is out of date, and a press would buy at an unknown price.
                # One misread digit looks the same, so the card is read again first.
                again = self._reread_or_none(tick.page, 'grace_cost_is_not_a_known_level', card=card,
                                             cost=tick.board['costs'][card - 1])
                if again is not None:
                    return again
                stopped = self._record(tick.page, tick.record, tick.frame, tick.candidates, None,
                                       'grace_cost_is_not_a_known_level')
                self._detail(card=card, cost=tick.board['costs'][card - 1], asked_level=asked)
                return self._result(tick.page, None, False, stopped, done=True)
            if shown != asked:
                # The card's own + / ++ button first: it changes the level and the
                # price, selects nothing and spends nothing. Pressing the lit button
                # again returns the card to plain.
                tries = tick.state.setdefault('grace_level_tries', {})
                tries[card] = tries.get(card, 0) + 1
                if tries[card] > 2:
                    stopped = self._record(tick.page, tick.record, tick.frame, tick.candidates, None,
                                           'grace_level_not_set_after_two_presses')
                    self._detail(card=card, shown_level=shown, asked_level=asked,
                                 cost=tick.board['costs'][card - 1])
                    return self._result(tick.page, None, False, stopped, done=True)
                press = asked if asked else shown
                tick.graces = {'level_card': card, 'level': press, 'available': tick.available,
                          'box': list(tick.board['level_boxes'][card][press])}
                self.note('grace_level_press', card=card, shown_level=shown, asked_level=asked,
                          button=press, attempt=tries[card], input_sent=False)
            else:
                tick.graces = {'card': card, 'point': tick.points[card], 'available': tick.available}
        return None

    def _step_choose(self, tick):
        """The pages whose answer is chosen from what they show: a check, a pack, a node, a turn."""
        tick.check = check_of(tick.directory, tick.record, page=tick.page)
        tick.arrows = arrows_of(tick.directory)
        tick.difficulty = None
        tick.theme_choice=None
        if tick.page == 'THEME_PACKS':
            decided = self._step_choose_theme(tick)
            if decided is not None:
                return decided
        if tick.page == 'MAP' and tick.candidates and not self.state.get('map_committed'):
            self._step_choose_node(tick)
        elif tick.page != 'MAP':
            tick.state.pop('map_tried', None)
        if tick.page=='MAP' and not tick.candidates:
            # The stop the live loops keep reporting is `no_candidate_node_observed`, and the
            # two causes behind it read very differently: either the record carries a
            # different frame size than the evidence PNG the reading agrees with offline, or
            # the observation itself came back empty.  Record both with the same stop, so the
            # next run answers it instead of needing another instrumented pass.
            self.note('map_candidates_empty',scene=tick.record.get('scene'),
                      size=tick.record.get('size'),ocr=len(tick.record.get('ocr') or []),
                      reason='the_map_reader_offered_no_destination')
        if page_vocabulary.is_battle_hud(tick.page):
            # `turn_submitted` in the observation row was a hard-coded False the agent never
            # filled in (removed in this change); the turn the page shows this frame is the
            # honest reading, so the runner records it whenever it moves (D439).
            turn_now = tick.record.get('turn')
            if turn_now is not None and turn_now != tick.state.get('last_turn'):
                tick.state['last_turn'] = turn_now
                self.note('battle_turn_changed', turn=turn_now, page=tick.page,
                          reason='the_turn_badge_this_frame_is_not_the_one_we_last_read')
        tick.repeat_assignment = (page_vocabulary.is_battle_hud(tick.page)
                             and self._assign_already_sent(tick.record)
                             and tick.state.get('battle_previous') == 'assign')
        if tick.repeat_assignment:
            self.note('assign_skipped_same_turn', page=tick.page,
                      reason='this_turn_was_already_assigned')
        if page_vocabulary.is_battle_hud(tick.page) and tick.state.get('battle_speed') != 'on':
            from ...battle.battle_vision import speed_control
            speed = speed_control(tick.record.get('ocr') or [], tick.record.get('size') or (1920, 1080))
            if speed is not None and speed['state'] == 'max':
                # Already the fastest: nothing to press this battle.
                tick.state['battle_speed'] = 'on'
                self.note('battle_speed_already_max', input_sent=False)
            elif speed is not None and int(tick.state.get('battle_speed_presses') or 0) < 3:
                tick.plan_controls['battle.speed'] = speed['box']
                tick.state['battle_speed_opening'] = speed['state'] == 'lower'
        tick.preview = None
        if tick.page == 'NODE_PREVIEW':
            # Controls belong to this incoming observation, not the preceding
            # MAP record or a serialized/stale node_preview convenience field.
            tick.preview = node_preview([Text(str(item.get('text', '')),
                tuple(item.get('box') or (0, 0, 0, 0)), float(item.get('score') or 0.0))
                for item in tick.record.get('ocr') or []], tick.record.get('size') or (1920, 1080))
        return None

    def _step_choose_theme(self, tick):
        """The theme pack to take on this floor."""
        from ..theme_vision import ThemeCatalog, theme_page
        image, _ = latest_frame(tick.directory)
        if image is not None:
            tick.texts = [Text(t['text'], tuple(t['box']), t['score']) for t in tick.record.get('ocr', [])]
            locale = json.loads((ROOT/'assets/resource/en/locale.json').read_text(encoding='utf-8'))
            tick.difficulty = theme_page(image, ThemeCatalog(ROOT/'assets/resource/base'), tick.texts, locale)
        tick.progress=self._settle_hard_switch(tick.difficulty,tick.directory) if tick.difficulty and self.store is not None else {}
        if tick.difficulty=='normal' and self.store is not None:
            from ...screen.vision import find
            mode_boxes=ThemeCatalog(ROOT/'assets/resource/base').matches(image,'normal_mode',(.61,0,.83,.13))
            header=find(tick.texts,r'^SELECT\s*FLOOR\s*1\s*THEME\s*PACK$',(.38,.13,.63,.20),(1920,1080),.85)
            floor_one=len(header)==1 and len(mode_boxes)==1
            if tick.progress.get('pending') and not (floor_one and hard_presses(tick.progress)<HARD_SWITCH_ATTEMPTS):
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'difficulty_switch_pending')
                return self._result(tick.page,None,False,stopped,done=True)
            if floor_one and not (tick.progress.get('scope')==self.run_id and tick.progress.get('hard')):
                x,y,w,h=mode_boxes[0]
                tick.plan_controls['theme_packs.enable_hard']=[x+110,y+13,40,24]
        if tick.difficulty=='hard':
            from ..theme_vision import pack_candidates,recommend_pack
            from ...screen.vision import find
            if self.theme_transaction is None or self.theme_transaction.data.get('pending'):
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'theme_transaction_missing_or_pending')
                return self._result(tick.page,None,False,stopped,done=True)
            tick.profile=self._saved_team()
            cat=ThemeCatalog(ROOT/'assets/resource/base')
            choices=pack_candidates(image,tick.texts,cat)
            headers=find(tick.texts,r'^SELECT\s*FLOOR\s*[1-5]\s*THEME\s*PACK$',(.38,.13,.63,.20),(image.shape[1],image.shape[0]),.85)
            from ..pack_strategy import load as load_pack_facts
            from ...gifts.gift_fusion import FILE as FUSION_FILE,load as load_fusion_recipes
            owned_gifts=list((self.floor_gift_transaction.data or {}).get('selected') or [])                     if getattr(self,'floor_gift_transaction',None) is not None else []
            # Interstellar Travel (grace card 3): an unrecorded pack raises every
            # identity by 3 levels, three times at most (Huiji, 西西弗之镜).
            from ..pack_strategy import unrecorded_bonus
            grace=(getattr(self,'grace_transaction',None) and self.grace_transaction.data) or {}
            bonus=unrecorded_bonus(grace.get('selected') if grace.get('scope')==self.run_id else (),
                                   self.theme_transaction.unrecorded_taken(self.run_id))
            from ..pack_levels import assign as assign_pack_levels
            tick.levels=assign_pack_levels(choices,tick.texts)
            tick.theme_choice,ranking=recommend_pack(choices,tick.profile,load_pack_facts(ROOT/'assets/resource/base'),
                recipes=load_fusion_recipes(ROOT/'assets/resource/base'/FUSION_FILE),
                owned=owned_gifts,unrecorded_bonus=bonus,levels=tick.levels) if tick.profile else (None,[])
            if not tick.theme_choice or len(headers)!=1:
                # The packs slide in after the header: live 2026-12-11 00:23 a resumed
                # run read the floor-3 header while the cards were still fading in, no
                # pack name was read, and the run stopped on its first look.
                again=self._reread_or_none(tick.page,'theme_candidates_profile_or_floor_not_proven',
                                           packs=len(choices),headers=len(headers)) if tick.profile is not None else None
                if again is not None:
                    return again
                stopped=self._record(tick.page,tick.record,tick.frame,tick.candidates,None,'theme_candidates_profile_or_floor_not_proven')
                return self._result(tick.page,None,False,stopped,done=True)
            import re
            tick.theme_choice['floor']=int(re.search(r'[1-5]',headers[0].text).group())
            x,y,w,h=tick.theme_choice['box'];scale=image.shape[1]/1280
            tick.plan_controls['theme_packs.pack_01']=[int(x+w/2-20),int(y+70*scale-12),40,24]
            tick.plan_controls['theme_packs.pull_to']=[int(x+w/2-20),int(image.shape[0]*.925-12),40,24]
            self.note('theme_pack_recommendation',chosen=tick.theme_choice,ranking=ranking,required='hard')
        self.journal.record('difficulty_gate', difficulty=tick.difficulty,
                            frame=tick.frame, required='hard', verified_clear=False)
        return None

    def _with_switch_state(self, buttons):
        """The auto-assignment buttons, with whether each is seen switched on."""
        if not buttons:
            return buttons
        from ...battle.battle_vision import assignment_lit
        frame = frame_file(self.directory)
        image = cv2.imread(str(frame.with_suffix('.png'))) if frame is not None else None
        return dict(buttons, lit={mode: assignment_lit(image, buttons.get(mode))
                                  for mode in ('win_rate', 'damage') if buttons.get(mode)})

    def _hard_switch_path(self):
        return self.store.path.parent / 'user-difficulty-transaction.json'

    def _settle_hard_switch(self, difficulty, directory):
        """The saved Normal -> Hard press, settled by the mode this pack page shows.

        The press is written down before it is sent, and only the look right after it used
        to close the record. A switch that landed late left it pending for ever, and every
        later run that met Normal on floor 1 stopped on it, whichever run had written it.
        """
        from ...common.storage import read_json, write_json
        path = self._hard_switch_path()
        progress = read_json(path) if path.exists() else {}
        if not progress.get('pending') or self.settings.observe_only:
            return progress
        if progress.get('scope') != self.run_id:
            settled = dict(scope=progress.get('scope'), pending=None, abandoned=progress['pending'])
        elif difficulty == 'hard':
            settled = dict(scope=self.run_id, pending=None, hard=True, proof=str(frame_file(directory)))
        else:
            return progress
        write_json(path, settled)
        self.note('hard_switch_record_settled', mode=difficulty, record_of=progress.get('scope'),
                  attempts=hard_presses(progress), input_sent=False)
        return settled

    def _hard_switch_landed(self, settled, directory, entry):
        """Whether the pack page shows Hard after the press, looking again while it fades."""
        from ..theme_vision import ThemeCatalog, theme_page
        locale = json.loads((ROOT/'assets/resource/en/locale.json').read_text(encoding='utf-8'))
        for look in range(MISMATCH_REREADS + 1):
            if look:
                self.note('mismatch_reread', page='THEME_PACKS', reason='hard_switch_successor_not_proven',
                          attempt=look, input_sent=False)
                time.sleep(REREAD_PAUSE)
                settled = self._observe()
                entry.update(settled=settled, page_after=settled.get('scene'), scene_after=settled.get('scene'))
            image, _ = latest_frame(directory)
            texts = [Text(t['text'], tuple(t['box']), t['score']) for t in settled.get('ocr', [])]
            if image is not None and theme_page(image, ThemeCatalog(ROOT/'assets/resource/base'),
                                                texts, locale) == 'hard':
                self._settle_hard_switch('hard', directory)
                return True
        return False

    def _unread_grace_retry(self, state, page, reason):
        """Wait out a Grace page whose own reading did not prove this frame.

        The counter and the prices are re-read from the newest frame on every round, so
        a reading that fails describes one frame rather than the page: the live run that
        stopped on 'configured_grace_costs_not_proven' read card 4's price twice in the
        frame taken right after the purchase that re-rendered it, while the frame before
        and the frame seven rounds later both read it once
        (evidence/runtime/window-20261012-015054/frame-0005.json against frame-0003 and
        frame-0007). page_tries bounds the wait, and the round that gives up still stops
        with the same reason on the record.
        """
        if state['grace_read_attempts'] + 1 >= max(1, self.settings.page_tries):
            return None
        state['grace_read_attempts'] += 1
        self.note('grace_page_reread', page=page, attempt=state['grace_read_attempts'],
                  reason=reason, input_helpers=self.input_helper_line())
        time.sleep(self.settings.interval)
        return self._result(page, None, False, None, waiting=True)
