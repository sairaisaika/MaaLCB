"""A mismatch is re-read twice, the majority reading is tried, and the run goes on (player, 2026-12-10)."""
from pathlib import Path

from maalimbus.gifts.floor_gift_transaction import FloorGiftTransaction, majority_title
from maalimbus.common.storage import write_json

ROOT = Path(__file__).resolve().parents[1]
PICKS = ['Contaminated Needle & Thread', 'Nightvision Goggles']


def test_the_reading_seen_most_often_wins_and_the_latest_breaks_a_tie():
    assert majority_title(['lightvision Coggles', 'Nightvision Goggles', 'Nightvision  Goggles']) == 'Nightvision  Goggles'
    assert majority_title(['A', 'B', None]) == 'B'
    assert majority_title([None, None]) is None


def ledger(tmp_path, **pending):
    path = tmp_path / 'tx.json'
    write_json(path, dict(schema=2, scope='run', commit_sent=True, selected=PICKS,
                          picked_owned={n: False for n in PICKS}, completed=False, receipts=[],
                          pending=dict(kind='receipt', proof='frame-1.json', **pending)))
    return FloorGiftTransaction(path)


def test_an_unproven_receipt_is_booked_with_a_label_and_the_floor_goes_on(tmp_path):
    tx = ledger(tmp_path, title=PICKS[0])
    booked = tx.accept_unproven_receipt('GIFT_GET', 'Something Else', 'frame-2.json', 'floor_gift_receipt_successor_not_proven')
    assert booked['accepted_unproven']['printed'] == 'Something Else'
    assert tx.data['pending'] == dict(kind='commit', proof='frame-2.json') and not tx.data['completed']
    tx = ledger(tmp_path, title=PICKS[0])
    tx.accept_unproven_receipt('THEME_PACKS', None, 'frame-2.json', 'floor_gift_receipt_successor_not_proven')
    assert tx.data['completed'] and tx.data['pending'] is None


def test_a_pick_whose_notice_never_came_is_closed_off_the_notice_page(tmp_path):
    """Live 2026-12-11: a lost second notice cost two re-reads on every later step."""
    path = tmp_path / 'tx.json'
    write_json(path, dict(schema=2, scope='run', commit_sent=True, selected=PICKS,
                          picked_owned={n: False for n in PICKS}, completed=False,
                          receipts=[dict(title=PICKS[0], receipt='frame-1.json', successor='frame-2.json')],
                          pending=dict(kind='commit', proof='frame-2.json')))
    tx = FloorGiftTransaction(path)
    booked = tx.accept_unproven_receipt('PRE_BATTLE_TEAM', 'Lv.65 Jeong', 'frame-9.json',
                                        'floor_gift_receipt_intent_missing')
    assert booked['title'] == PICKS[1] and booked['accepted_unproven']['page'] == 'PRE_BATTLE_TEAM'
    assert tx.data['completed'] and tx.data['pending'] is None
    # On a notice page the same pending commit still waits for its notice.
    write_json(path, dict(schema=2, scope='run', commit_sent=True, selected=PICKS,
                          picked_owned={n: False for n in PICKS}, completed=False, receipts=[],
                          pending=dict(kind='commit', proof='frame-2.json')))
    tx = FloorGiftTransaction(path)
    assert tx.accept_unproven_receipt('GIFT_GET', None, 'frame-9.json', 'x') is None
    assert not tx.data['completed']


def test_a_new_shelf_closes_this_runs_own_unpaid_commit(tmp_path):
    """Live 2026-12-11 00:53: the floor-1 debt refused the floor-3 shelf."""
    source = (ROOT / 'src/maalimbus/mirror/runner.py').read_text(encoding='utf-8')
    assert "'a_new_floor_gift_shelf_replaced_it'" in source
    path = tmp_path / 'tx.json'
    write_json(path, dict(schema=2, scope='run', commit_sent=True, selected=PICKS, offer='floor-1',
                          picked_owned={n: False for n in PICKS}, completed=False,
                          receipts=[dict(title=PICKS[0], receipt='frame-1.json', successor='frame-2.json')],
                          pending=dict(kind='commit', proof='frame-2.json')))
    tx = FloorGiftTransaction(path)
    tx.accept_unproven_receipt('GIFT_PICK', None, 'frame-9.json', 'a_new_floor_gift_shelf_replaced_it')
    # What prepare() refuses a new shelf on: a pending input or an open record.
    assert not tx.data['pending'] and tx.data['completed']


