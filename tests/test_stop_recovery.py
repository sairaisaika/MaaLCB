"""Which Mirror stops the task gets out of by itself (stop_recovery)."""
import json
from types import SimpleNamespace

import pytest

from maalimbus.mirror import stop_recovery as rescue

OPEN = dict(tries=0, seconds_left=5000, stop_pressed=False, observe_only=False, battle_scope=False,
            android=True, ledger=True)


def test_an_unlisted_reason_is_final():
    for reason in (None, '', 'mirror_runs_completed', 'reward_claim_over_budget', 'new_reason_nobody_reviewed',
                   'the_page_read_did_not_come_back_inside_its_window', 'single_free_gift_trial_or_cost_present',
                   'shop_purchase_pending', 'game_update_required'):
        assert rescue.decide(reason, **OPEN) == (rescue.FINAL, None)


def test_a_reason_may_carry_numbers():
    assert rescue.decide('the_same_plan_repeated:12', **OPEN)[0] == rescue.RESTART


@pytest.mark.parametrize('held, rule', [
    (dict(stop_pressed=True), 'stop_pressed'), (dict(observe_only=True), 'observe_only'),
    (dict(battle_scope=True), 'battle_scope'), (dict(android=False), 'not_the_android_controller'),
    (dict(ledger=False), 'no_run_ledger'), (dict(payment='shop'), 'unanswered_payment'),
    (dict(notice='maintenance'), 'service_notice'), (dict(seconds_left=60), 'too_little_time'),
    (dict(tries=rescue.LIMIT), 'no_progress')])
def test_each_rule_keeps_a_listed_stop_final(held, rule):
    for reason in rescue.TABLE:
        assert rescue.decide(reason, **dict(OPEN, **held)) == (rescue.FINAL, rule)


def test_a_fresh_look_that_did_not_help_is_followed_by_a_restart():
    reason = 'theme_candidates_profile_or_floor_not_proven'
    assert rescue.decide(reason, **OPEN)[0] == rescue.REBUILD
    assert rescue.decide(reason, **dict(OPEN, tries=1))[0] == rescue.RESTART


def loop(folder, pending=None, claim=None):
    if claim is not None:
        (folder / 'user-reward-claim-transaction.json').write_text(json.dumps(claim), encoding='utf-8')
    return SimpleNamespace(run_id='this-run', store=SimpleNamespace(path=folder / 'ledger.json'),
                           shop_transaction=SimpleNamespace(data=dict(pending=pending)))


def test_a_press_that_may_be_paying_is_never_restarted_over(tmp_path):
    assert rescue.unanswered_payment(loop(tmp_path)) is None
    assert rescue.unanswered_payment(loop(tmp_path, dict(kind='purchase', stage='confirm_sent'))) == 'shop'
    assert rescue.unanswered_payment(loop(tmp_path, claim=dict(scope='this-run', pending='x'))) == 'reward_claim'
    assert rescue.unanswered_payment(loop(tmp_path, claim=dict(scope='another', pending='x'))) is None
    (tmp_path / 'user-reward-claim-transaction.json').write_text('{', encoding='utf-8')
    assert rescue.unanswered_payment(loop(tmp_path)) == 'reward_claim'


def test_progress_is_a_node_left_behind():
    steps = [dict(page_before=page) for page in ('MAP', 'BATTLE_HUD', 'BATTLE_RESULT', 'MAP', 'SHOP', 'MAP', 'MAP')]
    assert rescue.cleared_nodes(steps) == 2
    assert rescue.cleared_nodes([dict(page_before='BATTLE_HUD'), dict(page_before='MAP')]) == 0


def test_an_unanswered_starlight_purchase_keeps_the_stop_final(tmp_path):
    waiting = loop(tmp_path)
    waiting.grace_transaction = SimpleNamespace(data=dict(scope='this-run', pending=dict(name='x')))
    assert rescue.unanswered_payment(waiting) == 'grace'
    waiting.grace_transaction.data['scope'] = 'another'
    assert rescue.unanswered_payment(waiting) is None
