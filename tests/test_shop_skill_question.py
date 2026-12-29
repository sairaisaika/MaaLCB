"""The skill replacement asks twice: the chooser's Confirm, then "Spend N Cost to replace this Skill?".

Live pi-20261128-192843 (the first skill replacement seen live, Gregor, 2026-11-29 02:23 UTC):
the chooser's Confirm opened a second dialog with the same title, the question, the two cards
(SKILL 2 -> SKILL 3) and the coin preview "2734 > 2659". The run knew only the chooser and the
shelf as successors and stopped with shop_skill_receipt_successor_not_proven; nothing was
spent. The rows below are that run's OCR of frame-2215 (the chooser) and frame-2217 (the question).
"""
import hashlib
from dataclasses import replace

import pytest

from maalimbus.team import pre_battle_identity
from maalimbus.shop.shop_skill_policy import propose_replacement
from maalimbus.shop.shop_skill_vision import read_replacement_modal, read_replacement_question
from maalimbus.shop.shop_transaction import ShopTransaction, _frame
from maalimbus.common.storage import write_json
from maalimbus.screen.vision import Text
from maalimbus.mirror.window import plan_step

SIZE = (1920, 1080)
CHOOSER = [["257", [110, 996, 38, 24], 0.999], ["220", [226, 998, 34, 22], 1.0], ["45", [272, 994, 30, 28], 1.0], ["Pay a moderate price.", [280, 281, 298, 34], 1.0], ["28645", [336, 994, 84, 30], 0.999], ["Replace Gregor's Skill", [364, 182, 440, 42], 0.998], ["\u00d71", [382, 446, 40, 36], 0.958], ["\u00d71", [382, 667, 40, 31], 0.973], ["Flash of Sunup", [388, 397, 200, 33], 0.995], ["Sunset Blade", [390, 617, 176, 34], 0.999], ["28245", [450, 994, 84, 30], 0.999], ["SKILL 2", [542, 577, 106, 42], 0.985], ["SKI", [556, 367, 32, 26], 0.992], ["265", [566, 994, 50, 30], 0.999], ["31645", [682, 990, 84, 36], 0.998], ["Cancel", [724, 792, 116, 41], 1.0], ["Pay a large sum.", [778, 275, 274, 46], 0.975], ["x1", [874, 452, 34, 26], 0.908], ["Sunset Blade", [880, 401, 176, 27], 1.0], ["Dawnsplitter", [880, 611, 176, 38], 0.971], ["Skills Owned", [912, 158, 122, 32], 0.956], ["SKILL1x3 SKILL2x2 SKILL3X1", [914, 188, 342, 44], 0.964], ["269", [1028, 994, 48, 30], 1.0], ["SKILL 2", [1032, 357, 104, 44], 0.999], ["SKILL 3", [1032, 577, 106, 42], 0.987], ["45", [1078, 996, 30, 26], 1.0], ["\u7c73", [1096, 305, 34, 36], 0.241], ["75", [1144, 303, 38, 38], 1.0], ["Confirm", [1158, 796, 124, 33], 1.0], ["Pay a tremendous price.", [1256, 279, 298, 38], 0.982], ["258", [1262, 996, 38, 24], 0.998], ["\u00d71", [1360, 448, 40, 32], 0.789], ["\u00d71", [1362, 669, 34, 25], 0.852], ["Flash of Sunup", [1368, 397, 198, 33], 0.998], ["Dawnsplitter", [1368, 617, 172, 28], 1.0], ["45", [1426, 994, 28, 28], 1.0], ["2734", [1504, 174, 108, 66], 1.0], ["SKILL 3", [1520, 577, 106, 42], 0.988], ["SKILL 1", [1524, 361, 96, 38], 0.955], ["120", [1582, 303, 90, 38], 0.998], ["Leave", [1622, 943, 150, 55], 1.0], ["leyword", [1700, 164, 78, 20], 0.955], ["45", [642, 302, 50, 44], 1.0], ["SKILL 1", [542, 358, 108, 40], 0.96]]
QUESTION = [["257", [110, 996, 40, 24], 0.999], ["220", [224, 996, 36, 24], 1.0], ["45", [268, 990, 36, 36], 0.999], ["- This Skill gains an extra Coin 3 as an", [310, 494, 410, 36], 0.997], ["Unbreakable Coin", [310, 528, 228, 39], 0.998], ["Burst; then, reduce target's #Tremor Count by 1", [314, 603, 524, 34], 0.982], ["- On Hit using the extra Coin, trigger Tremor", [316, 567, 496, 34], 0.979], ["28645", [336, 994, 84, 30], 0.999], ["Replace Gregor's Skill", [364, 182, 440, 42], 0.99], ["28245", [448, 990, 88, 36], 0.997], ["BAtk Welght", [466, 412, 204, 48], 0.857], ["Sunset Blade x1", [472, 367, 236, 38], 0.971], ["\u5b55\u6bcd\u7532", [474, 333, 92, 38], 0.432], ["265", [566, 994, 48, 30], 1.0], ["31645", [682, 990, 84, 36], 0.998], ["X", [684, 794, 42, 35], 0.896], ["Cancel", [724, 792, 116, 41], 1.0], ["Spend 75 Cost to replace this Skill?", [726, 732, 458, 34], 0.993], ["SKILL 2", [778, 315, 96, 44], 0.993], ["Skills Owned", [912, 158, 122, 32], 0.954], ["SKILL1x3 SKILL2x2 SKILL3X1", [918, 194, 336, 34], 0.964], ["269", [1026, 994, 48, 30], 1.0], ["[On Use] At 20+ / Light of Daybreak, activate", [1064, 500, 498, 28], 0.97], ["the following effects:", [1064, 536, 232, 25], 0.993], ["- Final Power +1", [1066, 569, 176, 28], 0.993], ["- Convert all Coins in this Skill into", [1068, 603, 356, 26], 0.973], ["45", [1082, 996, 26, 26], 1.0], ["Confirm", [1158, 794, 124, 35], 1.0], ["9", [1222, 412, 90, 46], 0.545], ["\u2463\u6735\u6bcd\u2463", [1224, 333, 122, 36], 0.306], ["Dawnsplitter", [1230, 371, 176, 28], 1.0], ["258", [1260, 996, 40, 24], 0.997], ["Atk Welght", [1306, 418, 108, 36], 0.997], ["x1", [1414, 373, 38, 26], 0.571], ["45", [1426, 990, 30, 30], 0.985], ["2734-2659", [1454, 182, 212, 50], 0.988], ["SKILL 3", [1530, 317, 94, 38], 0.939], ["Leave", [1620, 943, 152, 55], 1.0], ["Heyword", [1694, 162, 86, 22], 0.96]]


