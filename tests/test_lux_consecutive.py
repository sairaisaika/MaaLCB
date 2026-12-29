"""The consecutive-battle count of EXP and Thread: set before the Enter that starts the fight.

The game added "Consecutive Battle ×N" above each EXP card and above Thread's Level
Select list (seen in every frame from 2026-12-10 on). The player asked on 2026-12-11 for
a setting of 1-10 fights per entry; the fights themselves need no input.
The chooser row under the caption is ``1« [-] N [+] »10`` (the player's screenshot).
"""
from maalimbus.daily import lux_pages, lux_run
from maalimbus.screen.vision import Text
from test_lux_pages import EXP, SIZE
from patching import patch_loop

ENTER = [1594, 700, 78, 36]   # stage 10's Enter in EXP
CAPTION = [1560, 367, 186, 26]


def exp_with(count=1, chooser=None, modules=None):
    page = [t for t in EXP if not t.text.startswith('Consecutive')]
    page += [Text('Consecutive Battle ×%d' % c, tuple(b), .98) for c, b in
             ((1, (536, 367, 188, 26)), (1, (1048, 367, 188, 26)), (count, tuple(CAPTION)))]
    if chooser is not None:
        page += [Text('1«', (1518, 410, 30, 24), .9), Text(str(chooser), (1640, 408, 34, 28), .95),
                 Text('»10', (1760, 410, 44, 24), .9)]
    if modules is not None:
        page = [t for t in page if not (t.text.isdigit() and t.box[1] > 900)]
        page.append(Text(str(modules), (448, 943, 38, 33), 1.0))
    return page


def decision(page, cost=3):
    return dict(box=ENTER, cost=cost, level=63, modules=lux_pages.modules(page, SIZE))


def test_the_caption_in_the_entered_cards_column_is_read():
    assert lux_pages.consecutive(exp_with(4), SIZE, near=ENTER) == dict(count=4, box=CAPTION)
    assert lux_pages.consecutive(exp_with(4), SIZE, near=[1082, 698, 76, 38])['count'] == 1


def test_a_count_already_right_enters_at_once():
    page = exp_with(1)
    assert lux_run.count_plan(page, SIZE, decision(page), 1, 'LUXCAVATION')['action'] == 'enter'


def test_the_chooser_is_opened_then_set_by_its_own_controls():
    page = exp_with(1)
    assert lux_run.count_plan(page, SIZE, decision(page), 3, 'LUXCAVATION') == dict(
        action='open', box=CAPTION, shown=1, target=3)
    page = exp_with(1, chooser=1)
    plan = lux_run.count_plan(page, SIZE, decision(page), 3, 'LUXCAVATION')
    assert plan['action'] == 'press' and plan['control'] == 'plus' and plan['times'] == 2
    assert 1640 + 34 < plan['box'][0] + plan['box'][2] / 2 < 1760     # between the count and »10
    rich = exp_with(1, chooser=1, modules=99)
    ten = lux_run.count_plan(rich, SIZE, decision(rich), 10, 'LUXCAVATION')
    assert ten['control'] == 'ten' and ten['box'] == [1760, 410, 44, 24]
    page = exp_with(5, chooser=5)
    one = lux_run.count_plan(page, SIZE, decision(page, cost=15), 1, 'LUXCAVATION')
    assert one['control'] == 'one' and one['box'] == [1518, 410, 30, 24]


def test_the_count_is_lowered_to_what_the_modules_pay_for():
    page = exp_with(1, modules=7)
    plan = lux_run.count_plan(page, SIZE, decision(page), 5, 'LUXCAVATION')
    assert plan['target'] == 2
    page = exp_with(2, modules=7)
    assert lux_run.count_plan(page, SIZE, decision(page, cost=6), 5, 'LUXCAVATION') == dict(
        action='enter', count=2, note='fewer_fights_the_modules_pay_for')


def test_a_count_the_game_kept_does_not_stop_a_stage_one_fight_can_pay_for():
    # The game remembers the last count: ×10 prints 30 modules, and 5 on hand pay for one.
    page = exp_with(10, modules=5)
    page = [t for t in page if t.text not in ('-3',)] + [Text('-30', (1736, 706, 34, 22), .9)]
    assert lux_run.choose(page, SIZE, 'experience')['action'] == 'click'


