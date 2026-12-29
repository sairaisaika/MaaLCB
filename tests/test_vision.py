import json
from pathlib import Path

import pytest

from maalimbus.screen.vision import Text, classify, close_to, find, find_read, inset_box

ROOT = Path(__file__).resolve().parent.parent


LOCALES = Path(__file__).resolve().parents[1] / 'assets/resource'


def test_battle_pause_menu_vetoes_visible_underlying_hud():
    words=json.loads((LOCALES/'en/locale.json').read_text())
    menu=[Text('Settings',(918,365,136,45),.99),
          Text('Resume',(922,456,124,34),.99),
          Text('Retry',(894,536,94,37),.99),
          Text('Stage',(986,541,90,30),.99),
          Text('Give Up',(922,621,124,36),.99)]
    hud=[Text('WAVE',(25,20,100,30),.99), Text('TURN',(160,20,100,30),.99)]
    assert classify(menu+hud,words,(1920,1080))=='UNKNOWN_DIALOG'
    assert classify(menu[:2]+hud,words,(1920,1080))=='UNKNOWN_DIALOG'
    assert classify(menu[:2]+[Text('Retry Stage',(894,536,182,37),.99)]+menu[4:]+hud,
                    words,(1920,1080))=='UNKNOWN_DIALOG'


def test_deployment_reset_question_vetoes_underlying_team():
    words=json.loads((LOCALES/'en/locale.json').read_text())
    records=[Text('Reset Deployment Order?',(772,502,374,34),.99),
             Text('X Cancel',(698,726,142,36),.99),Text('Confirm',(1122,726,110,38),.99),
             Text('Clear Selection',(1620,704,210,26),.99),Text('To Battle!',(1620,857,200,48),.99)]
    assert classify(records,words,(1920,1080))=='DEPLOYMENT_RESET'
    assert classify(records[1:],words,(1920,1080))!='DEPLOYMENT_RESET'


def test_gift_receipt_vetoes_underlying_initial_page_and_requires_confirm():
    words=json.loads((LOCALES/'en/locale.json').read_text())
    records=[Text('E.G.O Gift GET!',(430,240,150,30),.99),
             Text('Confirm',(465,730,80,25),.99),
             Text('Selected E.G.O Gift',(620,210,150,25),.99),
             Text('Refuse Gift',(640,805,90,30),.99),Text('2/2',(878,805,35,30),.99)]
    assert classify(records,words,(1000,1000))=='GIFT_GET'
    assert classify([r for r in records if r.text!='Confirm'],words,(1000,1000))=='UNKNOWN_DIALOG'


def test_gift_search_has_separate_scene_and_modal_veto():
    words=json.loads((LOCALES/'en/locale.json').read_text())
    records=[Text('E.G.O Gift Search',(110,40,160,35),.99),Text('0/3',(870,800,35,30),.99)]
    assert classify(records,words,(1000,1000))=='GIFT_SEARCH'
    assert classify(records+[Text('Cancel',(400,630,80,30),.99)],words,(1000,1000))=='UNKNOWN_DIALOG'
    assert classify(records+[Text('E.G.O Gift GET!',(430,240,150,30),.99),
        Text('Confirm',(465,730,80,25),.99)],words,(1000,1000))=='GIFT_GET'


@pytest.mark.parametrize('locale,mirror,inferno,enter,exploring', [
    ('en', 'Mirror', 'Inferno', 'Enter', 'Before Entry'),
    ('jp', '鏡ダンジョン', '地獄', '入場', '探索状況'),
])
def test_stable_words_and_position_ignore_artwork_and_values(locale, mirror, inferno, enter, exploring):
    words = json.loads((LOCALES / locale / 'locale.json').read_text(encoding='utf-8'))
    drive = [Text(mirror, (300, 400, 100, 30), .99), Text(inferno, (820, 100, 100, 40), .99)]
    assert classify(drive, words, (1000, 1000)) == 'DRIVE'
    entry = [Text(enter, (830, 680, 80, 35), .99), Text(exploring, (760, 160, 100, 30), .99), Text('7498', (800, 70, 100, 30), .99)]
    assert classify(entry, words, (1000, 1000)) == 'MIRROR_ENTRY'
    assert classify(entry[:-1], words, (1000, 1000)) == 'MIRROR_ENTRY'
    assert classify([Text(enter, (100, 100, 80, 35), .99)], words, (1000, 1000)) == 'UNKNOWN'


