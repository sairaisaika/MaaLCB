"""The game refuses a Claim when the modules on hand do not cover it; the run keeps its rewards.

Live 2026-12-03 02:54 (pi-20261202-230230). The week had reset with Thursday's
maintenance, so the first run's reward dialog offered all three weekly bonuses for 18
modules and the task claimed it, as its setting says. That left 4 modules. The second
run cleared its five floors, its dialog asked for 5, Claim was pressed, and the game
answered with the notice below (frame-3647, as the installed OCR read it). The task did
not know the page and stopped; its transaction stayed at "Claim sent", which refuses a
second Claim for the same run for good.
"""
import copy

import pytest

import maalimbus.reward.reward_task as task
from maalimbus.reward.paid_reward_action import prepare
from maalimbus.reward.reward_claim_transaction import RewardClaimTransaction
from maalimbus.common.storage import read_json, write_json

NOTICE = dict(scene='UNKNOWN_DIALOG', size=[1920, 1080], ocr=[
    dict(text="You don't have enough Enkephalin Modules.", box=[662, 486, 590, 34], score=1.0),
    dict(text='Would you like to go assemble some?', box=[708, 524, 498, 33], score=.99),
    dict(text='X Cancel', box=[710, 720, 142, 36], score=.94),
    dict(text='Confirm', box=[1106, 720, 116, 36], score=1.0),
    dict(text='-5', box=[1434, 796, 36, 39], score=.99)])
DIALOG = dict(scene='RUN_REWARD_DIALOG', size=[1920, 1080],
              reward_cost=dict(currency='enkephalin_modules', cost=5, weekly=0), ocr=[
                  dict(text='To Window', box=[874, 800, 172, 33], score=1.0),
                  dict(text='Claim', box=[1242, 798, 94, 35], score=1.0),
                  dict(text='-5', box=[1432, 794, 40, 41], score=.94)])


def setup(config):
    write_json(config / 'user-mirror-settings.json', dict(auto_claim_modules=18))
    write_json(config / 'user-run-ledger.json',
               dict(active=dict(id='run', floors=[1, 2, 3, 4, 5], victory=True, reward=False)))
    return config / 'user-reward-claim-transaction.json'


def test_the_notice_is_read_by_both_lines_and_both_buttons():
    assert task.modules_short_notice(NOTICE) == dict(cancel=[710, 720, 142, 36])
    assert task.modules_short_notice(DIALOG) is None and task.modules_short_notice(None) is None
    for index in range(4):
        partial = copy.deepcopy(NOTICE)
        partial['ocr'].pop(index)
        assert task.modules_short_notice(partial) is None, index
    # Another dialog with the same two buttons is not this notice.
    other = copy.deepcopy(NOTICE)
    other['ocr'][0]['text'] = 'Claim the rewards?'
    assert task.modules_short_notice(other) is None


def test_a_refused_claim_may_be_pressed_again_and_an_unexplained_one_may_not(tmp_path):
    path = setup(tmp_path)
    assert prepare('claim', DIALOG, tmp_path, 'run', 'frame-a') == [1242, 798, 94, 35]
    # Pressed, and nothing said why the dialog is back: a second press stays refused.
    with pytest.raises(ValueError):
        prepare('claim', DIALOG, tmp_path, 'run', 'frame-b')
    RewardClaimTransaction(path).reconcile_claim_refused('run', 'frame-notice', task.MODULES_SHORT)
    held = read_json(path)
    assert held['pending'] == 'reserved' and not held['claim_sent'] and held['reserved_modules'] == 5
    assert held['claim_refusals'] == [dict(proof='frame-notice', reason=task.MODULES_SHORT, claim_proof='frame-a')]
    assert prepare('claim', DIALOG, tmp_path, 'run', 'frame-c') == [1242, 798, 94, 35]
    assert read_json(path)['pending'] == 'claim' and read_json(path)['claim_proof'] == 'frame-c'


def test_after_a_refusal_only_the_offer_that_was_reserved_is_claimed(tmp_path):
    path = setup(tmp_path)
    prepare('claim', DIALOG, tmp_path, 'run', 'frame-a')
    RewardClaimTransaction(path).reconcile_claim_refused('run', 'frame-notice', task.MODULES_SHORT)
    dearer = copy.deepcopy(DIALOG)
    dearer['reward_cost'].update(cost=6, weekly=1)
    with pytest.raises(ValueError):
        prepare('claim', dearer, tmp_path, 'run', 'frame-c')
    assert read_json(path)['pending'] == 'reserved' and not read_json(path)['claim_sent']


