"""The Luxcavation pages as the text reader printed them, and what the task would press.

Captured by hand on 2026-11-30 (a 1280x720 device, read at 1920x1080): the EXP tab with
stages 08-10, the Thread tab on a day when only Sloth was open, and Thread's Level
Select list. The rows are the OCR of those three screenshots; the screenshots themselves
are local evidence.
"""
from maalimbus.daily import lux_pages
from maalimbus.screen.vision import Text

SIZE = (1920, 1080)


def texts(rows):
    return [Text(text, box, score) for text, box, score in rows]


EXP = texts([
    ('M', (62, 946, 10, 10), 0.757),
    ('093', (66, 956, 122, 80), 0.948),
    ('Luxcavation', (118, 283, 196, 28), 0.998),
    ('Thread', (194, 474, 116, 42), 1.0),
    ('EXP', (222, 375, 60, 37), 1.0),
    ('11/147', (318, 990, 76, 36), 0.998),
    ('20', (320, 943, 38, 33), 1.0),
    ('23', (450, 946, 34, 28), 1.0),
    ('NON', (472, 210, 82, 44), 0.852),
    ('Useful Types', (476, 490, 132, 34), 0.998),
    ('STAGE', (484, 271, 52, 24), 1.0),
    ('08', (486, 291, 50, 46), 0.999),
    ('Rewards', (516, 639, 86, 28), 0.971),
    ('Skip Battle', (516, 756, 150, 28), 0.999),
    ('Consecutive Battle ×1', (536, 367, 188, 26), 0.965),
    ('Difficulty: Lv 53', (536, 547, 206, 42), 0.973),
    ('Luxeavation #8 (Slash)', (560, 277, 224, 38), 0.981),
    ('LUNACY', (568, 950, 72, 28), 0.999),
    ('Enter', (570, 700, 76, 36), 1.0),
    ('8314', (572, 984, 78, 48), 1.0),
    ('Inventory', (680, 998, 112, 32), 1.0),
    ('6', (720, 754, 38, 38), 0.966),
    ('-3', (728, 706, 20, 22), 0.95),
    ('NON', (984, 210, 82, 44), 0.86),
    ('Useful Types', (986, 488, 136, 38), 0.997),
    ('STAGE', (996, 271, 52, 24), 1.0),
    ('09', (998, 291, 50, 46), 0.999),
    ('Rewards', (1028, 639, 86, 28), 1.0),
    ('Skip Battle', (1028, 756, 150, 28), 1.0),
    ('Consecutive Battle ×1', (1048, 367, 188, 26), 0.962),
    ('Difficulty: Lv 58', (1048, 547, 206, 42), 0.992),
    ('Luxcavation #9 (Slash)', (1074, 279, 220, 34), 0.973),
    ('Enter', (1082, 700, 78, 36), 1.0),
    ('6', (1232, 754, 38, 38), 0.947),
    ('-3', (1240, 706, 20, 22), 0.713),
    ('NON', (1496, 210, 82, 44), 0.853),
    ('Useful Types', (1500, 492, 132, 34), 0.964),
    ('STAGE', (1508, 271, 56, 26), 1.0),
    ('10', (1510, 291, 44, 46), 0.999),
    ('Rewards', (1540, 639, 86, 28), 0.998),
    ('Skip Battle', (1540, 756, 150, 28), 1.0),
    ('Consecutive Battle ×1', (1560, 367, 186, 26), 0.98),
    ('Difficulty: Lv 63', (1560, 547, 206, 42), 0.992),
    ('.uxeavation #10 (Slash)', (1588, 279, 218, 34), 0.97),
    ('Enter', (1594, 700, 78, 36), 1.0),
    ('6', (1744, 752, 38, 38), 0.915),
    ('3', (1754, 706, 16, 22), 0.971),
])
THREAD = texts([
    ('093', (58, 946, 138, 94), 0.95),
    ('Luxcavation', (118, 283, 196, 28), 0.999),
    ('Thread', (194, 474, 118, 42), 1.0),
    ('EXP', (222, 377, 58, 31), 1.0),
    ('11/147', (318, 990, 76, 36), 0.998),
    ('20', (320, 943, 38, 33), 1.0),
    ('Consecutive Battle ×1', (444, 321, 206, 26), 0.971),
    ('Rewards', (446, 645, 82, 22), 1.0),
    ('23', (450, 946, 34, 28), 1.0),
    ('Skip Battle', (476, 752, 160, 34), 0.96),
    ('Enter', (512, 702, 96, 36), 1.0),
    ('Sloth', (524, 262, 70, 35), 0.989),
    ('LUNACY', (568, 950, 76, 28), 0.999),
    ('8314', (572, 984, 78, 46), 1.0),
    ('Inventory', (680, 998, 112, 32), 1.0),
    ('Daily Bonuses', (718, 37, 172, 34), 1.0),
    ('Skip Battle', (862, 752, 158, 34), 0.999),
    ('Opens WED', (872, 422, 134, 38), 0.999),
    ('Enter', (918, 704, 72, 30), 1.0),
    ('3/3', (952, 37, 58, 42), 0.894),
    ('20h left', (1062, 75, 110, 34), 0.998),
    ('Time Left', (1066, 41, 108, 28), 0.952),
    ('Skip Battle', (1246, 752, 158, 34), 0.999),
    ('Opens THU', (1260, 424, 126, 32), 0.994),
    ('Enter', (1304, 704, 70, 30), 1.0),
    ('K', (1630, 385, 24, 25), 0.782),
    ('Skip Battle', (1630, 752, 158, 34), 0.999),
    ('Opens FRI', (1648, 424, 120, 34), 0.996),
    ('297', (1666, 516, 30, 18), 0.786),
    ('Pride', (1686, 270, 54, 21), 0.749),
    ('Enter', (1688, 704, 70, 30), 1.0),
])
LEVELS = texts([
    ('093', (68, 956, 120, 80), 0.996),
    ('Luxcavation', (118, 283, 196, 28), 0.999),
    ('Thread', (194, 474, 118, 42), 1.0),
    ('EXP', (222, 373, 60, 37), 1.0),
    ('12/147', (318, 990, 78, 36), 0.976),
    ('20', (320, 943, 38, 33), 1.0),
    ('Cons', (442, 323, 56, 28), 0.996),
    ('Rewa', (446, 645, 46, 22), 0.988),
    ('23', (448, 943, 38, 33), 1.0),
    ('LUNACY', (568, 950, 74, 28), 0.999),
    ('8314', (572, 984, 76, 46), 1.0),
    ('Inventory', (682, 998, 108, 32), 0.999),
    ('Daily Bonuses', (722, 39, 166, 28), 0.999),
    ('Fairy Gentleman', (732, 575, 272, 42), 0.999),
    ('Fairy Gentleman', (734, 422, 268, 42), 1.0),
    ('Shock Centipede', (736, 730, 272, 42), 1.0),
    ('Difficulty Lv50', (738, 518, 218, 49), 0.993),
    ('Difficulty Lv40', (740, 361, 216, 53), 0.996),
    ('Difficulty Lv60', (742, 673, 210, 45), 0.991),
    ('Consecutive Battle ×1', (848, 260, 202, 27), 0.984),
    ('Level Select', (850, 160, 218, 42), 1.0),
    ('20h left', (1064, 75, 108, 34), 0.96),
    ('Time Lef.', (1066, 45, 100, 20), 0.804),
    ('Enter', (1178, 676, 94, 40), 1.0),
    ('Enter', (1180, 369, 88, 41), 1.0),
    ('Enter', (1182, 524, 86, 37), 1.0),
    ('-2', (1248, 579, 34, 40), 0.798),
    ('-2', (1248, 734, 34, 38), 0.962),
    ('-2', (1252, 428, 26, 34), 0.973),
    ('Skip Battle', (1628, 750, 160, 34), 0.999),
    ('Opens FRI', (1650, 428, 114, 28), 0.997),
    ('Enter', (1688, 704, 70, 30), 1.0),
])


