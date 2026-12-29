"""The run's Defeat summary is named and its one Confirm is pressed.

Live pi-20261129-005035: the team wiped on a stage whose retries were spent, the window
accepted the results as set, and the game then showed the run's Defeat summary ('Defeat'
in the top-right panel, three tips, a quote, one 'Confirm' in the corner). It was read as
the transient DEFEAT banner and waited out for sixteen frames until
page_unreadable_after_waiting. The rows below are frame-0856's.
"""
from maalimbus.mirror import runner
import json
from pathlib import Path

from maalimbus.screen.vision import Text, classify
from maalimbus.mirror.window import plan_step

SIZE = (1920, 1080)
ROWS = [
    ('Even when... the price of that devotion... was to be', (178, 851, 580, 26)),
    ('I... have followed the path of unerring order... and', (186, 790, 566, 27)),
    ('never veered off course..', (320, 821, 290, 28)),
    ("If a Staggered character's health falls below the next", (1082, 446, 644, 28)),
    ("Stagger Threshold, they'll take extra damage.", (1084, 480, 560, 36)),
    ('When an enemy runs out of Sanity and falls into Panic,', (1086, 647, 652, 28)),
    ('Defeat', (1514, 208, 248, 77)),
    ('Confirm', (1636, 827, 166, 54)),
]


def records(rows=ROWS):
    return [Text(text, box, .99) for text, box in rows]


def test_the_summary_is_its_own_page_and_its_confirm_is_the_plan():
    words = json.loads((Path(__file__).resolve().parents[1] / 'assets/resource/en/locale.json').read_text(encoding='utf-8'))
    assert classify(records(), words, SIZE) == 'DEFEAT_SUMMARY'
    # Without its Confirm the word alone is still the transient banner.
    assert classify(records([row for row in ROWS if row[0] != 'Confirm']), words, SIZE) == 'DEFEAT'
    controls = runner.controls_by_id(runner._load_registry(), SIZE)
    assert controls['defeat_summary.confirm_button'] == [1636, 827, 166, 54]
    plan = plan_step('DEFEAT_SUMMARY', controls=controls)
    assert plan['action'] == 'click' and plan['target'] == [1636, 827, 166, 54]
    assert plan['reason'] == 'the_wiped_run_is_accepted_and_the_stage_select_comes_back'
