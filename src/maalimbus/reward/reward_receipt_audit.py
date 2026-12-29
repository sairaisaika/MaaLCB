"""Read-only final payout proof; inputs and task success never imply receipt."""
from types import SimpleNamespace
import hashlib
import re
from pathlib import Path

from .paid_reward_action import entry_balance_receipt, measured_offer, summary_pass_receipt
from ..common.storage import read_json
from ..screen.vision import Text, find

PROOFS = {'claim': 'claim_proof', 'confirm': 'confirm_proof',
          'receipt': 'receipt_proof', 'pass': 'pass_receipt_proof'}


def load_frame(path):
    path = Path(path)
    record = read_json(path)
    digest = hashlib.sha256(path.with_suffix('.png').read_bytes()).hexdigest()
    if record.get('image_sha256') != digest or record.get('size') != [1920, 1080]:
        raise ValueError('Receipt frame bytes or layout differ')
    return record, dict(frame=str(path), png_sha256=digest)


def token(record, pattern, band):
    texts = [Text(t['text'], tuple(t['box']), t['score']) for t in record.get('ocr', [])]
    hits = find(texts, pattern, band, record['size'], .9)
    if len(hits) != 1:
        raise ValueError('Receipt caption/control missing or ambiguous')
    return hits[0]


def _load_proofs(claim):
    """The saved page behind each step of the claim, tied to its journal row."""
    for action, key in claim.proofs.items():
        frame, claim.bound = load_frame(claim.transaction[key])
        report = claim.reports[action]
        entries = report.get('steps')
        if (report.get('run_ledger', {}).get('run') != claim.scope
                or type(report.get('clicks_sent')) is not int or report['clicks_sent'] != 1
                or not isinstance(entries, list) or len(entries) != 1):
            raise ValueError('Reward input report scope/count differs')
        entry = entries[0]
        if (entry.get('label') != 'paid_reward_'+action or entry.get('action') != 'click'
                or entry.get('observation', {}).get('image_sha256') != claim.bound['png_sha256']):
            raise ValueError('Reward input not bound to receipt chain frame')
        x, y, w, h = entry['target']
        px, py = entry['click_point']
        if w <= 0 or h <= 0 or not x <= px < x+w or not y <= py < y+h or not 350 <= entry['delay_ms'] <= 750:
            raise ValueError('Reward touch evidence outside bounds')
        claim.frames[action] = frame
        claim.proof.append(claim.bound)


def _check_offer(claim):
    """The offer and its confirmation say the same cost the player allowed."""
    offer = claim.transaction.get('offer')
    if (claim.frames['claim'].get('scene') != 'RUN_REWARD_DIALOG'
            or claim.frames['claim'].get('reward_cost') != offer
            or not measured_offer(offer)
            or claim.transaction.get('reserved_modules') != offer['cost']):
        raise ValueError('Actual currency/cost/weekly claim evidence differs')
    token(claim.frames['claim'], r'^Claim$', (.62,.72,.71,.79))
    confirm = claim.frames['confirm']
    if offer['weekly'] == 0:
        if confirm.get('scene') != 'RUN_REWARD_CONFIRM':
            raise ValueError('Actual confirmation scene differs')
        token(confirm, r'^Claim the rewards\?$', (.35,.42,.65,.56))
    else:
        if confirm.get('scene') != 'RUN_REWARD_BONUS':
            raise ValueError('Actual bonus confirmation scene differs')
        lines = find([Text(t['text'],tuple(t['box']),t['score']) for t in confirm['ocr']],
                     r'.+', (.32,.44,.68,.53), confirm['size'], .9)
        question = ' '.join(t.text for t in sorted(lines,key=lambda t:(t.box[1],t.box[0])))
        if re.sub(r"['’]", '', question) != 'Spend your Weekly Bonuses, to claim the bonus rewards?':
            raise ValueError('Actual bonus question differs')
    token(confirm, r'^(?:[x×✕]\s*)?Cancel$', (.34,.64,.46,.73))
    token(confirm, r'^Confirm$', (.56,.64,.66,.73))
    for action, caption, band in (
            ('claim',r'^Claim$',(.62,.72,.71,.79)),
            ('confirm',r'^Confirm$',(.56,.64,.66,.73)),
            ('receipt',r'^Confirm$',(.43,.60,.58,.70)),
            ('pass',r'^Confirm$',(.43,.60,.58,.70))):
        if action not in claim.frames:continue
        control=token(claim.frames[action],caption,band)
        if list(control.box)!=claim.reports[action]['steps'][0]['target']:
            raise ValueError('Reward input target differs from the proven control')


