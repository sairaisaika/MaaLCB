"""Bounded Mirror payout execution under an explicit current-run budget."""
import time
from pathlib import Path

from ..screen import pages
from ..mirror import runner
from .paid_reward_action import prepare
from .reward_receipt_audit import verify
from ..common.storage import read_json, write_json, RunStore, ProfileStore

#: pause between reads of the loader that follows the last acknowledged receipt
LOADER_POLL_SECONDS=1.0
#: How many frames in a row may read as no page at all while the main menu draws itself
#: after the loader. Live pi-20261125-161038: Claim, Confirm, the receipt and the pass
#: were sent and proven, the loader ended, and frame-0506 was the main menu sliding in,
#: its bottom tabs still below the edge; the payout stopped as "successor not proven".
RETURN_UNREADABLE_READS=6

ACTIONS={'RUN_REWARD_DIALOG':'claim','RUN_REWARD_CONFIRM':'confirm',
         'RUN_REWARD_BONUS':'confirm','RUN_REWARD_RECEIPT':'receipt',
         'RUN_REWARD_PASS':'pass'}


def _note(journal, event, **fields):
    """Write one decision to the run's journal, when there is a journal to write to.

    Every other task action ends with `main_task_stopped` (`agent/recognition.py`), but the
    reward branch returns before that line: the payout -- the reason a run exists at all --
    was the one outcome the journal never held, which is why `clear_rate` could only ever
    measure the exploration half.  The journal is optional here because several callers
    (and the offline audits) pass a stand-in or nothing at all.
    """
    if journal is None or not hasattr(journal, 'record'):
        return
    journal.record(event, **fields)


#: What the task ends with when the game refuses the Claim for lack of modules.
MODULES_SHORT='not_enough_enkephalin_modules_for_the_payout'


def modules_short_notice(record):
    """The game's answer to Claim when the modules do not cover the offer: ``dict(cancel)`` or None.

    Live 2026-12-03 02:54 (pi-20261202-230230, frame-3647), over the reward dialog:
    "You don't have enough Enkephalin Modules." [662,486,590,34], "Would you like to go
    assemble some?" [708,524,498,33], "X Cancel" [710,720,142,36], "Confirm"
    [1106,720,116,36]. Confirm leads to the exchange; Cancel leaves everything as it was.
    """
    from ..screen.vision import Text, find
    if not isinstance(record,dict) or record.get('size')!=[1920,1080]:return None
    size=record['size']
    texts=[Text(t['text'],tuple(t['box']),t['score']) for t in record.get('ocr',[])]
    first=find(texts,r"^You don.?t have enough Enkephalin Modules\.?$",(.30,.42,.70,.50),size,.9)
    second=find(texts,r'^Would you like to go assemble some\?$',(.33,.46,.67,.54),size,.9)
    cancel=find(texts,r'^(?:[xX×✕]\s*)?Cancel$',(.34,.64,.46,.73),size,.9)
    confirm=find(texts,r'^Confirm$',(.56,.64,.66,.73),size,.9)
    if not (len(first)==len(second)==len(cancel)==len(confirm)==1):return None
    return dict(cancel=[int(value) for value in cancel[0].box])


def reconcile_refused_claim(config,scope):
    """Take back a Claim press that its own input report shows was refused; True when it did.

    For a task that ended on the notice before this reader existed: the report of the
    press (`reward-claim-input.json`) holds the page that followed it.
    """
    from .reward_claim_transaction import RewardClaimTransaction
    path=Path(config)/'user-reward-claim-transaction.json'
    try:
        tx=RewardClaimTransaction(path)
        held=tx.data or {}
        if (held.get('scope')!=scope or held.get('pending')!='claim' or not held.get('claim_sent')
                or held.get('confirm_sent')):
            return False
        report=(held.get('task_input_reports') or {}).get('claim')
        steps=read_json(Path(report)).get('steps') if report else None
        settled=steps[-1].get('settled') if steps else None
        if modules_short_notice(settled) is None:return False
        tx.reconcile_claim_refused(scope,report,MODULES_SHORT)
        return True
    except (ValueError,KeyError,OSError,TypeError,IndexError):
        return False