def texts(rows):
    return [Text(text, tuple(box), score) for text, box, score in rows]


def test_the_question_is_read_and_the_chooser_is_not_taken_for_it():
    asked = read_replacement_question(texts(QUESTION), SIZE)
    assert (asked.sinner, asked.price, asked.balance_before, asked.balance_after) == ('Gregor', 75, 2734, 2659)
    assert (asked.from_tier, asked.to_tier) == (2, 3)
    assert asked.confirm_box == (1158, 794, 124, 35) and asked.cancel_box == (724, 792, 116, 41)
    assert read_replacement_modal(texts(QUESTION), SIZE) is None
    assert read_replacement_question(texts(CHOOSER), SIZE) is None
    chooser = read_replacement_modal(texts(CHOOSER), SIZE)
    assert chooser.sinner == 'Gregor' and chooser.balance == 2734 and chooser.counts == (3, 2, 1)
    # The arrow of the preview read as an arrow, or dropped, is the same preview.
    for arrow in (' > ', ' \u25b8 ', '->'):
        rows = [[text.replace('2734-2659', '2734' + arrow + '2659'), box, score] for text, box, score in QUESTION]
        assert read_replacement_question(texts(rows), SIZE).balance_after == 2659


@pytest.fixture
def confirmed(tmp_path, monkeypatch):
    """Gregor's chooser was opened, a card selected and the chooser's Confirm reserved."""
    def capture(index, rows, scene='UNKNOWN_DIALOG'):
        path = tmp_path / ('frame-%04d.json' % index)
        image = bytes([index])
        path.with_suffix('.png').write_bytes(image)
        write_json(path, dict(scene=scene, size=list(SIZE), utc='2026-11-29T02:23:%02d+00:00' % index,
                              ocr=[dict(text=t, box=list(b), score=s) for t, b, s in rows],
                              image_sha256=hashlib.sha256(image).hexdigest()))
        return path

    deployment = dict(submitted=True)
    monkeypatch.setattr(pre_battle_identity, 'submitted_identity', lambda value, scope, sinner:
                        dict(role='frontline', identity_id=11216) if value == deployment and sinner == 'Gregor' else None)
    shelf = _frame(capture(1, [['2734', [850, 180, 80, 35], .99]], 'SHOP'))[3]
    path = tmp_path / 'shop.json'
    write_json(path, dict(version=1, scope='scope', current_visit='1', bought=[],
                          visits={'1': dict(entry=shelf, refreshes=0, closed=False)},
                          pending=dict(kind='skill_service', stage='skill_open_intent', scope='scope', visit='1',
                                       coins=2734, before=shelf, shelf=[], click=[910, 371, 50, 38],
                                       skill=dict(sinner='Gregor', mode='front_keep_s1s2', reserve_coins=0))))
    tx = ShopTransaction(path)
    reading = read_replacement_modal(texts(CHOOSER), SIZE)
    choice = propose_replacement(reading, 'front_keep_s1s2', 0)
    tx.reserve_skill_selection('scope', '1', capture(2, CHOOSER), 'front_keep_s1s2', 0, deployment,
                               list(choice.quote.select_box))
    chooser = capture(3, CHOOSER)
    assert tx.reconcile_skill_service('scope', '1', chooser) == 'chooser'
    tx.reserve_skill_confirm('scope', '1', chooser, 'front_keep_s1s2', 0, deployment, list(reading.confirm_box))
    return tx, capture


