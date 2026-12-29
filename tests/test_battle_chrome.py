"""The battle's fixed buttons: cut from the player's own board, then read on any frame (wiki 9.3.18)."""
import numpy as np
import pytest

from maalimbus.battle import battle_chrome
from maalimbus.release import own_capture
from maalimbus.screen.vision import Text

GEAR_X, GEAR_Y, GEAR_W, GEAR_H = battle_chrome.GEAR[1]
MAX_X, MAX_Y, MAX_W, MAX_H = battle_chrome.MAX[1]


def _board(seed=7, with_max=True):
    """A synthetic 1920x1080 frame with a textured gear button and a yellow MAX button."""
    rng = np.random.default_rng(seed)
    image = (rng.integers(0, 40, size=(1080, 1920, 3))).astype(np.uint8)
    gear = rng.integers(0, 255, size=(GEAR_H, GEAR_W, 3)).astype(np.uint8)
    image[GEAR_Y:GEAR_Y + GEAR_H, GEAR_X:GEAR_X + GEAR_W] = gear
    if with_max:
        speed = np.zeros((MAX_H, MAX_W, 3), np.uint8)
        speed[8:26, 6:56] = (0, 200, 230)  # BGR yellow letters
        speed[12:22, 10:52:6] = (0, 0, 0)
        image[MAX_Y:MAX_Y + MAX_H, MAX_X:MAX_X + MAX_W] = speed
    return image


HUD = [Text('WAVE 1/1', (40, 30, 120, 30), .99), Text('TURN 4', (40, 70, 110, 30), .99),
       Text('MAX', (1634, 37, 62, 42), .99), Text('Win', (1662, 796, 38, 21), .99),
       Text('Rate', (1702, 796, 50, 21), .99), Text('Damage', (1662, 860, 90, 21), .99)]


def test_without_its_pictures_nothing_is_read(tmp_path):
    assert battle_chrome.read(tmp_path, _board()) is None
    assert battle_chrome.kind(None) is None


def test_the_board_cuts_both_pictures_and_then_reads_board_and_resolution(tmp_path, monkeypatch):
    from maalimbus.battle import battle_vision
    monkeypatch.setattr(battle_vision, 'battle_hud', lambda texts, size: {'turn': 4, 'wave': 1})
    written = own_capture.offer(tmp_path, HUD, _board(), scene='BATTLE_HUD')
    assert {row['path'] for row in written} == {battle_chrome.GEAR[0], battle_chrome.MAX[0]}
    assert all(row['page'] == 'battle board' for row in written)
    assert battle_chrome.kind(battle_chrome.read(tmp_path, _board())) == 'board'
    assert battle_chrome.kind(battle_chrome.read(tmp_path, _board(with_max=False))) == 'resolving'
    other = np.zeros((1080, 1920, 3), np.uint8)
    assert battle_chrome.kind(battle_chrome.read(tmp_path, other)) is None


def test_a_board_without_its_turn_cuts_nothing(tmp_path, monkeypatch):
    from maalimbus.battle import battle_vision
    monkeypatch.setattr(battle_vision, 'battle_hud', lambda texts, size: {'turn': None, 'wave': None})
    assert own_capture.offer(tmp_path, HUD, _board(), scene='BATTLE_HUD') == []


def test_a_speed_button_without_yellow_letters_is_not_kept(tmp_path, monkeypatch):
    from maalimbus.battle import battle_vision
    monkeypatch.setattr(battle_vision, 'battle_hud', lambda texts, size: {'turn': 4, 'wave': 1})
    written = own_capture.offer(tmp_path, HUD, _board(with_max=False), scene='BATTLE_HUD')
    assert [row['path'] for row in written] == [battle_chrome.GEAR[0]]


def test_the_pictures_never_block_a_task():
    """The battle keeps its text rules until they are cut, so nobody has to supply them."""
    groups = {'battle': dict(missing=[battle_chrome.GEAR[0], battle_chrome.MAX[0]])}
    assert own_capture.blocking(groups)['battle']['missing'] == []


@pytest.mark.parametrize('chrome,expected', [
    ({'gear': .99, 'max': .99}, 'board'), ({'gear': .99, 'max': .2}, 'resolving'),
    ({'gear': .54, 'max': .99}, None), ({'gear': None, 'max': None}, None)])
def test_kind_follows_the_measured_bar(chrome, expected):
    assert battle_chrome.kind(chrome) == expected