def _check_receipt(claim):
    """The receipt, the pass level and the way back home belong to this claim."""
    if claim.onto_entry:
        balances = entry_balance_receipt(claim.frames['claim'], claim.frames['pass'])
        if balances is None or claim.transaction.get('receipt_proof') != claim.transaction.get('pass_receipt_proof'):
            raise ValueError('Balances on the entry page do not prove the payout')
        received_amount = balances['starlight_offer']
    elif claim.onto_summary:
        balances = summary_pass_receipt(claim.frames['claim'], claim.frames['pass'])
        if balances is None or claim.transaction.get('receipt_proof') != claim.transaction.get('pass_receipt_proof'):
            raise ValueError('The summary under the pass popup does not prove the payout')
        received_amount = balances['starlight_offer']
    else:
        token(claim.frames['receipt'], r'^Rewards Acquired$', (.39,.30,.61,.39))
        received_amount = int(token(claim.frames['receipt'], r'^[1-9]\d{0,5}$', (.47,.48,.54,.56)).text)
        token(claim.frames['receipt'], r'^Confirm$', (.43,.60,.58,.70))
    for pattern, band in ((r'^Pass Level Up$',(.40,.30,.61,.39)),
                          (r'^Pass Level$',(.29,.42,.38,.47)),
                          (r'^Battle Pass XP$',(.39,.42,.57,.49))):
        token(claim.frames['pass'], pattern, band)
    actual_level = token(claim.frames['pass'], r'^\d+$', (.29,.45,.38,.57))
    token(claim.frames['pass'], r'^Confirm$', (.43,.60,.58,.70))
    if received_amount != claim.amount or int(actual_level.text) != claim.level:
        raise ValueError('Stored receipt numbers differ from actual captions')
    home, claim.bound = load_frame(claim.home_path)
    if claim.onto_entry:
        # The entry page itself, or the question the game asks over it once the pass popup
        # is acknowledged ("Will you enter Mirror of ...?", pi-20261123-184215/frame-0005).
        if home.get('scene') == 'MIRROR_ENTRY':
            anchors = ((r'^Before Entry$',(.80,.18,.92,.25)), (r'^Enter$',(.82,.64,.91,.73)))
        elif home.get('scene') == 'ENTRY_CONFIRM':
            anchors = ((r'^Will you enter .+\?$',(.35,.42,.65,.52)), (r'^Enter$',(.56,.62,.66,.72)),
                       (r'^(?:[x×✕]\s*)?Cancel$',(.34,.62,.46,.72)))
        else:
            raise ValueError('Independent entry-page successor missing')
        for pattern, band in anchors:
            token(home, pattern, band)
    else:
        if home.get('scene') != 'HOME':
            raise ValueError('Independent HOME successor missing')
        for pattern, band in ((r'^Window$',(.60,.86,.69,.96)), (r'^Drive$',(.73,.86,.80,.96)),
                              (r'^Sinners$',(.66,.86,.74,.96)), (r'^Inventory$',(.46,.90,.55,.97))):
            token(home, pattern, band)


def verify(transaction, home_path, reports):
    claim = SimpleNamespace(transaction=transaction, reports=reports, home_path=home_path)
    claim.scope = claim.transaction.get('scope')
    if (not isinstance(claim.scope,str) or not claim.scope or any(claim.transaction.get(k) is not True for k in
            ('claim_sent', 'confirm_sent', 'receipt_ack_sent', 'pass_ack_sent'))):
        raise ValueError('Complete reward input intent chain missing')
    claim.amount, claim.level = claim.transaction.get('receipt_visible_amount'), claim.transaction.get('pass_level')
    if type(claim.amount) is not int or not 0 < claim.amount <= 999999 or type(claim.level) is not int or claim.level < 0:
        raise ValueError('Actual receipt amounts missing')
    # A payout claimed from the dungeon list has no receipt page and no receipt input: its
    # receipt is the balance difference read on the claim and pass frames, and it returns
    # to the Mirror entry page instead of the lobby (pi-20261123-182337).
    claim.onto_entry = claim.transaction.get('receipt_kind') == 'entry_balances'
    # A lost run pays onto its own summary: the pass popup over that summary is the
    # receipt (pi-20261123-235849), read again here from the two retained frames.
    claim.onto_summary = claim.transaction.get('receipt_kind') == 'summary_pass_popup'
    claim.proofs = {action: key for action, key in PROOFS.items()
              if not ((claim.onto_entry or claim.onto_summary) and action == 'receipt')}
    if set(claim.reports) != set(claim.proofs):
        raise ValueError('Complete reward input reports missing')
    claim.frames, claim.proof = {}, []
    _load_proofs(claim)
    _check_offer(claim)
    _check_receipt(claim)
    claim.proof.append(claim.bound)
    return dict(scope=claim.scope, payout_received=True, home_return=True,
                actual_amount=claim.amount, actual_pass_level=claim.level, proofs=claim.proof,
                module_balance_delta_verified=False, state_written=False)
