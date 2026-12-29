"""A misread notice is booked to the pick it misreads, not to the first pick (2026-12-10).

Live pi-20261210-082542: two floor gifts were picked, 'Contaminated Needle & Thread' and
'Nightvision Goggles'. The game showed Nightvision first and OCR printed it as
'lightvision Coggles'; the receipt went to the Needle by selection order, and the run
stopped when the next notice named the Needle.
"""
from maalimbus.gifts.floor_gift_transaction import FloorGiftTransaction, closest_pick
from maalimbus.common.storage import write_json

PICKS = ['Contaminated Needle & Thread', 'Nightvision Goggles']


def test_the_closest_spelling_wins_and_an_unrelated_name_matches_nothing():
    assert closest_pick('lightvision Coggles', PICKS) == 'Nightvision Goggles'
    assert closest_pick('Faint Vestige', PICKS) is None
    assert closest_pick('Nightvision Go', PICKS) is None or closest_pick('Nightvision Go', PICKS) == PICKS[1]
    assert closest_pick('', PICKS) is None


def test_a_misread_notice_is_expected_from_the_pick_it_names(tmp_path):
    path = tmp_path / 'tx.json'
    write_json(path, dict(schema=2, scope='run', commit_sent=True, selected=PICKS,
                          picked_owned={n: False for n in PICKS}, completed=False, receipts=[],
                          pending=dict(kind='commit', proof='frame-0404.json')))
    tx = FloorGiftTransaction(path)
    tx.receipt_intent('lightvision Coggles', 'frame-0405.json', on_notice_page=True)
    assert tx.data['pending']['title'] == 'Nightvision Goggles'
    assert tx.data['pending']['printed'] == 'lightvision Coggles'