def test_the_question_is_answered_once_with_its_confirm_and_the_purchase_is_then_booked(confirmed):
    tx, capture = confirmed
    question = capture(4, QUESTION)
    seen = tx.reconcile_skill_replacement('scope', '1', question)
    assert seen == dict(question=True, confirm_box=[1158, 794, 124, 35])
    assert tx.data['pending']['stage'] == 'skill_confirm_intent'          # nothing settled, nothing spent
    plan = plan_step('UNKNOWN_DIALOG', controls={'shop.skill_question_confirm': seen['confirm_box'],
                                                 'unknown_dialog.close': [724, 792, 116, 41]})
    assert plan['control_id'] == 'shop.skill_question_confirm' and plan['target'] == [1158, 794, 124, 35]
    with pytest.raises(ValueError, match='not proven'):
        tx.reserve_skill_question_confirm('scope', '1', question, [724, 792, 116, 41])
    assert tx.reserve_skill_question_confirm('scope', '1', question, seen['confirm_box']) == seen['confirm_box']
    assert ShopTransaction(tx.path).data['pending']['stage'] == 'skill_question_intent'
    with pytest.raises(ValueError, match='only once'):
        tx.reserve_skill_question_confirm('scope', '1', question, seen['confirm_box'])
    # The question still on screen after its Confirm keeps the purchase pending.
    with pytest.raises(ValueError, match='preserve pending'):
        tx.reconcile_skill_replacement('scope', '1', capture(5, QUESTION))
    # The shelf with exactly the price taken books it.
    receipt = tx.reconcile_skill_replacement('scope', '1', capture(6, [['2659', [850, 180, 80, 35], .99]], 'SHOP'))
    assert receipt['settled_on'] == 'shelf' and receipt['coins_after'] == 2659 and receipt['price'] == 75
    assert tx.data['pending'] is None


def test_a_question_for_another_price_or_preview_is_not_this_purchase(confirmed):
    tx, capture = confirmed
    other = [[text.replace('Spend 75', 'Spend 120'), box, score] for text, box, score in QUESTION]
    with pytest.raises(ValueError):
        tx.reconcile_skill_replacement('scope', '1', capture(4, other))
    wrong = [[text.replace('2734-2659', '2734-2600'), box, score] for text, box, score in QUESTION]
    with pytest.raises(ValueError):
        tx.reserve_skill_question_confirm('scope', '1', capture(5, wrong), [1158, 794, 124, 35])


def test_a_chooser_confirm_whose_question_was_never_answered_is_retired_away_from_the_shop(confirmed):
    # Live pi-20261128-230555: the game was closed on the question; the next session
    # logged in on HOME and the pending action stopped the run.
    tx, capture = confirmed
    with pytest.raises(ValueError, match='away from the shop'):
        tx.retire_unanswered_skill('scope', '1', capture(4, [['Loading', [900, 500, 120, 30], .99]], 'LOADING'))
    retired = tx.retire_unanswered_skill('scope', '1', capture(5, [['Drive', [1438, 968, 68, 28], .99]], 'HOME'))
    assert retired == dict(unspent=True, settled_on='HOME') and tx.data['pending'] is None
    row = tx.data['visits']['1']['unspent_skill_services'][-1]
    assert row['stage'] == 'skill_confirm_intent' and row['retired_on'] == 'HOME'


def test_a_pressed_question_confirm_is_never_retired(confirmed):
    tx, capture = confirmed
    question = capture(4, QUESTION)
    tx.reserve_skill_question_confirm('scope', '1', question, [1158, 794, 124, 35])
    with pytest.raises(ValueError, match='cannot have spent'):
        tx.retire_unanswered_skill('scope', '1', capture(5, [['Drive', [1438, 968, 68, 28], .99]], 'HOME'))
    assert tx.data['pending']['stage'] == 'skill_question_intent'


def test_the_runner_asks_the_transaction_and_a_shop_page_is_left_alone(confirmed):
    tx, capture = confirmed
    assert tx.retire_unanswered_skill_away('scope', '1', capture(4, QUESTION)) is None
    assert tx.data['pending']['stage'] == 'skill_confirm_intent'
    assert tx.retire_unanswered_skill_away('scope', '1', capture(5, [['Exploring Floor 4', [56, 127, 346, 53], .99]], 'MAP'))
    assert tx.data['pending'] is None