def test_resource_dialog_wins_over_menu():
    words = json.loads((LOCALES / 'en/locale.json').read_text())
    records = [Text('Mirror', (300, 400, 100, 30), .99), Text('Inferno', (820, 100, 100, 40), .99), Text('Purchase Lunacy', (400, 400, 200, 40), .99)]
    assert classify(records, words, (1000, 1000)) == 'RESOURCE_DIALOG'


def test_retained_drive_truncated_menu_needs_independent_heading():
    words = json.loads((LOCALES / 'en/locale.json').read_text())
    records = [Text('Mirro', (300, 400, 100, 30), .92), Text('Inferno', (820, 100, 100, 40), .99)]
    assert classify(records, words, (1000, 1000)) == 'DRIVE'
    assert classify(records[:1], words, (1000, 1000)) == 'UNKNOWN'
    assert classify([Text('MIRROR OF', (300, 400, 100, 30), .99), records[1]], words, (1000, 1000)) == 'UNKNOWN'


def test_box_inset_always_remains_inside_recognition():
    for width in (1, 2, 5, 100):
        x, y, w, h = inset_box((10, 20, width, width))
        assert 10 <= x < x + w <= 10 + width
        assert 20 <= y < y + h <= 20 + width


def test_tutorial_and_incomplete_modal_veto_underlying_enter():
    words=json.loads((LOCALES/'en/locale.json').read_text())
    underneath=[Text('Enter',(830,680,80,35),.99),Text('Before Entry',(760,160,100,30),.99)]
    # Live proof (evidence/runtime/window-20261006-023714/frame-0001.json): this
    # overlay shows the entry page and its sentence underneath, and the click on
    # Enter did nothing, so the tutorial veto has to keep winning.
    assert classify(underneath+[Text('Select the door',(630,510,180,30),.99)],words,(1000,1000))=='TUTORIAL'
    prompt=Text('Will you enter Anything?',(330,460,300,30),.99)
    cancel=Text('Cancel',(370,650,80,30),.99)
    confirm=Text('Enter',(580,650,80,30),.99)
    assert classify(underneath+[prompt,cancel,confirm],words,(1000,1000))=='ENTRY_CONFIRM'
    for incomplete in ([prompt,confirm],[cancel,confirm],[prompt,cancel]):
        assert classify(underneath+incomplete,words,(1000,1000))=='UNKNOWN_DIALOG'


def test_dungeon_progress_prompt_is_a_named_resume_page():
    words = json.loads((LOCALES / 'en/locale.json').read_text())
    # Live proof: evidence/runtime/window-20261006-025617/frame-0002.json is the
    # prompt an in-progress run shows when Enter is pressed again. Halt
    # Exploration would throw that run away, so the page has to be named here
    # instead of being vetoed as an unnamed dialog.
    page = [Text('Dungeon Progress', (445, 310, 120, 26), .99),
            Text('Resume', (470, 536, 62, 30), .99),
            Text('Halt Exploration', (440, 600, 140, 30), .99),
            Text('Cancel', (455, 666, 70, 28), .99)]
    assert classify(page, words, (1000, 1000)) == 'RESUME_DIALOG'
    assert classify(page[1:], words, (1000, 1000)) == 'UNKNOWN_DIALOG'


