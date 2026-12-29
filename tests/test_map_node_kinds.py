"""The map takes the node without a coin badge first: events (player, 2026-12-10)."""
from pathlib import Path

import cv2
import numpy as np

from maalimbus.mirror import event_score
from maalimbus.mirror_map import map_node_kinds
from maalimbus.mirror.whole_source import whole_file

ROOT = Path(__file__).resolve().parents[1]


def frame_with_coin_over(*nodes):
    image = np.full((1080, 1920, 3), 25, np.uint8)
    for x, y in nodes:
        cv2.circle(image, (x, y - 69), 21, (0, 150, 255), 5)          # the coin ring
        cv2.line(image, (x - 10, y - 69), (x + 10, y - 69), (0, 150, 255), 3)
    return image


def row(x, y):
    return dict(target=[x - 95, y - 95, 190, 190], point=[x, y], step=384)


def test_a_coin_marks_a_fight_and_the_top_row_is_hidden():
    image = frame_with_coin_over((1087, 430))
    rows, kinds = map_node_kinds.order([row(1087, 430), row(1078, 120), row(1087, 750)], image)
    assert [r['point'] for r in rows] == [[1087, 750], [1078, 120], [1087, 430]]
    assert kinds == ['open', 'hidden', 'battle']


def test_a_candidate_read_off_its_node_still_finds_its_coin():
    # connected_nodes put the bottom node at its coin (681 for a node at 750).
    image = frame_with_coin_over((1087, 750))
    _, kinds = map_node_kinds.order([row(1087, 681)], image)
    assert kinds == ['battle']
    _, kinds = map_node_kinds.order([row(1087, 430)], image)
    assert kinds == ['open']


def test_the_weights_come_from_the_score_file_and_ties_keep_the_planner_order():
    weights = event_score.load_policy(ROOT / 'assets/resource/base')['map_node']
    assert weights['open'] > weights['hidden'] > weights['battle']
    image = frame_with_coin_over((1087, 430), (1087, 750))
    rows, _ = map_node_kinds.order([row(1087, 750), row(1087, 430)], image, weights)
    assert [r['point'] for r in rows] == [[1087, 750], [1087, 430]]


def test_the_runner_orders_the_candidates_by_node_kind():
    source = whole_file(ROOT / 'src/maalimbus/mirror/runner.py')
    assert 'alternatives,node_kinds=map_node_kinds.order(alternatives,image,weights)' in source
