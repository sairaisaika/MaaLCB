"""Android touch battle: the auto-assign step is planned from the page itself.

These are offline contracts: no test here sends input. They pin the geometry to the
retained live battle frame so a live step can only click inside the game's own
`Win Rate` button, and they pin the pipeline node that performs that click.
"""
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from maalimbus.battle import battle_vision
from maalimbus.battle.battle_vision import (auto_assign_buttons, auto_assign_plan, battle_hud,
                                     begin_turn_plan, dial_control, start_button)
from maalimbus.screen.vision import Text
from maalimbus.mirror.window import plan_step

ROOT = Path(__file__).resolve().parents[1]


def test_battle_auto_assign_node_is_bounded_and_not_wired_to_the_map_read():
    nodes = json.loads((ROOT / 'assets/resource/base/pipeline/mirror.json').read_text(encoding='utf-8'))
    node = nodes['BattleAutoAssign']
    assert node['custom_recognition_param'] == {'scene': 'BATTLE_HUD', 'battle_mode': 'win_rate'}
    assert node['action'] == 'Click' and node['target'] is True
    assert node['max_hit'] == 1 and node['on_error'] == ['LimbusUnknown']
    assert node['next'] == ['BattleObserve']
    turn = nodes['BattleStartTurn']
    assert turn['custom_recognition_param'] == {'scene': 'BATTLE_HUD', 'battle_mode': 'start_turn'}
    assert turn['action'] == 'Click' and turn['target'] is True and turn['max_hit'] == 1
    assert turn['next'] == ['BattleObserve']
    observe = nodes['BattleObserve']
    assert observe['custom_action'] == 'limbus_battle_observe' and observe['max_hit'] == 1
    assert 'BattleAutoAssign' not in nodes['MapObserve']['next']
    assert 'BattleStartTurn' not in nodes['MapObserve']['next']
    run_native = (ROOT / 'tools/run_native.py').read_text(encoding='utf-8')
    assert "'limbus_battle_observe'" in run_native
    agent = (ROOT / 'agent/recognition.py').read_text(encoding='utf-8')
    assert "battle_mode')=='win_rate'" in agent
    assert "battle_mode')=='start_turn'" in agent


def test_the_turn_dial_is_read_by_colour_when_no_start_word_is_drawn():
    """Live: evidence/runtime/window-20261007-004730/frame-0326.png has no START token.

    Floor 3's board keeps the word too small under its own dial, so start_button found
    nothing, the driver re-assigned skills instead, and the fight stood still at turn
    6/25 through 140 clicks (build/window-run95.json, build/window-run96.json). The dial
    is the large warm blob at 1920 (1327,741,125,154) area 6646, left of the Win Rate
    button, so it is read by colour inside a band that excludes those buttons.
    """
    size = (1920, 1080)
    frame = np.zeros((1080, 1920, 3), np.uint8)
    cv2.circle(frame, (1389, 818), 60, (40, 120, 235), -1)
    # The Win Rate / Damage buttons are warm as well, but they sit outside the band and
    # are smaller than the dial, so neither may be mistaken for it.
    cv2.rectangle(frame, (1486, 796), (1590, 838), (40, 120, 235), -1)
    cv2.rectangle(frame, (1472, 863), (1548, 889), (40, 120, 235), -1)
    assert dial_control(frame) == (1329, 758, 121, 121)
    # With no START word either, the dial is what the turn is submitted with.
    assert start_button([], size, frame) == (1329, 758, 121, 121)
    # A readable START word still wins: the label's own warm control is read under it
    # (the synthetic Win Rate button above), never the colour fallback.
    label = [Text('START', (1518, 738, 60, 28), 1.0)]
    assert start_button(label, size, frame) == (1486, 796, 105, 43)
    # A small warm speck is not a control at all.
    speck = np.zeros((1080, 1920, 3), np.uint8)
    cv2.circle(speck, (1389, 818), 12, (40, 120, 235), -1)
    assert dial_control(speck) is None
    assert dial_control(np.zeros((1080, 1920, 3), np.uint8)) is None


def test_a_turn_that_did_not_move_is_answered_with_the_auto_assignment_first():
    """Live: pressing the dial on an unassigned turn changes nothing, so alternate.

    packaged-mirror-20261022-022144 reached floor 3 and then pressed the dial at
    [1340,800,86,79] repeatedly while TURN stayed 1, because a new turn starts with no
    skill assigned and the dial only submits an assigned turn (same board family as
    015843, where a pre-assignment tap moved only the animation). Whatever the run sent
    last on this page, the next plan must be the other one -- otherwise the page sits on
    one intent until the stall guard ends the run.
    """
    size = (1920, 1080)
    frame = np.zeros((1080, 1920, 3), np.uint8)
    cv2.circle(frame, (1389, 818), 60, (40, 120, 235), -1)
    dial = dial_control(frame)
    records = [Text('WAVE', (88, 37, 46, 32), 1.0), Text('1/1', (150, 37, 40, 32), 1.0),
               Text('TURN', (20, 97, 42, 22), 1.0), Text('6', (98, 95, 16, 26), 1.0),
               Text('Win', (1486, 796, 40, 20), 1.0), Text('Rate', (1492, 818, 44, 20), 1.0),
               Text('Damage', (1472, 863, 76, 26), 1.0)]
    buttons = auto_assign_buttons(records, size)
    first = plan_step('BATTLE_HUD', controls={}, start_box=dial, auto_assign=buttons,
                      battle_assignment='win_rate')
    assert first['reason'] == 'start_button_submits_the_assigned_turn'
    second = plan_step('BATTLE_HUD', controls={}, start_box=dial, auto_assign=buttons,
                       battle_assignment='win_rate', battle_previous='submit')
    assert second['reason'] == 'win_rate_is_the_proven_auto_assign_control'
    assert tuple(second['target']) == tuple(buttons['win_rate'])
    # After the assignment the dial is chosen again, never two assignments in a row.
    third = plan_step('BATTLE_HUD', controls={}, start_box=dial, auto_assign=buttons,
                      battle_assignment='win_rate', battle_previous='assign')
    assert third['reason'] == 'start_button_submits_the_assigned_turn'
