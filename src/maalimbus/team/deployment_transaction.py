"""Reuse the visible saved order; change only a proven different order."""
from ..common.storage import read_json,write_json
class DeploymentTransaction:
    def __init__(self,path):self.path=path;self.data=read_json(path) if path.exists() else None
    def _can_reopen_reset(self,scope,order,count,numbers):
        from .team_vision import carries_saved_order
        d=self.data or {};pending=d.get('pending') or {}
        return bool(d.get('scope')==scope and d.get('order')==list(order)
            and not d.get('sequence') and not d.get('submitted') and not d.get('submit_pending')
            and pending.get('kind')=='clear' and not pending.get('confirm_sent')
            and count==(12,12) and pending.get('before')==12 and pending.get('capacity')==12
            and numbers and len(numbers)==12 and all(type(n) is int for n in numbers)
            and sorted(numbers)==list(range(1,13))
            and not carries_saved_order(numbers,order,count))
    def prepare(self,scope,order,count,numbers=None,unavailable=(),availability_proof=None):
        """What the page needs next: clear it, keep picking, or submit.

        The game keeps the previous encounter's deployment, so a page that already
        prints the saved order position on every card needs no clear at all -- the
        driver submits it (`numbers` is `team_vision.assignment_numbers` output).
        """
        saved_order=list(order)
        unavailable=list(unavailable)
        if unavailable and (not availability_proof or not availability_proof.get('accepted')
                or availability_proof.get('unavailable')!=unavailable
                or len(set(unavailable))!=len(unavailable) or any(i not in saved_order for i in unavailable)
                or count[1]!=len(saved_order)-len(unavailable)):
            raise ValueError('Unavailable deployment cards not independently proven')
        order=[i for i in saved_order if i not in unavailable]
        if count[1]!=len(order):raise ValueError('Current deployment capacity requires independent unavailable-card proof')
        d=self.data
        reopening=self._can_reopen_reset(scope,order,count,numbers)
        if reopening and d['pending'].get('reopen_count',0)>=2:
            raise ValueError('Deployment reset reopening budget exhausted')
        if d and (d.get('pending') or d.get('submit_pending')) and not reopening:
            raise ValueError('Unverified deployment input remains pending')
        if not d or d['scope']!=scope or d.get('submitted'):
            # A revive receipt is money the shop's own counter already took, so it outlives the
            # rewrite that clears the selection -- otherwise the next shop visit of the same run
            # reads a dead slot again and walks back into the picker it has already paid for.  The
            # in-run currency is spent per run, so a frame naming another scope inherits nothing.
            receipts=[row for row in d.get('revives') or ()] if d and d['scope']==scope else []
            d=dict(scope=scope,order=list(order),saved_order=saved_order,unavailable=unavailable,
                   availability_proof=availability_proof,sequence=[],pending=None,submitted=False,
                   revives=receipts);self.data=d;write_json(self.path,d)
        if d['order']==saved_order and d['order']!=order and not d['sequence'] and count[0]==0:
            d.update(saved_order=saved_order,order=order,unavailable=unavailable,availability_proof=availability_proof)
            write_json(self.path,d)
        if d['order']!=list(order):
            # A board that names another team changes the order before anything was
            # clicked: nothing has been reserved for the old order, so re-pointing the
            # card does not lose a transaction (D119 -- the pre-battle page can now be
            # adopted from the screen, and the rotation's order would otherwise stop the
            # run with 'Deployment order changed during selection').
            if not d.get('sequence') and not d.get('pending') and not d.get('submitted'):
                d.update(order=list(order), unavailable=list(unavailable))
                write_json(self.path,d)
            else:
                raise ValueError('Deployment order changed during selection')
        if (d['sequence'] and count[0]==0 and not d.get('pending') and not d.get('submitted')
                and not d.get('submit_pending')):
            # The game forgets an unsubmitted selection when it is closed: live
            # pi-20261128-013643 came back to the same battle's team page at 0/12 with
            # seven picks committed before the close. No input of ours is pending, so
            # nothing of ours can have emptied it; the picks start over and the lost
            # ones are kept for the record.
            d.setdefault('dropped_sequences',[]).append(list(d['sequence']))
            d['sequence']=[];write_json(self.path,d)
        if d['sequence'] and count[0]!=len(d['sequence']):raise ValueError('Participant count diverged from verified deployment')
        from .team_vision import carries_saved_order
        inherited=carries_saved_order(numbers,order,count)
        expected={card:position for position,card in enumerate(order[:count[0]],1)}
        contradicted=bool(numbers and any(value is not None and expected.get(card)!=value
                            for card,value in enumerate(numbers,1)))
        owed=bool(d.get('reset_owed')) and count[0]>0
        uncertain=not d['sequence'] and count[0]>0 and not inherited and not contradicted and not owed
        return dict(reset_required=owed or (not d['sequence'] and count[0]>0 and not inherited and contradicted),
                    reset_reopen_required=reopening,
                    order_verified=(d['sequence']==list(order)[:count[1]] and count[0]==count[1]) or inherited,
                    inherited_order=inherited,assignment=numbers,order_uncertain=uncertain,
                    order=list(order),unavailable=unavailable)
    def retire_after_restart(self,scope,page):
        """Forget unsubmitted picks a restart dropped (the game empties an unsubmitted team).

        Nothing on this record spends; the picks start over on the next team page and the
        dropped ones are kept for the record (`session_resume`).
        """
        d=self.data
        if not d or d.get('scope')!=scope or d.get('submitted'):
            raise ValueError('No unsubmitted deployment of this run to retire')
        d.setdefault('dropped_sequences',[]).append(list(d.get('sequence') or []))
        d.setdefault('retired_after_restart',[]).append(dict(page=page,pending=d.get('pending'),
            submit_pending=bool(d.get('submit_pending')),sequence=list(d.get('sequence') or [])))
        d.update(sequence=[],pending=None,submit_pending=False)
        write_json(self.path,d)
        return True
    def reserve_clear_reopen(self,scope,count,numbers,proof):
        """Reopen only an unconfirmed reset on a freshly proven unchanged full board.

        The original clear remains pending. Confirm/card/submit inputs are never
        repeated here; two reopen attempts survive process restarts.
        """
        import hashlib
        from pathlib import Path
        d=self.data or {};pending=d.get('pending') or {}
        if (not self._can_reopen_reset(scope,d.get('order',[]),count,numbers)
                or pending.get('reopen_count',0)>=2 or not isinstance(proof,dict)
                or proof.get('participants')!=list(count) or proof.get('numbers')!=list(numbers)
                or any(old.get('frame')==proof.get('frame')
                       or old.get('record_sha256')==proof.get('record_sha256')
                       for old in pending.get('reopen_proofs',[]))):
            raise ValueError('Fresh unconfirmed deployment reset reopening not proven')
        path=Path(proof.get('frame') or '')
        try:
            record=read_json(path)
            valid=(isinstance(record,dict) and record.get('scene')=='PRE_BATTLE_TEAM'
                and hashlib.sha256(path.read_bytes()).hexdigest()==proof.get('record_sha256')
                and hashlib.sha256(path.with_suffix('.png').read_bytes()).hexdigest()==proof.get('image_sha256')
                and record.get('image_sha256')==proof.get('image_sha256'))
        except (OSError,ValueError):valid=False
        if not valid:
            raise ValueError('Deployment reset reopening evidence changed')
        pending.setdefault('reopen_proofs',[]).append(dict(proof))
        pending['reopen_count']=pending.get('reopen_count',0)+1
        write_json(self.path,d)
    def reconcile_unavailable(self,scope,count,unavailable,proof):
        """Archive a proven no-op on a dead card, without counting it as selected."""
        d=self.data;p=d.get('pending') if d else None
        if not (d and d['scope']==scope and p and p['kind']=='card'
                and p['card'] in unavailable and count==(p['before'],p['capacity'])
                and proof and proof.get('accepted') and proof.get('image_sha256') and proof.get('frame')
                and proof.get('unavailable')==list(unavailable) and proof.get('participants')==list(count)
                and count[1]==12-len(set(unavailable))):
            raise ValueError('Pending unavailable card no-op not proven')
        d.setdefault('rejected_unavailable_inputs',[]).append(dict(intent=dict(p),proof=proof,
                                                               selected=False,recovery_input=False))
        d['pending']=None;write_json(self.path,d)
    def reconcile_toggled_off(self,scope,count,states,proof=None):
        """Retire a card click that removed its card from a board that had loaded full.

        A pre-battle page can be read while the game has not yet put the saved team on
        it: live pi-20261123-121915 read 0/12 with no badge, clicked the first card of
        the saved order, and the next frame showed 11/12 with every other card in the
        team and that one card out. The click did not add a card to an empty board, it
        took one off a full one. Nothing is unknown about the outcome once the board is
        read whole, so the intent is retired with its evidence; the board then
        contradicts the saved order and the existing clear-and-repick restores it.
        """
        d=self.data or {};p=d.get('pending') or {}
        card=p.get('card')
        if (d.get('scope')!=scope or p.get('kind')!='card' or p.get('before')!=0 or d.get('sequence')
                or type(card) is not int or not states or len(states)!=p.get('capacity')
                or tuple(count)!=(p['capacity']-1,p['capacity'])
                or states[card-1] in ('selected','backup')
                or any(state not in ('selected','backup') for index,state in enumerate(states,1) if index!=card)):
            raise ValueError('Pending card toggle-off on a full board not proven')
        d.setdefault('abandoned',[]).append(dict(intent=dict(p),scope=scope,proof=proof,
            reason='the_click_took_its_card_off_a_board_that_had_loaded_the_saved_team'))
        d['pending']=None;write_json(self.path,d)
    def retire_foreign(self,scope,reason=None):
        """Drop a card another run reserved, and keep the fact that it was given up.

        A pending card is only cleared by `observe`, which needs the party count of the
        battle that run submitted.  A run that ended first leaves the card in the ledger
        and the next run inherits a reservation it can never observe: measured on
        `evidence/runtime/packaged-mirror-20261024-061628`, a fresh run read
        `Deployment_transaction.pending` for 180 s, sent no click at all, and ended on
        `the_submitted_turn_never_showed_a_page`.  Retiring it is not spending: no
        currency, no input, and the abandonment is written where the ledger keeps its
        other evidence.
        """
        d=self.data or {}
        pending=d.get('pending')
        if not pending:
            return None
        # A new process may resume the same game run. Its intent is still owed.
        if not scope or not d.get('scope') or d.get('scope')==scope:
            return None
        d.setdefault('abandoned',[]).append(dict(intent=dict(pending),scope=d.get('scope'),
                                                 reason=reason))
        d['pending']=None
        write_json(self.path,d)
        return dict(scope=d.get('scope'),kind=pending.get('kind'),reason=reason)

    def intent(self,kind,count,card=None,then=()):
        d=self.data
        if d['pending']:raise ValueError('Deployment input already pending')
        if kind=='card' and card!=d['order'][len(d['sequence'])]:raise ValueError('Deployment click violates saved order')
        then=list(then or ())
        start=len(d['sequence'])+1
        if then and (kind!='card' or then!=d['order'][start:start+len(then)]):
            raise ValueError('Deployment click violates saved order')
        d['pending']=dict(kind=kind,before=count[0],capacity=count[1],card=card)
        if then:d['pending']['then']=then
        write_json(self.path,d)
    def observe(self,count):
        d=self.data;p=d['pending'];want=0 if p['kind']=='clear' else p['before']+1+len(p.get('then') or ())
        if count!=(want,p['capacity']):raise ValueError('Deployment successor participant count not proven')
        if p['kind']=='clear':d['sequence']=[];d.pop('reset_owed',None)
        else:d['sequence'].extend([p['card']]+list(p.get('then') or ()))
        d['pending']=None;write_json(self.path,d)
    def observe_burst(self,count,states):
        """Book the pressed run of cards that the board shows as picked.

        A burst presses several cards in one step; when the count says fewer landed,
        the board's own card states name which ones did. Only a leading run of the
        pressed cards is booked, because the saved order is a sequence: a gap means
        the later picks hold the wrong positions and the page has to be cleared.
        """
        d=self.data;p=d.get('pending') or {}
        pressed=[p.get('card')]+list(p.get('then') or ())
        if p.get('kind')!='card' or not p.get('then') or not states or len(states)!=p.get('capacity'):
            raise ValueError('Deployment burst outcome not proven')
        landed=[card for card in pressed if states[card-1] in ('selected','backup')]
        if tuple(count)!=(p['before']+len(landed),p['capacity']):
            raise ValueError('Deployment burst outcome not proven')
        d.setdefault('partial_bursts',[]).append(dict(pressed=pressed,landed=landed))
        if landed!=pressed[:len(landed)]:
            # A card in the middle did not land, so the later ones hold the wrong
            # positions. Nothing is booked; the page is cleared and picked again.
            d['dropped_sequences']=d.get('dropped_sequences',[])+[list(d['sequence'])+landed]
            d.update(sequence=[],pending=None,reset_owed=True);write_json(self.path,d)
            return None
        d['sequence'].extend(landed)
        d['pending']=None;write_json(self.path,d)
        return landed
    def confirm_clear(self,scope):
        d=self.data;p=d.get('pending') if d else None
        if not d or d['scope']!=scope or not p or p['kind']!='clear' or p.get('confirm_sent'):
            raise ValueError('Deployment reset confirmation is not authorized by pending clear')
        p['confirm_sent']=True;write_json(self.path,d)
    def revived_cards(self):
        """The deck cards a booked revive brought back, read from its own receipts."""
        return sorted({row['card'] for row in (self.data or {}).get('revives') or ()
                       if isinstance(row,dict) and isinstance(row.get('card'),int)})
    def book_revive(self,card,cost,coins_before,coins_after,proof=None):
        """Record a revive whose price is the currency delta the shop's own counter shows.

        The shop's Heal Sinner service is paid for out of the run's in-run currency, so the
        only receipt that proves it happened is the shop's counter moving by exactly the
        price its modal printed (live 2026-10-12: 3093 -> 2993 for Hong Lu's 100).  Any
        other delta is refused instead of booked: a revive the run cannot prove would let
        the next shop visit believe a dead slot is still fieldable.
        """
        d=self.data
        if not d:raise ValueError('No deployment store to book a revive against')
        if not isinstance(card,int) or not 1<=card<=12:
            raise ValueError('Revive receipt names no deck card')
        if not isinstance(cost,int) or cost<=0 or not isinstance(coins_before,int) \
                or not isinstance(coins_after,int) or coins_before-coins_after!=cost:
            raise ValueError('Revive receipt does not match the price the modal printed')
        d.setdefault('revives',[]).append(dict(card=card,cost=cost,coins_before=coins_before,
                                               coins_after=coins_after,proof=proof))
        write_json(self.path,d)
        return True
