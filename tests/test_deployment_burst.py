"""The rest of a saved deployment order is pressed in one step and read once.

The player, 2026-12-11: twelve picks at one screen read each took about two minutes,
though every card sits at a fixed place. The burst is booked by the participant count,
and when fewer cards landed, by the board's own card states.
"""
import pytest

from maalimbus.team.deployment_transaction import DeploymentTransaction
from maalimbus.common.storage import write_json

ORDER = [3, 4, 6, 1, 9, 12, 2, 10, 11, 5, 7, 8]


def ledger(tmp_path, sequence=()):
    path = tmp_path / 'deployment.json'
    write_json(path, dict(scope='run', order=ORDER, saved_order=ORDER, unavailable=[],
                          sequence=list(sequence), pending=None, submitted=False))
    return DeploymentTransaction(path)


def states_for(cards):
    return ['selected' if index in cards else None for index in range(1, 13)]


def test_a_full_burst_is_booked_by_the_count(tmp_path):
    tx = ledger(tmp_path)
    tx.intent('card', (0, 12), 3, then=ORDER[1:])
    tx.observe((12, 12))
    assert tx.data['sequence'] == ORDER and tx.data['pending'] is None


def test_a_burst_must_follow_the_saved_order(tmp_path):
    tx = ledger(tmp_path)
    with pytest.raises(ValueError):
        tx.intent('card', (0, 12), 3, then=[6, 4])


def test_a_short_burst_books_the_leading_cards_the_board_shows(tmp_path):
    tx = ledger(tmp_path)
    tx.intent('card', (0, 12), 3, then=ORDER[1:])
    with pytest.raises(ValueError):
        tx.observe((5, 12))
    landed = tx.observe_burst((5, 12), states_for(ORDER[:5]))
    assert landed == ORDER[:5] and tx.data['sequence'] == ORDER[:5] and tx.data['pending'] is None


def test_a_gap_in_the_burst_clears_the_page_and_picks_again(tmp_path):
    tx = ledger(tmp_path)
    tx.intent('card', (0, 12), 3, then=ORDER[1:])
    picked = ORDER[:2] + ORDER[3:5]
    assert tx.observe_burst((4, 12), states_for(picked)) is None
    assert tx.data['pending'] is None and tx.data['sequence'] == []
    plan = tx.prepare('run', ORDER, (4, 12))
    assert plan['reset_required'] and not plan['order_uncertain']
    tx.intent('clear', (4, 12))
    tx.observe((0, 12))
    assert not tx.prepare('run', ORDER, (0, 12))['reset_required']