def action_for(record):
    # Receipt recognizers differ from page registry names; independent captions
    # are still required by prepare(), never inferred from this dispatch alone.
    from ..screen.vision import Text, find
    texts=[Text(t['text'],tuple(t['box']),t['score']) for t in record.get('ocr',[])]
    size=record.get('size')
    if size==[1920,1080]:
        if len(find(texts,r'^Rewards Acquired$',(.39,.30,.61,.39),size,.9))==1:return 'receipt'
        if len(find(texts,r'^Pass Level Up$',(.40,.30,.61,.39),size,.9))==1:return 'pass'
    return ACTIONS.get(record.get('scene'))


def entry_return(config,scope,record):
    """Is this entry page (or its "enter?" question) where a payout claimed from the list returns to?

    Only for this run's own transaction, after its pass popup was acknowledged on the
    balance receipt. On any other entry page the answer is no, and the entry page stays
    what it normally is: the place a new run starts from.
    """
    # The Enter that reopened the dialog is still being answered: once the pass popup is
    # acknowledged the game asks "Will you enter ...?" over the entry page
    # (pi-20261123-184215/frame-0005). Either page is where this route comes back to.
    if record.get('scene') not in ('MIRROR_ENTRY','ENTRY_CONFIRM'):return False
    path=Path(config)/'user-reward-claim-transaction.json'
    try:tx=read_json(path) if path.exists() else {}
    except (ValueError,OSError):return False
    return (bool(scope) and tx.get('scope')==scope and tx.get('receipt_kind')=='entry_balances'
            and tx.get('confirm_sent') is True and tx.get('pass_ack_sent') is True
            and not tx.get('completed'))


STAGE_NAMES={'claim':'点击领取','confirm':'确认领取','receipt':'确认到账回执','pass':'确认通行证升级'}


def _say(text):
    try:print('MaaLimbus 领奖流程 · '+text,flush=True)
    except (OSError,UnicodeError):pass


def finish(config,scope,home,*,journal=None):
    """Only audited inputs, actual receipts and HOME may advance rotation."""
    path=config/'user-reward-claim-transaction.json'
    tx=read_json(path)
    if tx.get('scope')!=scope or tx.get('completed'):
        raise ValueError('Current reward transaction missing or already complete')
    reports={action:read_json(Path(report)) for action,report in tx.get('task_input_reports',{}).items()}
    proof=verify(tx,home,reports)
    ledger=config/'user-run-ledger.json'
    data=read_json(ledger)
    active=data.get('active') or {}
    from ..mirror.run_wiring import payout_state
    lost=False
    if active:
        if active.get('id')!=scope or payout_state(active) is None:
            raise ValueError('Completed run scope differs before payout bookkeeping')
        lost=payout_state(active)=='lost'
        profiles={p.slot:p for p in ProfileStore(config/'user-team-profiles.json').load()}
        slots=data.get('team_slots')
        if not isinstance(slots,list) or not slots or any(slot not in profiles for slot in slots):
            raise ValueError('Current payout rotation references an unsaved team')
        store=RunStore(ledger,[profiles[slot] for slot in slots])
        if active.get('team')!=store.team_slot:
            raise ValueError('Completed run team differs from the retained queue cursor')
        # Save the verified HOME before bookkeeping. If the transaction write
        # after rotation fails, recovery checks the exact archived events and
        # finishes this transaction without rotating or clicking again.
        tx['bookkeeping_home']=str(home)
        write_json(path,tx)
        store.record(scope,'native-reward-task-receipt','reward_received',tx['receipt_proof'])
        store.record(scope,'native-reward-task-home','entry_returned',home)
    else:
        import hashlib
        matches=[r for r in data.get('receipts',[]) if r.get('id')==scope]
        # A lost run that was paid out is filed with the runs that did not finish.
        filed=[r for r in data.get('abandoned',[]) if r.get('id')==scope and r.get('lost')]
        lost=not matches and len(filed)==1
        if lost:matches=filed
        if len(matches)!=1 or tx.get('bookkeeping_home')!=str(home):
            raise ValueError('Exact completed bookkeeping scope missing')
        archived=matches[0]
        won=archived.get('floors')==[1,2,3,4,5] and archived.get('victory')
        if not (won or lost) or not archived.get('reward'):
            raise ValueError('Archived payout completion missing')
        for event_id,kind,evidence in (
                ('native-reward-task-receipt','reward_received',tx['receipt_proof']),
                ('native-reward-task-home','entry_returned',home)):
            event=archived.get('events',{}).get(event_id,{})
            if event!=dict(kind=kind,floor=None,evidence=str(Path(evidence).resolve()),
                           sha256=hashlib.sha256(Path(evidence).read_bytes()).hexdigest()):
                raise ValueError('Archived bookkeeping evidence differs')
    tx.update(completed=True,pending=None,reward_received=True,
              receipt_chain=proof['proofs'],home_return_proof=str(home),
              module_balance_delta_verified=False)
    write_json(path,tx)
    from ..shop.shop_outcomes import refresh_scope
    learning=refresh_scope(config,scope,trigger='payout_home_archived',journal=journal)
    return dict(passed=True,reason='lost_run_payout_and_home_verified' if lost else 'mirror_payout_and_home_verified',
                task='rewards',lost=lost,
                reward_received=True,mail_daily_verified=False,verified_clear=False,proof=proof,
                purchase_learning=learning)


