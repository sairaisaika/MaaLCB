"""A reserved pick still matches after the record is read back, and after a newer reader.

Live pi-20261129-224127 (2026-11-29) resumed on the floor 4 boss gift page with one
pick reserved ("T-1B Octagonal Bolt") and stopped at its first step with
floor_gift_original_pick_offer_not_proven. Two causes:

* the record is read back from JSON, so a compound trial's components are lists,
  while a fresh reading holds tuples: the picked card never equalled itself;
* the newer reader priced "Carpenter's Nail" (coin power), which the reader that
  reserved the pick had left unpriced, and recovery compared the whole shelf's
  signature instead of the picked card.
"""
import json

from maalimbus.gifts.floor_gift_transaction import FloorGiftTransaction
from maalimbus.gifts.floor_gifts import Offer, Trial

BOX = (0, 0, 10, 10)


def shelf(nail_priced):
    nail = (Trial(1, 'compound', 0, (('plus_coin_power', 1.0), ('minus_coin_power', 1.0))) if nail_priced
            else Trial(1, 'unpriced', 0))
    return [
        Offer("Carpenter's Nail", "Carpenter's Nail", frozenset(), BOX, nail, False,
              unpriced='' if nail_priced else 'Plus Coin Power +1, Minus Coin Power -1'),
        Offer('Talisman Bundle', 'Talisman Bundle', frozenset(), BOX,
              Trial(1, 'compound', 0, (('offense', 3.0), ('hp', 15.0))), True),
        Offer('T-1B Octagonal Bolt', 'T-B Octagonal Bolt', frozenset(), BOX,
              Trial(2, 'compound', 0, (('clash_power', 1.0), ('hp', 15.0))), False),
    ]


def reloaded(tmp_path):
    tx = FloorGiftTransaction(tmp_path / 'gift.json')
    tx.data = dict(offer=tx.signature(shelf(False)),
                   offer_snapshot=json.loads(json.dumps([o.identity() for o in shelf(False)])))
    return tx


def test_the_picked_card_equals_itself_after_the_record_is_read_back(tmp_path):
    tx = reloaded(tmp_path)
    assert tx._pick_offer_matches(shelf(False), {'title': 'T-1B Octagonal Bolt'})


def test_a_newly_priced_trial_on_another_card_keeps_the_pick(tmp_path):
    tx = reloaded(tmp_path)
    assert tx._pick_offer_matches(shelf(True), {'title': 'T-1B Octagonal Bolt'})


def test_the_picked_card_itself_must_still_match(tmp_path):
    tx = reloaded(tmp_path)
    assert not tx._pick_offer_matches(shelf(True), {'title': "Carpenter's Nail"})


def two_of_four(second_title, second_canonical='Kaleidoscope'):
    return [
        Offer('Oscillating Bracelet', 'Oscillating Bracelet', frozenset(), BOX,
              Trial(2, 'compound', 0, (('defense', 2.0), ('hp', 5.0))), False),
        Offer(second_title, second_canonical, frozenset(), BOX,
              Trial(1, 'compound', 0, (('damage_reduction', 7.5), ('damage_dealt', 7.5))), False),
        Offer('Ashes to Ashes', 'Ashes to Ashes', frozenset(), BOX, Trial(1, 'hp', 10.0), False),
        Offer('Gathering Skulls', 'Gathering Skulls', frozenset(), BOX, Trial(2, 'offense', 2.0), False),
    ]


def test_another_cards_title_read_differently_is_still_the_same_card(tmp_path):
    # live pi-20261201-142700: "Raleidoscope" before the pick, "Kaleidoscope" after it,
    # the catalogue's Kaleidoscope both times; the pick of "Ashes to Ashes" had landed.
    tx = FloorGiftTransaction(tmp_path / 'gift.json')
    before = two_of_four('Raleidoscope')
    tx.data = dict(offer=tx.signature(before), offer_snapshot=json.loads(json.dumps([o.identity() for o in before])))
    assert tx._pick_offer_matches(two_of_four('Kaleidoscope'), {'title': 'Ashes to Ashes'})
    # Another gift in that place, or a title the catalogue does not know that reads
    # differently, is not the same shelf.
    assert not tx._pick_offer_matches(two_of_four('Kaleidoscope', 'Phantom Pain'), {'title': 'Ashes to Ashes'})
    unknown = two_of_four('Raleidoscope', 'Raleidoscope')
    tx.data = dict(offer=tx.signature(unknown), offer_snapshot=json.loads(json.dumps([o.identity() for o in unknown])))
    assert not tx._pick_offer_matches(two_of_four('Kaleidoscope', 'Kaleidoscope'), {'title': 'Ashes to Ashes'})
    # The picked card itself (live pi-20261201-201417: the second pick was that very
    # card, taken at 2/2 and refused): its title may read differently under one
    # catalogue name, its gift and its trial may not.
    tx.data = dict(offer=tx.signature(before), offer_snapshot=json.loads(json.dumps([o.identity() for o in before])))
    assert tx._pick_offer_matches(two_of_four('Kaleidoscope'), {'title': 'Raleidoscope'})
    assert not tx._pick_offer_matches(two_of_four('Kaleidoscope', 'Phantom Pain'), {'title': 'Raleidoscope'})
    other_trial = two_of_four('Kaleidoscope')
    other_trial[1] = Offer('Kaleidoscope', 'Kaleidoscope', frozenset(), BOX, Trial(2, 'offense', 2.0), False)
    assert not tx._pick_offer_matches(other_trial, {'title': 'Raleidoscope'})
