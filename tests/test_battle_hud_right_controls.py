"""The battle HUD's Win Rate / Damage pair can sit further right than it used to.

Live pi-20261210-104132 frame-0457 (2026-12-10, wave 3/3): the red battlefield hid the
TURN caption, and the Win/Rate/Damage captions were read at x .905, outside the
.74-.86 bands, so the page was UNKNOWN for a whole turn and the run stopped with
the_battle_stayed_unreadable. Rows retyped from that frame.
"""
from maalimbus.battle.battle_vision import battle_hud, hud_controls
from maalimbus.screen.vision import Text

SIZE = (1920, 1080)
ROWS = [('WAVE', (24, 41, 42, 24)), ('3/3', (88, 37, 36, 32)), ('MAX', (1638, 44, 54, 28)),
        ('Win', (1716, 795, 44, 22)), ('Rate', (1712, 814, 50, 22)), ('Damage', (1700, 864, 76, 26))]


def records(rows):
    return [Text(text, box, .99) for text, box in rows]


def test_the_controls_on_the_right_edge_count():
    assert hud_controls(records(ROWS), SIZE) == 4


def test_wave_and_the_controls_identify_the_battle_without_turn():
    hud = battle_hud(records(ROWS), SIZE)
    assert hud is not None and hud['turn'] is None


def test_all_four_controls_name_the_board_but_three_do_not():
    """Wiki 9.3.18: MAX in its band plus Win/Rate/Damage appear on no other named page
    in 15,994 local frames; with neither corner caption all four are required."""
    hud = battle_hud(records(ROWS[2:]), SIZE)
    assert hud is not None and hud['turn'] is None and hud['wave'] is None
    assert battle_hud(records(ROWS[3:]), SIZE) is None