def test_the_runner_rereads_then_continues_at_every_receipt_check():
    source = (ROOT / 'src/maalimbus/mirror/runner.py').read_text(encoding='utf-8')
    assert 'MISMATCH_REREADS = 2' in source
    assert source.count("self.note('mismatch_accepted_and_continued'") >= 2
    assert source.count('return self._accept_shop_mismatch(') == 7
    for reason in ('shop_receipt_successor_not_proven', 'shop_skill_receipt_successor_not_proven'):
        assert "stopped=self._record(page,record,frame,candidates,None,'%s')" % reason not in source
    assert "stopped='unverified_floor_gift_receipt'" not in source
    assert "stopped='unverified_initial_receipt')" not in source


def test_a_shop_action_whose_successor_never_matched_is_closed_unproven(tmp_path):
    from maalimbus.shop.shop_transaction import ShopTransaction
    path = tmp_path / 'shop.json'
    write_json(path, dict(version=1, scope='run', current_visit='v1', bought=[],
                          visits={'v1': dict(entry='f0', refreshes=0, closed=False)},
                          pending=None))
    tx = ShopTransaction(path)
    tx.data['pending'] = dict(kind='purchase', name='Gift', price=150, stage='confirm_intent')
    record = tx.accept_unproven('run', 'v1', 'frame-9.json', 'shop_receipt_successor_not_proven')
    assert tx.data['pending'] is None and tx.data['bought'] == []
    assert tx.data['visits']['v1']['accepted_unproven'][0]['pending']['name'] == 'Gift'
    assert record['reason'] == 'shop_receipt_successor_not_proven'


def test_a_purchase_whose_coins_do_not_add_up_is_reread_then_closed_unproven():
    # Live pi-20261210-112638 (12:03) stopped on "Exact shop purchase currency delta not
    # proven"; the purchase, refresh and unreadable-balance paths now go on.
    source = (ROOT / 'src/maalimbus/mirror/runner.py').read_text(encoding='utf-8')
    for reason in ('shop_purchase_delta_unproven', 'shop_refresh_delta_unproven',
                   'shop_purchase_balance_unreadable'):
        assert "'%s'" % reason in source
    assert "raise ValueError('Shop purchase balance remained unreadable; preserve pending')" not in source


def test_closing_unproven_forgets_the_balance_so_it_is_read_again(tmp_path):
    from maalimbus.shop.shop_transaction import ShopTransaction
    path = tmp_path / 'shop.json'
    write_json(path, dict(version=1, scope='run', current_visit='v1', bought=[],
                          visits={'v1': dict(entry='f0', refreshes=0, closed=False)},
                          pending=None))
    tx = ShopTransaction(path)
    tx.data['pending'] = dict(kind='purchase', name='Gift', price=150, stage='confirm_intent', coins=900)
    tx.data['coins_proven'] = 900
    tx.accept_unproven('run', 'v1', 'frame-9.json', 'shop_purchase_delta_unproven')
    assert 'coins_proven' not in tx.data and tx.held_coins() == ()


def test_a_purchase_closed_unproven_is_not_asked_for_again_this_visit(tmp_path):
    # Live pi-20261210-122117: the card was already bought, the shelf kept offering it,
    # and closing each attempt as unproven only reopened its info panel.
    from maalimbus.shop.shop_transaction import ShopTransaction
    path = tmp_path / 'shop.json'
    write_json(path, dict(version=1, scope='run', current_visit='3', bought=[],
                          visits={'3': dict(entry='f0', refreshes=0, closed=False)},
                          pending=None))
    tx = ShopTransaction(path)
    tx.data['pending'] = dict(kind='purchase', name='Ornamental Horseshoe', price=154,
                              stage='card_intent', coins=1727)
    tx.accept_unproven('run', '3', 'frame-4.json', 'shop_purchase_delta_unproven')
    assert tx.held_back('3') == ['Ornamental Horseshoe']


def test_the_same_action_closed_again_is_counted_not_appended(tmp_path):
    from maalimbus.shop.shop_transaction import ShopTransaction
    path = tmp_path / 'shop.json'
    write_json(path, dict(version=1, scope='run', current_visit='3', bought=[],
                          visits={'3': dict(entry='f0', refreshes=0, closed=False)},
                          pending=None))
    tx = ShopTransaction(path)
    for frame in range(3):
        tx.data['pending'] = dict(kind='purchase', name='Ornamental Horseshoe', price=154,
                                  stage='card_intent', coins=1727)
        tx.accept_unproven('run', '3', f'frame-{frame}.json', 'shop_purchase_delta_unproven')
    rows = tx.data['visits']['3']['accepted_unproven']
    assert len(rows) == 1 and rows[0]['repeats'] == 3 and rows[0]['last_frame'] == 'frame-2.json'
