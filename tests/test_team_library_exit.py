"""The Mirror task leaves the Sinners page it was started on.

Live 2026-12-02 22:51 (pi-20261202-225059): the player had looked at the teams and left
the game on the Sinners page; the scheduled list reached the Mirror task and it stopped
on its first look with page_is_observe_only. The bar below is retyped from that frame's
OCR (the account number beside the level is left out).
"""
from maalimbus.daily import daily_pages as pages
from maalimbus.screen.vision import Text
from maalimbus.mirror.window import CLICK, RECORD, plan_step, successor_ok

SIZE = (1920, 1080)
BAR = [('093', (68, 956, 114, 80), .996), ('10/147', (546, 990, 78, 36), .984), ('LUNACY', (800, 950, 64, 30), .998),
       ('Inventory', (914, 998, 100, 32), 1.0), ('Window', (1190, 966, 90, 32), 1.0), ('Sinners', (1306, 974, 92, 32), .99),
       ('Drive', (1436, 966, 70, 32), .998), ('Theater', (1546, 966, 86, 32), 1.0), ('Extract', (1664, 968, 88, 28), 1.0),
       ('Dispense', (1784, 972, 84, 22), 1.0)]


def texts(rows):
    return [Text(*row) for row in rows]


def test_the_drive_tab_is_bound_only_with_the_whole_bar_read():
    assert pages.drive_tab(texts(BAR), SIZE) == [1436, 966, 70, 32]
    # A dungeon's team page mistaken for the library has no such bar.
    for missing in ('Window', 'Sinners', 'Inventory', 'Drive'):
        assert pages.drive_tab(texts([row for row in BAR if row[0] != missing]), SIZE) is None, missing


def test_the_team_library_is_left_through_the_drive_tab_or_not_at_all():
    box = [1436, 966, 70, 32]
    plan = plan_step('TEAM_LIBRARY', controls={'team_library.drive_tab': box})
    assert plan['action'] == CLICK and plan['target'] == box
    assert plan['reason'] == 'the_drive_tab_of_the_bar_leaves_the_team_library_for_the_mirror_menu'
    assert successor_ok(plan, 'DRIVE') and successor_ok(plan, 'MIRROR_ENTRY')
    # The fixed box of the main screen's Drive button is not this page's permission.
    plan = plan_step('TEAM_LIBRARY', controls={'home.drive_button': [1438, 968, 68, 28]})
    assert plan['action'] == RECORD and plan['reason'] == 'team_library_drive_tab_not_read'