def test_the_gift_pickup_popup_is_named_over_the_map_behind_it():
    words = json.loads((LOCALES / 'en/locale.json').read_text())
    # Live proof: evidence/runtime/window-20261006-201621/frame-0001.json — the modal
    # the run raises over the map after picking a gift up.
    page = [Text('E.G.O Gifts', (832, 170, 256, 58), 1.0),
            Text('Wound Clerid', (546, 327, 252, 42), 1.0),
            Text('View Desc.', (482, 428, 152, 38), .96),
            Text('Confirm', (916, 825, 126, 40), 1.0)]
    assert classify(page, words, (1920, 1080)) == 'EGO_GIFT_POPUP'
    # The title alone is not enough: without the modal's Confirm it is not that page.
    assert classify([item for item in page if item.text != 'Confirm'],
                    words, (1920, 1080)) != 'EGO_GIFT_POPUP'


def test_encounter_reward_card_is_named_before_the_generic_dialog():
    words = json.loads((LOCALES / 'en/locale.json').read_text())
    # Live proof: evidence/runtime/window-20261006-034714/frame-0022.json is the
    # pick-one screen a cleared node hands back. It also carries Cancel, so the
    # generic dialog veto would swallow it; Cancel must never be the plan target.
    page = [Text('Select Encounter Reward Card', (434, 174, 734, 54), .99),
            Text('Selectable', (1326, 176, 174, 50), .99),
            Text('X Cancel', (690, 770, 150, 41), .94),
            Text('Confirm', (1130, 766, 164, 45), .99)]
    assert classify(page, words, (1920, 1080)) == 'REWARD_CARD'
    without_title = [item for item in page
                     if item.text != 'Select Encounter Reward Card']
    assert classify(without_title, words, (1920, 1080)) == 'UNKNOWN_DIALOG'


def test_the_shop_node_is_named_by_its_title_and_leave_button():
    words = json.loads((LOCALES / 'en/locale.json').read_text())
    # Live proof: evidence/runtime/window-20261006-042123/frame-0001.json is what
    # the "Thick Rumbling Hum" encounter panel's Enter handed back (a Shop node).
    # Leave is the only budget-safe input there, so the page has to be named
    # instead of falling into the generic dialog veto.
    page = [Text('Shop', (334, 154, 98, 54), .99),
            Text('Super Shop', (1000, 176, 128, 28), .99),
            Text('Leave', (1622, 945, 150, 53), 1.0)]
    assert classify(page, words, (1920, 1080)) == 'SHOP'
    without_leave = [item for item in page if item.text != 'Leave']
    assert classify(without_leave, words, (1920, 1080)) != 'SHOP'
    # Leaving asks first, and the shop labels stay visible behind the prompt, so
    # the question has to outrank SHOP (live: window-20261006-042529/frame-0002).
    asking = page + [Text('Leave the shop?', (846, 496, 224, 40), .99),
                     Text('Confirm', (1116, 722, 110, 34), 1.0),
                     Text('X Cancel', (706, 720, 138, 36), .94)]
    assert classify(asking, words, (1920, 1080)) == 'SHOP_LEAVE'


def test_the_shops_purchase_question_is_named_over_the_shelf_it_covers():
    words = json.loads((LOCALES / 'en/locale.json').read_text())
    # The purchase question is not in the locale yet: the first purchase this project
    # sends is the frame that names it.  Until then it is named the way the leave
    # question is -- by the pair the shelf never shows on its own, with the shop's own
    # labels still readable behind it -- because a page that let the shop plan run
    # behind it would send a second purchase, a refresh or Leave.
    shelf = [Text('Shop', (334, 154, 98, 54), .99),
             Text('Leave', (1622, 945, 150, 53), 1.0),
             Text('Prejudice', (1118, 726, 160, 26), .99),
             Text('152', (1124, 688, 60, 30), .99)]
    assert classify(shelf, words, (1920, 1080)) == 'SHOP'
    asking = shelf + [Text('Confirm', (1116, 722, 110, 34), 1.0),
                      Text('X Cancel', (706, 720, 138, 36), .94)]
    assert classify(asking, words, (1920, 1080)) == 'SHOP_PURCHASE'
    # The same pair over anything that is not a shop is some other page's question:
    # every dialog in the run carries a Confirm beside a Cancel.
    assert classify(asking[2:], words, (1920, 1080)) != 'SHOP_PURCHASE'


