"""After the refusal's Confirm, the gift page fading out is not the refusal's successor.

Live ``pi-20261129-030319`` (2026-11-29): the run refused the owned Wrist Guards, pressed
Confirm on "Continue without choosing an E.G.O Gift?" (``frame-0712``), and one second
later read the same gift page, darkened (``frame-0713``). The settle took that read as
the successor and the run stopped with ``floor_gift_refusal_successor_not_proven``;
the next screenshot was "Select Encounter Reward Card". The settle now keeps reading a
gift page after that Confirm, within a bounded number of rounds.
"""
import inspect

import pytest

from maalimbus.gifts import floor_gift_transaction as gifts
from maalimbus.mirror import runner
from maalimbus.mirror.whole_source import whole_function


def test_only_the_refusal_confirm_waits_past_the_gift_page():
    assert gifts.refusal_page_still_fading('confirm_proven_owned_gift_refusal', 'GIFT_PICK')
    for page in ('MAP', 'REWARD_CARD', 'UNKNOWN_DIALOG', 'UNKNOWN'):
        assert not gifts.refusal_page_still_fading('confirm_proven_owned_gift_refusal', page)
    # The Refuse press itself is answered by the question, not by waiting.
    assert not gifts.refusal_page_still_fading('refuse_proven_owned_single_free_gift', 'GIFT_PICK')


def test_the_wait_is_bounded():
    assert gifts.refusal_fade_rounds('confirm_proven_owned_gift_refusal') == gifts.REFUSAL_FADE_ROUNDS
    assert 3 <= gifts.REFUSAL_FADE_ROUNDS <= 10
    assert gifts.refusal_fade_rounds('select_takes_the_picked_floor_gifts') == 0


def test_a_gift_page_that_stays_still_stops(tmp_path):
    tx = gifts.FloorGiftTransaction(tmp_path / 'gift.json')
    tx.data = dict(scope='run', pending=dict(kind='refuse_owned', title='Wrist Guards',
                                             proof='frame-0711.json', confirm_sent=True),
                   commit_sent=False, selected=[], completed=False, receipts=[])
    with pytest.raises(ValueError, match='successor_not_proven'):
        tx.observe_refusal('GIFT_PICK', 'frame-0713.json')


def test_the_settle_loop_consults_the_fade_rule():
    source = whole_function(runner.MirrorRunner)
    assert 'refusal_page_still_fading(plan.get' in source
    assert 'refusal_fade_rounds(plan.get' in source
    assert source.index('refusal_page_still_fading(plan.get') < source.index("if settled_page not in (page, 'UNKNOWN'):")
