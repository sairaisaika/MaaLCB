"""The board's speed selector: left alone on MAX, raised to MAX when it shows less."""

import json
from pathlib import Path
import types

import pytest

import maalimbus.mirror.window as window


def _record(caption, box=(1664, 57, 92, 30)):
    return [types.SimpleNamespace(text=caption, box=list(box), score=0.99)]


def test_a_closed_selector_on_max_needs_no_press():
    # live pi-20261201-203325: every battle began on a closed "MAX" and the press the
    # loop sent only opened the selector.
    from maalimbus.battle import battle_vision
    assert battle_vision.speed_control(_record('MAX'), (1920, 1080)) == dict(state='max', box=None)


def test_a_closed_selector_on_a_lower_speed_is_opened_and_its_max_is_pressed():
    from maalimbus.battle import battle_vision
    lower = battle_vision.speed_control(_record('MID'), (1920, 1080))
    assert lower['state'] == 'lower' and list(lower['box']) == [1664, 57, 92, 30]
    opened = (_record('MIN', (1500, 57, 70, 30)) + _record('MID', (1578, 57, 70, 30))
              + _record('MAX', (1656, 57, 76, 30)))
    assert battle_vision.speed_control(opened, (1920, 1080)) == dict(state='open', box=[1656, 57, 76, 30])


def test_a_board_without_the_caption_offers_no_speed_control():
    from maalimbus.battle import battle_vision
    assert battle_vision.speed_control(_record('TURN'), (1920, 1080)) is None


def test_a_caption_outside_its_band_is_not_the_speed_control():
    from maalimbus.battle import battle_vision
    assert battle_vision.speed_control(_record('MAX', (200, 700, 92, 30)), (1920, 1080)) is None


def test_the_speed_toggle_is_planned_before_any_assignment():
    plan = window.plan_step('BATTLE_HUD', controls={'battle.speed': [1664, 57, 92, 30]},
                            auto_assign={'win_rate': [1, 2, 3, 4]},
                            battle_assignment='win_rate')
    assert plan['reason'] == 'the_battles_speed_toggle_is_enabled_once_per_battle'
    assert plan['target'] == [1664, 57, 92, 30]
    assert plan['settle_rounds'] == 1


def test_without_the_control_the_board_still_assigns_and_submits():
    plan = window.plan_step('BATTLE_HUD', controls={},
                            auto_assign={'win_rate': [1, 2, 3, 4]},
                            battle_assignment='win_rate')
    assert plan['reason'] != 'the_battles_speed_toggle_is_enabled_once_per_battle'