def test_the_walk_sets_three_fights_enters_and_books_the_day_once(monkeypatch, tmp_path):
    from test_lux_run import BUILD, NOW, TEAM_PAGE, Journal, record, rows
    from maalimbus.mirror import runner
    from maalimbus.daily.daily_ledger import DailyLedger
    pages = [('LUXCAVATION', exp_with(1, modules=40)), ('LUXCAVATION', exp_with(1, chooser=1, modules=40)),
             ('LUXCAVATION', exp_with(3, chooser=3, modules=40)), ('PRE_BATTLE_TEAM', rows(TEAM_PAGE))]
    queue, pressed, extra = list(pages), [], []
    patch_loop(monkeypatch, 'observe', lambda observer, deadline=None, **kw: record(*queue[0]))

    def click(device, observer, box, label=None, **kw):
        pressed.append((label, list(box)))
        if len(queue) > 1 and label != 'lux_consecutive_battle_plus':
            queue.pop(0)
        return dict(passed=True, settled=record(*queue[0]))
    patch_loop(monkeypatch, 'one_shot_click', click)
    monkeypatch.setattr(lux_run.time, 'sleep', lambda seconds: None)

    class Device:
        def click(self, x, y):
            extra.append((x, y))
            queue.pop(0)          # the second plus lands: the caption now reads ×3
    fought = []

    def battle(slot, battles=1):
        fought.append(battles)
        return dict(reason='stop_page_reached', clicks_sent=9,
                    steps=[dict(page_before='PRE_BATTLE_TEAM'), dict(page_before='BATTLE_VICTORY')])
    folder = tmp_path / 'pi-test'
    folder.mkdir()
    journal = Journal()
    result = lux_run.run(tmp_path, folder, None, Device(), journal, 'experience', BUILD, battle, now=NOW, battles=3)
    labels = [label for label, _ in pressed]
    assert labels[:3] == ['lux_consecutive_battle_chooser', 'lux_consecutive_battle_plus',
                          'lux_the_highest_open_stage_is_entered'] and len(extra) == 1
    assert fought == [3] and result['passed'] and result['battles'] == 3
    assert DailyLedger(tmp_path / lux_run.LEDGER).summary({'experience': 1}, NOW)['items'][0]['left'] == 0


#: The player's screenshot of stage 10 with the chooser open (×10), pasted at game scale
#: into a 1920x1080 frame and read by the project's OCR (2026-12-11). The buttons, as
#: measured on that picture: 1« x 1482-1520, minus 1525-1565, plus 1732-1771, »10
#: 1776-1815, all on the row y 412-451.
SCREENSHOT = [Text(*row) for row in [
    ('1', (1486, 420, 34, 22), 1.00),
    ('Useful Types', (1486, 494, 132, 34), 1.00),
    ('STAGE', (1496, 279, 48, 24), 1.00),
    ('10', (1496, 299, 52, 44), 1.00),
    ('Rewards', (1524, 637, 88, 32), 1.00),
    ('Skip Battle', (1530, 756, 140, 22), 0.98),
    ('Consecutive Battle ×10', (1544, 371, 200, 28), 0.97),
    ('Difficulty: Lv 63', (1544, 545, 202, 46), 1.00),
    ('P Luxcavation #10 (Blur', (1576, 291, 208, 20), 0.97),
    ('Enter', (1584, 702, 68, 28), 1.00),
    ('10', (1634, 418, 26, 26), 1.00),
    ('-30', (1728, 702, 34, 28), 0.99),
    ('FR', (1730, 220, 70, 40), 0.56),
    ('60', (1730, 756, 30, 26), 1.00),
    ('10', (1778, 422, 34, 16), 0.99)]]


def test_on_the_players_screenshot_every_control_lands_on_its_button():
    enter = [1584, 702, 68, 28]
    caption = lux_pages.consecutive(SCREENSHOT, SIZE, near=enter)
    assert caption['count'] == 10
    chooser = lux_pages.stepper(SCREENSHOT, SIZE, caption['box'])
    assert chooser['value'] == 10
    for name, (lo, hi) in dict(one=(1482, 1520), minus=(1525, 1565), plus=(1732, 1771), ten=(1776, 1815)).items():
        x, y, w, h = chooser[name]
        assert lo <= x + w / 2 <= hi and 412 <= y + h / 2 <= 451, name
    plan = lux_run.count_plan(SCREENSHOT, SIZE, dict(box=enter, cost=30, level=63, modules=99), 3, 'LUXCAVATION')
    assert (plan['control'], plan['times']) == ('minus', 7)
