"""An unnamed frame gets a plain name in the log; the loop's page names do not change.

The pages are retyped from the OCR of frames the census of 2026-12-03 found unnamed
(18,642 stored reads; 782 unnamed outside battles): words and boxes only, no account
number and no local path.
"""
import json

from maalimbus.screen import page_hints, page_names
from maalimbus.screen.vision import Text

SIZE = (1920, 1080)
BAR = [('Window', (1188, 968, 92, 32), .998), ('Sinners', (1308, 968, 90, 28), .999), ('Drive', (1438, 968, 68, 28), .996),
       ('Inventory', (910, 1004, 110, 22), .999), ('LUNACY', (800, 950, 64, 28), .99)]
PASS = [('Battle Pass', (264, 63, 174, 40), 1.0), ('Pass Missions', (470, 71, 174, 26), .999),
        ('Clear EXP Luxcavation 1 time(s)', (622, 434, 364, 28), .977)]
CHARGE = BAR + [('Charge Enkephalin', (796, 152, 326, 52), 1.0), ('Modules', (704, 319, 104, 34), 1.0),
                ('× Cancel', (710, 782, 144, 35), .928), ('Confirm', (1110, 784, 112, 33), 1.0)]
TITLE = [('Change Account', (78, 966, 170, 28), .999), ('Clear all caches', (300, 968, 168, 28), .999),
         ('FACE THE SIN, SAVE THE E.G.O', (560, 760, 800, 50), .99), ('TOUCH TO START', (760, 880, 400, 48), .98)]
MAINTENANCE = TITLE[:2] + [('You will be able to login after 12:00 (KST)', (678, 508, 560, 28), .982),
                           ('Server is under Scheduled Maintenance.', (684, 468, 544, 30), .997),
                           ('Close', (912, 680, 90, 36), 1.0)]


def texts(rows):
    return [Text(*row) for row in rows]


def test_the_readers_that_exist_name_what_the_loop_leaves_unnamed():
    assert page_hints.hint([], SIZE) == '转场（画面上没有文字）'
    assert page_hints.hint(texts(PASS), SIZE) == '通行证（任务列表或 Battle Pass）'
    assert page_hints.hint(texts(CHARGE), SIZE) == '兑换脑啡肽的对话框'
    assert page_hints.hint(texts(TITLE), SIZE) == '标题画面（等待点击开始）'
    assert page_hints.hint(texts(TITLE[:3]), SIZE) == '游戏启动中（标志、内容警告或标题载入）'
    assert page_hints.hint(texts([('PROJECT MOON', (760, 500, 400, 60), .99)]), SIZE) == '游戏启动中（标志、内容警告或标题载入）'
    assert page_hints.hint(texts(MAINTENANCE), SIZE) == '服务器维护的提示'
    assert page_hints.hint(texts([('WAVE1', (820, 500, 280, 80), .95)]), SIZE) == '战斗开场（WAVE 横幅）'
    assert page_hints.hint(texts([('CONNECTING', (860, 520, 200, 40), .97)]), SIZE) == '正在连接服务器'
    assert page_hints.hint(texts(BAR + [('Theater', (1546, 966, 86, 32), 1.0)]), SIZE) == '主界面的其他分页（底栏还在）'
    assert page_hints.hint(texts([('Commence', (1578, 946, 240, 48), 1.0), ('Predicted Odds: Very High', (1200, 700, 300, 30), .98)]),
                           SIZE) == '事件判定（准备开始）'
    assert page_hints.hint(texts([('Cancel', (700, 780, 140, 36), .99), ('Confirm', (1100, 780, 120, 36), 1.0),
                                  ('Pay a large sum.', (700, 500, 300, 30), .99)]), SIZE) == '商店的技能替换对话框'
    assert page_hints.hint(texts([('To Battle!', (1600, 900, 200, 50), .99)]), SIZE) == '战前编队页'
    # Stray digits on a frame still being drawn are a transition; a page of words none of
    # the readers knows stays unnamed.
    assert page_hints.hint(texts([('16', (100, 100, 30, 20), .99), ('99', (300, 100, 30, 20), .95)]), SIZE) == page_hints.TRANSITION
    assert page_hints.hint(texts([('Some Page Nobody Reads', (700, 500, 400, 30), .99)]), SIZE) is None


def test_a_named_page_gets_no_hint_and_a_battle_wait_is_called_what_it_is(tmp_path):
    record = dict(size=list(SIZE), ocr=[dict(text=t, box=list(b), score=s) for t, b, s in PASS])
    assert page_hints.for_step('SHOP', record) is None
    assert page_hints.for_step('UNKNOWN', record) == '通行证（任务列表或 Battle Pass）'
    assert page_hints.for_step('UNKNOWN', record, battle=True) == page_hints.BATTLE_ANIMATION
    assert page_hints.for_step('UNKNOWN', None) is None and page_hints.for_step('UNKNOWN', dict(frame='frame-0001')) is None
    # The step's observation names its frame; the frame's record holds the text.
    (tmp_path / 'frame-0007.json').write_text(json.dumps(record), encoding='utf-8')
    assert page_hints.for_step('UNKNOWN_DIALOG', dict(frame='frame-0007'), directory=tmp_path) == '通行证（任务列表或 Battle Pass）'
    assert page_hints.for_step('UNKNOWN', dict(frame='frame-0008'), directory=tmp_path) is None


def test_the_log_line_says_what_the_frame_shows_instead_of_unrecognised():
    memory = {}
    line = page_names.step_line(memory, 1, 'UNKNOWN', waiting=True, hint=page_hints.BATTLE_ANIMATION)
    assert line == '第 1 步 · 画面：战斗动画（等游戏播完） · 观察等待'
    # The same thing again is not repeated; another thing on an unnamed frame is a new line.
    assert page_names.step_line(memory, 2, 'UNKNOWN', waiting=True, hint=page_hints.BATTLE_ANIMATION) is None
    assert '转场' in page_names.step_line(memory, 3, 'UNKNOWN', waiting=True, hint='转场（画面上没有文字）')
    # Without a hint the line is what it was.
    assert '未识别的画面（UNKNOWN）' in page_names.step_line({}, 1, 'UNKNOWN', waiting=True)