def _cancel_short_modules(config, directory, observer, journal, deadline, scope, sent, tracked):
    """Take the refused Claim back, cancel the notice, and keep the reward for later."""
    # The game refused the Claim: the modules on hand do not cover the offer.
    # Nothing was charged (only the question's Confirm pays). The press is
    # taken back with this frame as its proof, the notice is cancelled, and
    # the run keeps its rewards for a later start.
    from .reward_claim_transaction import RewardClaimTransaction
    RewardClaimTransaction(config/'user-reward-claim-transaction.json').reconcile_claim_refused(
        scope,str(runner.frame_file(directory)),MODULES_SHORT)
    _note(journal,'reward_claim_refused_by_the_game',scope=scope,reason=MODULES_SHORT,inputs_sent=sent)
    _say('模块不够付这次领奖，游戏没有扣任何东西；按取消，奖励留着下次领')
    def still_short(current):
        again=modules_short_notice(current)
        if again is None:raise ValueError('The notice about missing modules is gone')
        return again['cancel']
    runner.one_shot_click(tracked,observer,[0,0,1,1],label='paid_reward_short_cancel',
        deadline=deadline,journal=journal,rounds=2,interval=1,preflight=still_short)
    raise ValueError(MODULES_SHORT)


def _resume_bookkeeping(config, journal):
    """Finish what a payout that ended without an active run left to write."""
    txpath=config/'user-reward-claim-transaction.json'
    try:
        tx=read_json(txpath) if txpath.exists() else {}
    except (ValueError,OSError) as error:
        return dict(passed=False,reason=str(error),task='rewards',input_sent=False,
                    reward_received=False,mail_daily_verified=False)
    if tx.get('completed') and tx.get('reward_received') and tx.get('home_return_proof'):
        # The last process may have exited after the authoritative payout
        # commit but before optional labels were collected. Retry only the
        # label join; never repeat bookkeeping, rotation or device input.
        from ..shop.shop_outcomes import refresh_scope
        refresh_scope(config,tx.get('scope'),trigger='completed_payout_resume',journal=journal)
    if tx.get('bookkeeping_home') and not tx.get('completed'):
        try:
            result=finish(config,tx.get('scope'),Path(tx['bookkeeping_home']),journal=journal)
            result['input_sent']=False
            _note(journal,'reward_task_executed',scope=tx.get('scope'),passed=True,
                  reason=result.get('reason'),reward_received=True,inputs_sent=False,
                  resumed=True)
            return result
        except (ValueError,KeyError,OSError,RuntimeError) as error:
            _note(journal,'reward_task_skipped',scope=tx.get('scope'),reason=str(error),
                  inputs_sent=False,resumed=True)
            return dict(passed=False,reason=str(error),task='rewards',input_sent=False,
                        reward_received=False,mail_daily_verified=False)
    return None