def test_the_pages_are_told_apart_by_their_own_captions():
    assert lux_pages.page(EXP, SIZE) == 'LUXCAVATION' and lux_pages.shown_tab(EXP, SIZE) == 'experience'
    assert lux_pages.page(THREAD, SIZE) == 'LUXCAVATION' and lux_pages.shown_tab(THREAD, SIZE) == 'thread'
    assert lux_pages.page(LEVELS, SIZE) == 'LUX_LEVEL_SELECT'
    assert lux_pages.page(texts([('Luxcavation', (560, 150, 190, 40), .99)]), SIZE) is None    # the Drive button
    assert lux_pages.tab_button(EXP, SIZE, 'thread') == [194, 474, 116, 42]
    assert lux_pages.tab_button(THREAD, SIZE, 'experience') == [222, 377, 58, 31]


def test_exp_stages_come_left_to_right_with_level_and_cost():
    enter = lux_pages.stages(EXP, SIZE)
    assert [(s['level'], s['cost']) for s in enter] == [(53, 3), (58, 3), (63, 3)]
    assert enter[-1]['box'] == [1594, 700, 78, 36]
    skip = lux_pages.stages(EXP, SIZE, 'skip')
    assert [(s['level'], s['cost']) for s in skip] == [(53, 6), (58, 6), (63, 6)]


