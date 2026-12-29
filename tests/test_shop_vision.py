"""Tests for reading a mirror shop page off its own frame.

Every number here comes from a live shop frame: ``frame-0173`` of
``evidence/runtime/window-20261012-024300`` is the page the run met at 02:58, and
its six offers, their prices and the shelf's own currency are what the reader has
to return.  The purchase dialog itself has not been met live yet, so its Confirm
is only ever claimed when a frame prints one Confirm beside one Cancel over the
shop's own offers.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from maalimbus.shop.shop_vision import (Offer, click_box, currency, offers,  # noqa: E402
                                   matching_purchase_question, native_purchase_dialog,
                                   price_value, purchase_balances,
                                   purchase_confirm_target, purchase_dialog_answer,
                                   refreshes, shelf_tokens, wanted_offers)
from maalimbus.screen.vision import Text  # noqa: E402


# The 2026-10-15 redesign: the purchase question is titled ``Purchase E.G.O Gifts``
# with a ``Purchase`` button, and the currency transition ``1102 > 895`` is read as
# one glued token.  The 17:31 GUI run stopped on exactly this dialog because the
# badge reader could not price it (``the_shop_asked_about_a_purchase_and_its_confirm
# _was_not_read``), so this frame is the reader's live evidence.
REDESIGN_DIALOG = ROOT / 'dist/MaaLimbus/evidence/runtime/pi-20261015-173132/frame-0251.json'


def redesigned_dialog():
    """The redesigned purchase dialog as the reader sees it, or skip."""
    if not REDESIGN_DIALOG.exists():
        pytest.skip('the retained redesigned purchase dialog is not present')
    record = json.loads(REDESIGN_DIALOG.read_text(encoding='utf-8'))
    records = [Text(token['text'], tuple(token['box']), token['score'])
               for token in record['ocr']]
    return records, tuple(record.get('size') or (1920, 1080))


def test_the_redesigned_dialog_reads_its_glued_price_badge():
    records, size = redesigned_dialog()
    assert native_purchase_dialog(records, size) is not None
    assert purchase_balances(records, size) == (1102, 895)
    # The button may only be handed over with the reserved gift, its price and the
    # currency the intent was written against: a different price is not that buy.
    assert matching_purchase_question(records, 'Awe', 207, size, coins=1102) == \
        [1092, 706, 128, 34]
    assert matching_purchase_question(records, 'Awe', 208, size, coins=1102) is None


def test_the_dialogs_own_cancel_answers_a_question_it_cannot_authorize():
    records, size = redesigned_dialog()
    # The reserved gift at the reserved price on the currency the intent was written
    # against: the dialog's own Purchase is the answer.
    assert purchase_dialog_answer(records, 'Awe', 207, size, coins=1102) == \
        ('purchase', [1092, 706, 128, 34])
    # Anything else the modal may be asking is answered with its own Cancel, which is
    # the safe way out: the shelf is re-read next frame instead of the run ending over
    # one reading it could not authorize.
    dialog = native_purchase_dialog(records, size)
    for name, price in (('Awe', 208), ('Clear Mirror, Calm Water', 207)):
        verdict, box = purchase_dialog_answer(records, name, price, size, coins=1102)
        assert verdict == 'cancel'
        assert box == list(dialog['cancel'].box)


def test_the_purchase_pages_own_button_is_never_an_authorization():
    # The modal prints 'Purchase', and on the purchase page that button still
    # authorizes nothing: only the runner's SHOP_PURCHASE branch may hand a confirm
    # over, and only from the account it can prove.  Without this the 21:24:38 run
    # planned the button straight off the scene read and died in the transaction layer
    # with 'Full matching purchase title/price/question not proven'.
    from maalimbus.mirror.runner import shop_state
    if not REDESIGN_DIALOG.exists():
        pytest.skip('the retained redesigned purchase dialog is not present')
    record = json.loads(REDESIGN_DIALOG.read_text(encoding='utf-8'))
    record['scene'] = 'SHOP_PURCHASE'
    assert shop_state(record)['confirm'] is None
    # The shelf's own page keeps it: a plain shop bears no purchase question at all,
    # and the reader is what answers there.
    record['scene'] = 'SHOP'
    assert shop_state(record)['confirm'] == [1092, 706, 128, 34]


def test_a_drifted_coin_counter_is_the_reader_not_another_purchase():
    records, size = redesigned_dialog()
    # The dialog's badge and the shelf's own currency are read off different frames:
    # two tokens of drift is the client font, and the reserved buy is still that buy.
    assert purchase_dialog_answer(records, 'Awe', 207, size, coins=1104)[0] == 'purchase'
    assert purchase_dialog_answer(records, 'Awe', 207, size, coins=1100)[0] == 'purchase'
    assert purchase_dialog_answer(records, 'Awe', 207, size, coins=1200)[0] == 'cancel'


def test_a_wrapped_gift_name_is_read_in_whatever_order_its_lines_came():
    # The modal wraps a long name over stacked lines and the recogniser orders the
    # boxes by where they land: the live pi-20261015-213416/frame-0001.json read
    # 'Clear Mirror, Calm Water' as 'Mirror, Calm', 'Clear', 'Water'.  The printed
    # words are the proof, so the order the lines arrived in is not.
    frame = ROOT / 'dist/MaaLimbus/evidence/runtime/pi-20261015-213416/frame-0001.json'
    if not frame.exists():
        pytest.skip('the retained live frame is not part of this checkout')
    record = json.loads(frame.read_text(encoding='utf-8'))
    size = record.get('size') or (1920, 1080)
    records = [Text(row['text'], tuple(row['box']), row['score'])
               for row in record['ocr'] if row['score'] >= .9]
    assert purchase_dialog_answer(records, 'Clear Mirror, Calm Water', 390, size,
                                  coins=1809)[0] == 'purchase'
    # A different gift at the same price is still not the reserved one.
    assert purchase_dialog_answer(records, 'Tangled Bundle', 390, size,
                                  coins=1809)[0] == 'cancel'


def test_a_glued_badge_is_only_split_against_the_token_beside_it():
    # The split has to be confirmed by the after-token that sits next to it; a
    # badge whose tail does not match is left unread rather than guessed at.
    records = [Text('1102895', (1234, 232, 126, 36), .99),
               Text('896', (1305, 235, 57, 35), .99)]
    assert purchase_balances(records, (1920, 1080)) is None


@pytest.mark.parametrize('text,value', [
    (' 77', 77), ('①211', 211), ('158', 158), ('45', 45), ('1200', 1200),
    ('①②211', 211), ('Oracle', None), ('Lv. 60', None), ('3%', None), ('12345', None)])
def test_the_pages_own_coin_mark_is_not_part_of_a_price(text, value):
    assert price_value(text) == value


def test_an_unreadable_balance_is_not_a_refusal():
    """A dialog that prints no balances cannot say the price was wrong (D420)."""
    from maalimbus.shop import shop_vision
    from maalimbus.screen.vision import Text
    rows = [
        Text('Purchase E.G.O Gifts', (674, 236, 292, 34), 0.999),
        Text('Nixie Divergence', (560, 560, 200, 30), 0.95),
        Text('X Cancel', (710, 702, 156, 42), 0.912),
        Text('Purchase', (1094, 706, 126, 34), 0.999),
    ]
    answer = shop_vision.purchase_dialog_answer(rows, 'Nixie Divergence', 145, (1920, 1080))
    assert answer is not None and answer[0] == 'purchase'