def execute(config,directory,observer,device,journal,*,deadline=None):
    config,directory=Path(config),Path(directory)
    deadline=deadline or time.monotonic()+90
    try:
        ledger=read_json(config/'user-run-ledger.json')
    except (ValueError,OSError) as error:
        _note(journal,'reward_task_skipped',scope=None,reason=str(error),inputs_sent=False)
        return dict(passed=False,reason=str(error),task='rewards',input_sent=False,
                    reward_received=False,mail_daily_verified=False)
    active=ledger.get('active') or {}
    scope=active.get('id')
    if not active:
        decided = _resume_bookkeeping(config, journal)
        if decided is not None:
            return decided
    from ..mirror.run_wiring import payout_state
    if not scope or payout_state(active) is None:
        _note(journal,'reward_task_skipped',scope=scope,
              reason='completed_mirror_run_required',inputs_sent=False)
        return dict(passed=False,reason='completed_mirror_run_required',task='rewards',input_sent=False,
                    mail_daily_verified=False,reward_received=False)
    if reconcile_refused_claim(config,scope):
        _note(journal,'reward_claim_refusal_reconciled',scope=scope,reason=MODULES_SHORT,inputs_sent=False)
    sent=0
    class TrackedDevice:
        def click(self,x,y):
            nonlocal sent
            sent+=1  # Count attempts even if the device or successor read fails.
            return device.click(x,y)
    tracked=TrackedDevice()
    def returning():
        # The game loads the main menu once the last receipt is acknowledged. Live
        # packaged-mirror-20261120-205012: Claim, Confirm, the receipt and the pass were
        # all sent and proven, frames 8 and 9 read LOADING, and the payout stopped as
        # "successor not proven" two seconds before HOME. A loader is a wait only after
        # this run's own receipt has been acknowledged; before that it proves nothing.
        txpath=config/'user-reward-claim-transaction.json'
        try:tx=read_json(txpath) if txpath.exists() else {}
        except (ValueError,OSError):return False
        return (tx.get('scope')==scope and tx.get('confirm_sent') is True
                and tx.get('receipt_ack_sent') is True and not tx.get('completed'))
    try:
        stages=0
        unreadable=0
        while stages<5:
            record=runner.observe(observer,deadline)
            if pages.is_loading(record.get('scene')) and returning():
                if time.monotonic()>=deadline:
                    raise ValueError('Reward return to HOME did not arrive before the deadline')
                time.sleep(LOADER_POLL_SECONDS)
                continue
            if pages.is_unreadable(record.get('scene')) and returning() and unreadable<RETURN_UNREADABLE_READS:
                # The main menu is drawing itself: read again, send nothing. Like the
                # loader, this is a wait only after this run's receipts were acknowledged,
                # and unlike it the wait is counted, because an unreadable page that
                # stays is a page this cannot name, not a transition.
                unreadable+=1
                _note(journal,'reward_return_page_not_readable_yet',scope=scope,read=unreadable,
                      limit=RETURN_UNREADABLE_READS,inputs_sent=False)
                time.sleep(LOADER_POLL_SECONDS)
                continue
            unreadable=0
            stages+=1
            from ..screen.page_names import name as page_name
            _say('画面：'+page_name(record.get('scene')))
            if record.get('scene')=='HOME' or entry_return(config,scope,record):
                result=finish(config,scope,runner.frame_file(directory),journal=journal)
                result['input_sent']=sent>0
                result['input_attempts']=sent
                _note(journal,'reward_task_executed',scope=scope,passed=True,
                      reason=result.get('reason'),reward_received=True,
                      inputs_sent=sent>0,resumed=False)
                return result
            short=modules_short_notice(record)
            if short is not None:
                _cancel_short_modules(config, directory, observer, journal, deadline, scope, sent, tracked)
            action=action_for(record)
            if action is None:raise ValueError('Reward page or successor not proven')
            _say('操作：'+STAGE_NAMES.get(action,action))
            def preflight(current):
                if action_for(current)!=action:raise ValueError('Fresh reward page changed')
                frame=runner.frame_file(directory)
                return prepare(action,read_json(frame),config,scope,str(frame))
            entry=runner.one_shot_click(tracked,observer,[0,0,1,1],label='paid_reward_'+action,
                deadline=deadline,journal=journal,rounds=3,interval=1,preflight=preflight)
            report=directory/('reward-'+action+'-input.json')
            write_json(report,dict(run_ledger=dict(run=scope),clicks_sent=1,steps=[entry]))
            txpath=config/'user-reward-claim-transaction.json'
            tx=read_json(txpath)
            tx.setdefault('task_input_reports',{})[action]=str(report)
            write_json(txpath,tx)
            if not entry['passed']:raise ValueError('Reward successor did not settle')
        raise ValueError('Reward task input bound reached')
    except (ValueError,KeyError,OSError,RuntimeError) as error:
        _note(journal,'reward_task_stopped',scope=scope,error=str(error),inputs_sent=sent,
              passed=False,reward_received=False)
        return dict(passed=False,reason=str(error),task='rewards',input_sent=sent>0,
                    input_attempts=sent,
                    reward_received=False,mail_daily_verified=False,verified_clear=False)