def test_the_cutscene_is_named_by_its_skip_button():
    words = json.loads((LOCALES / 'en/locale.json').read_text())
    # Live proof: evidence/runtime/window-20261006-044556/frame-0023.json is the
    # abnormality intro the floor's first node handed back. It never advanced by
    # itself, so the window has to name it and skip it instead of waiting.
    page = [Text('A thing wearing human skin was dancing in place, clicking and',
                 (108, 504, 738, 36), .99),
            Text('Clopping like a spider, it talks to me', (114, 611, 422, 28), .99),
            Text('00:00:02:12', (124, 194, 126, 22), .999),
            Text('REC', (870, 192, 64, 28), 1.0),
            Text('SKIP', (1620, 919, 152, 99), 1.0)]
    assert classify(page, words, (1920, 1080)) == 'CUTSCENE'
    # The live event story (window-20261006-203xxx: "What does this signboard say?")
    # carries SKIP at [1618,919,154,99] with no readable REC badge at all, so SKIP in
    # that corner band names the page on its own.
    story = [Text('What does this signboard say?', (114, 510, 368, 28), 1.0),
             Text('It hangs itself on a tree, trying to make its content known.',
                  (114, 543, 676, 28), .98),
             Text('SKIP', (1618, 919, 154, 99), 1.0)]
    assert classify(story, words, (1920, 1080)) == 'CUTSCENE'
    # A SKIP-shaped token anywhere else is still not enough to claim the page.
    moved = [item if item.text != 'SKIP' else Text('SKIP', (300, 300, 152, 99), 1.0)
             for item in story]
    assert classify(moved, words, (1920, 1080)) != 'CUTSCENE'


def test_the_event_choice_page_is_named_by_its_heading_and_rows():
    words = json.loads((LOCALES / 'en/locale.json').read_text())
    # Live proof: evidence/runtime/window-20261006-044943/frame-0015.json is the
    # abnormality event's "Choices" page. It also carries a REC badge, so it must be
    # named before anything can read it as a cutscene.
    page = [Text('Choices', (1050, 166, 168, 46), 1.0),
            Text('I think we will smile.', (1096, 311, 290, 28), .96),
            Text("Don't make any expression.", (1096, 464, 378, 28), .99),
            Text('Select to gain a Blunt E.G.O Gift', (1096, 500, 322, 26), .995),
            Text('Cry and cry until you sink.', (1096, 643, 366, 33), .997),
            Text('REC', (868, 200, 62, 22), 1.0)]
    assert classify(page, words, (1920, 1080)) == 'EVENT_CHOICE'
    # The heading alone is not enough: a Choices label with no column under it must
    # not turn a stray screen into an input target.
    heading_only = [item for item in page if item.text in ('Choices', 'REC')]
    assert classify(heading_only, words, (1920, 1080)) != 'EVENT_CHOICE'


def test_the_event_result_is_named_and_its_ready_form_is_its_own_page():
    words = json.loads((LOCALES / 'en/locale.json').read_text())
    # Live proof: evidence/runtime/window-20261006-045451/frame-0001.json is the
    # event's outcome page with the bottom-right control still dim, and frame-0002.json
    # is the same page one tap later, when that slot carries a bright Continue.
    dim = [Text('Result', (1068, 168, 138, 42), 1.0),
           Text("Don't make any expression.", (1066, 317, 352, 28), .997),
           Text("E.G.O Gift Today's Expression obtained!", (1088, 470, 524, 28), 1.0),
           Text('REC', (876, 200, 60, 22), .998)]
    assert classify(dim, words, (1920, 1080)) == 'EVENT_RESULT'
    lit = dim + [Text('Continue', (1588, 943, 218, 55), 1.0)]
    assert classify(lit, words, (1920, 1080)) == 'EVENT_RESULT_READY'
    # A dim SKIP (the cutscene slot before the story is tapped) must not be read as the
    # ready form, and the Result heading alone is not enough without the REC badge.
    with_skip = dim + [Text('SKIP', (1620, 923, 152, 93), 1.0)]
    assert classify(with_skip, words, (1920, 1080)) == 'EVENT_RESULT'
    # The live signboard event reaches the outcome page with a bright "Proceed" and no
    # readable REC badge, so the Result panel alone names the ready form.
    live = [Text('Result', (1068, 168, 140, 42), 1.0),
            Text('Its desperation is almost pitiable.', (110, 611, 386, 26), 1.0),
            Text('Pick a rose.', (1062, 315, 158, 34), .99),
            Text('Proceed', (1594, 945, 206, 49), 1.0)]
    assert classify(live, words, (1920, 1080)) == 'EVENT_RESULT_READY'
    # Without REC the page is still named from its Result panel, but with no Continue
    # or Proceed token it stays the dim form the story tap has to reveal.
    without_rec = [item for item in live if item.text != 'Proceed']
    assert classify(without_rec, words, (1920, 1080)) == 'EVENT_RESULT'