def test_a_claim_that_was_confirmed_is_never_taken_back(tmp_path):
    path = setup(tmp_path)
    prepare('claim', DIALOG, tmp_path, 'run', 'frame-a')
    held = read_json(path)
    held.update(confirm_sent=True, pending='confirm')
    write_json(path, held)
    with pytest.raises(ValueError):
        RewardClaimTransaction(path).reconcile_claim_refused('run', 'frame-notice', task.MODULES_SHORT)
    with pytest.raises(ValueError):
        RewardClaimTransaction(path).reconcile_claim_refused('other-run', 'frame-notice', task.MODULES_SHORT)
    assert read_json(path)['pending'] == 'confirm'


def test_a_task_that_ended_on_the_notice_is_reconciled_from_its_own_input_report(tmp_path):
    path = setup(tmp_path)
    prepare('claim', DIALOG, tmp_path, 'run', 'frame-a')
    report = tmp_path / 'reward-claim-input.json'
    held = read_json(path)
    held['task_input_reports'] = dict(claim=str(report))
    write_json(path, held)
    # The page after the press was something else: nothing is taken back.
    write_json(report, dict(steps=[dict(label='paid_reward_claim', settled=DIALOG)]))
    assert task.reconcile_refused_claim(tmp_path, 'run') is False and read_json(path)['pending'] == 'claim'
    write_json(report, dict(steps=[dict(label='paid_reward_claim', settled=NOTICE)]))
    assert task.reconcile_refused_claim(tmp_path, 'other-run') is False
    assert task.reconcile_refused_claim(tmp_path, 'run') is True
    held = read_json(path)
    assert held['pending'] == 'reserved' and held['claim_refusals'][0]['proof'] == str(report)
    assert task.reconcile_refused_claim(tmp_path, 'run') is False


class Journal:
    def __init__(self):
        self.rows = []

    def record(self, event, **fields):
        self.rows.append((event, fields))


def play(monkeypatch, config, directory, pages):
    queue = list(pages)
    labels = []
    frame = directory / 'frame-0001.json'
    monkeypatch.setattr(task.runner, 'frame_file', lambda folder: frame)
    monkeypatch.setattr(task.runner, 'observe', lambda observer, deadline=None, **kw: queue[0])

    def click(device, observer, box, label=None, preflight=None, **kw):
        write_json(frame, queue[0])
        target = preflight(queue[0])
        labels.append((label, target))
        device.click(1, 1)
        if len(queue) > 1:
            queue.pop(0)
        return dict(label=label, passed=True, settled=queue[0])
    monkeypatch.setattr(task.runner, 'one_shot_click', click)
    from types import SimpleNamespace
    journal = Journal()
    result = task.execute(config, directory, None, SimpleNamespace(click=lambda *point: None), journal)
    return result, labels, journal


def test_the_task_cancels_the_notice_says_why_and_can_claim_on_a_later_start(tmp_path, monkeypatch):
    config, directory = tmp_path / 'config', tmp_path / 'frames'
    config.mkdir()
    directory.mkdir()
    path = setup(config)
    result, labels, journal = play(monkeypatch, config, directory, [DIALOG, NOTICE, DIALOG])
    assert labels == [('paid_reward_claim', [1242, 798, 94, 35]), ('paid_reward_short_cancel', [710, 720, 142, 36])]
    assert not result['passed'] and result['reason'] == task.MODULES_SHORT and not result['reward_received']
    held = read_json(path)
    assert held['pending'] == 'reserved' and not held['claim_sent'] and not held['confirm_sent']
    assert 'reward_claim_refused_by_the_game' in [event for event, _ in journal.rows]
    assert read_json(config / 'user-run-ledger.json')['active']['reward'] is False
    # Later, with the modules there: Claim is pressed again for the same reservation.
    confirm = dict(scene='RUN_REWARD_CONFIRM', size=[1920, 1080], ocr=[
        dict(text='Claim the rewards?', box=[800, 486, 320, 40], score=1),
        dict(text='Cancel', box=[704, 720, 140, 40], score=1),
        dict(text='Confirm', box=[1116, 720, 112, 40], score=1)])
    result, labels, _ = play(monkeypatch, config, directory, [DIALOG, confirm, dict(scene='UNKNOWN', size=[1920, 1080], ocr=[])])
    assert [label for label, _ in labels] == ['paid_reward_claim', 'paid_reward_confirm']
    assert read_json(path)['confirm_sent'] is True