def test_only_the_days_open_thread_card_is_offered():
    assert [s['box'] for s in lux_pages.stages(THREAD, SIZE)] == [[512, 702, 96, 36]]
    assert [s['box'] for s in lux_pages.stages(THREAD, SIZE, 'skip')] == [[476, 752, 160, 34]]


def test_the_level_list_reads_each_row_with_its_own_enter():
    rows = lux_pages.levels(LEVELS, SIZE)
    assert [(r['level'], r['cost']) for r in rows] == [(40, 2), (50, 2), (60, 2)]
    assert rows[-1]['box'] == [1178, 676, 94, 40]
    assert lux_pages.levels(EXP, SIZE) == []


def test_the_module_count_is_read_off_the_status_bar():
    assert lux_pages.modules(EXP, SIZE) == 23
    assert lux_pages.modules(texts([('Luxcavation', (118, 283, 196, 28), .99)]), SIZE) is None


def test_drives_luxcavation_caption_is_read_enlarged_only_for_the_luxcavation_task():
    import json
    from pathlib import Path
    from types import SimpleNamespace

    import numpy as np

    from maalimbus.screen import drive_menu_native as menu
    locale = json.loads((Path(__file__).resolve().parents[1] / 'assets/resource/en/locale.json').read_bytes())
    # The Drive page as the full-frame read gives it: the header and the Mirror card, no Luxcavation.
    page = texts([('Inferno', (1614, 200, 182, 48), 1.0), ('Mirror', (620, 301, 84, 30), .93),
                  ('Dungeons', (604, 323, 109, 29), .999)])
    calls = []

    def run(kind, param, pixels):
        calls.append(tuple(param.roi))
        rows = [SimpleNamespace(text='Luxcavationf', score=.965, box=(276, 236, 584, 136))] if len(calls) == 2 else []
        return SimpleNamespace(hit=bool(rows), filtered_results=rows)
    image = np.zeros((1080, 1920, 3), np.uint8)
    quiet, proof = menu.repair(run, image, page, locale)
    assert not [p for p in proof if p['purpose'] == 'drive_lux_caption_magnified']
    menu.LUX_WANTED['on'] = True
    try:
        calls.clear()
        read, proof = menu.repair(run, image, page, locale)
    finally:
        menu.LUX_WANTED['on'] = False
    lux = [p for p in proof if p['purpose'] == 'drive_lux_caption_magnified']
    assert len(lux) == 1 and lux[0]['results'] and lux[0]['results'][0]['text'] == 'Luxcavationf'
    assert [t.text for t in read if t.text.startswith('Lux')] == ['Luxcavationf']