def test_the_choices_page_beats_the_cutscene_badge_it_shares():
    words = json.loads((LOCALES / 'en/locale.json').read_text())
    # Live proof: the cutscene's SKIP press handed back a page that carries the story
    # playback's REC badge AND its SKIP control together with the Choices heading
    # (evidence/runtime/window-20261006-051213/frame-0002.json). Naming it a cutscene
    # would keep pressing SKIP on the event's options forever.
    page = [Text('REC', (864, 196, 64, 28), 1.0),
            Text('SKIP', (1632, 931, 132, 79), 1.0),
            Text('Choices', (1050, 166, 170, 46), 1.0),
            Text('Reach out and hold it.', (1090, 380, 300, 28), .98),
            Text('Step back and watch.', (1090, 520, 280, 28), .97)]
    assert classify(page, words, (1920, 1080)) == 'EVENT_CHOICE'


def test_the_shop_heal_sinners_modal_is_named_off_its_title_and_its_options():
    # The live tokens of evidence/runtime/window-20261012-212047/frame-0012.json: the modal
    # the shop opens over its own panel, whose three numbered ways each carry their own 100.
    words=json.loads((LOCALES/'en/locale.json').read_text())
    modal=[Text('Heal Sinners',(212,55,256,42),1.0),Text('3093',(1476,120,138,38),1),
           Text('I. Greatly heal a single Sinner.',(1256,246,380,33),.968),
           Text('100',(1764,246,52,39),1),
           Text('2. Moderately heal every Sinner.',(1246,432,332,28),.991),
           Text('100',(1764,428,54,42),1),
           Text('3. Revive a single Sinner.',(1246,611,326,34),.991),
           Text('100',(1768,611,50,42),1),Text('Return',(1610,941,172,55),1)]
    assert classify(modal,words,(1920,1080))=='HEAL_SINNERS'


def test_the_heal_sinners_title_alone_does_not_name_the_page():
    # A title over a page that does not print the modal's three-option structure is not the
    # modal: the structure is the second, independent proof.
    words=json.loads((LOCALES/'en/locale.json').read_text())
    title=[Text('Heal Sinners',(212,55,256,42),1.0),Text('100',(1764,246,52,39),1),
           Text('Return',(1610,941,172,55),1)]
    assert classify(title,words,(1920,1080))!='HEAL_SINNERS'


def test_the_shop_revive_picker_is_named_off_its_own_ask():
    # The modal's second step, whose own tokens are
    # evidence/runtime/window-20261012-213008/frame-0002.json: it asks for the Sinner where
    # the three-way question was, and the revive row keeps its ordinal with its own 100.
    words = json.loads((LOCALES / 'en/locale.json').read_text())
    picker = [Text('Heal Sinners', (212, 55, 256, 42), 1.0), Text('3093', (1682, 142, 106, 62), 1),
              Text('Select the Sinner to revive.', (102, 567, 330, 36), .996),
              Text('3. Revive a single Sinner.', (1246, 246, 326, 33), .991),
              Text('Revive Selected Sinner', (1260, 301, 226, 26), .99),
              Text('100', (1764, 246, 52, 41), 1)]
    assert classify(picker, words, (1920, 1080)) == 'REVIVE_PICK'
    # The live OCR also reads the same ask without its full stop
    # (window-20261012-214235/frame-0001.json: 'Select the Sinner to revive' at
    # [106,571,324,28]) and can misread a letter, so neither is what names the step.
    without_stop = [Text('Select the Sinner to revive', (106, 571, 324, 28), .99)
                    if r.text.startswith('Select') else r for r in picker]
    assert classify(without_stop, words, (1920, 1080)) == 'REVIVE_PICK'
    misspelt = [Text('Select the Sinner to revlve.', (102, 567, 330, 36), .996)
                if r.text.startswith('Select') else r for r in picker]
    assert classify(misspelt, words, (1920, 1080)) == 'REVIVE_PICK'
    # The ask is only this step over the modal's own title, and the three-way modal is
    # still the step that asks it.
    without_title = [r for r in picker if r.text != 'Heal Sinners']
    assert classify(without_title, words, (1920, 1080)) != 'REVIVE_PICK'
    with_options = ([r for r in picker if not r.text.startswith('3.')] +
                    [Text('I. Greatly heal a single Sinner.', (1256, 246, 380, 33), .968),
                     Text('2. Moderately heal every Sinner.', (1246, 432, 332, 28), .991),
                     Text('3. Revive a single Sinner.', (1246, 611, 326, 34), .991),
                     Text('100', (1768, 611, 50, 42), 1)])
    assert classify(with_options, words, (1920, 1080)) == 'HEAL_SINNERS'


def test_the_revived_sinners_notice_is_named_off_the_words_it_prints():
    # The panel's third state, whose own tokens are
    # evidence/runtime/window-20261012-214803/frame-0001.json: the modal's title is still
    # there, the ask is gone, and the notice names the Sinner that came back over the
    # modal's own button, now Leave.
    words = json.loads((LOCALES / 'en/locale.json').read_text())
    done = [Text('Hong Lu, revived, returns to battle.', (108, 573, 416, 28), .98),
            Text('Leave', (1622, 943, 150, 53), 1.0),
            Text('Heal Sinners', (212, 55, 256, 42), 1.0)]
    assert classify(done, words, (1920, 1080)) == 'REVIVE_DONE'
    # The live OCR dropped the final stop and reads the same words from the modal's own
    # notice (window-20261012-214803/frame-0002.json).
    without_stop = [Text(r.text.rstrip('.') if r.text.startswith('Hong') else r.text, r.box,
                         r.score) for r in done]
    assert classify(without_stop, words, (1920, 1080)) == 'REVIVE_DONE'
    # 'revived' in the line is what names it: the same notice without it is the picker's
    # own ask or nothing at all, never this state.
    other = [Text('Hong Lu, returns to battle.', (108, 573, 340, 28), .98)] + done[1:]
    assert classify(other, words, (1920, 1080)) != 'REVIVE_DONE'


def test_a_token_read_with_a_character_slip_is_read_again_not_guessed():
    # Live 2026-10 redesign: the star page's own control comes back as 'Select Al
    # Graoes' at .92 (evidence/runtime/packaged-mirror-20261015-070250/frame-0010.json).
    assert close_to('Select Al Graoes', 'Select All Graces')
    assert close_to('Select All Graces', 'Select All Graces')
    # Words that are actually different stay different: this forgives spelling, not
    # another button, and the caller still anchors on the band and the page's other
    # controls.
    assert not close_to('Enhance All', 'Select All Graces')
    assert not close_to('Enter', 'Rental')
    assert not close_to('', 'Enter')
    records = [Text('Select Al Graoes', (1732, 744, 122, 32), .924),
               Text('Select All Graces', (1730, 100, 122, 32), .99)]
    band = (.88, .66, .99, .75)
    assert find(records, r'^Select\s*A(?:ll|I)\s*Graces$', band, (1920, 1080), .8) == []
    assert find_read(records, 'Select All Graces', band, (1920, 1080)) == [records[0]]


