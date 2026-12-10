"""Which reachable map node is an event, read from the coin badge (player, 2026-12-10).

The player's rule: the map should take events where it can. A fight node (normal,
elite or boss) hangs an orange coin badge about 70 px above its hexagon, with the
reward printed beside it; an event node (a large question mark) and the other
no-fight nodes carry none. Measured on 2026-12-10 frames of three themes (purple,
grey, red) at 1920x1080: every coin is a ring of radius 18-23 px on the orange mask,
found by a circle transform, and an elite's coin beside its box icon is found too.

A node in the top row hangs its coin under the resource bar, where it cannot be read:
that node is ``hidden``, neither preferred nor avoided. A row's position can be off by
up to ~65 px vertically, so a coin is assigned to a candidate when it lies within
80 px sideways and between 150 px above and 15 px below the candidate's point; the
next node's coin is 320 px further away.

The order is a score (``map_node`` in ``event-score.json``), highest first, ties in
the planner's own order. Nothing here claims a node is reachable: the click result
still decides.
"""
from __future__ import annotations

import cv2
import numpy as np

DEFAULT = dict(open=2, hidden=1, battle=0)
#: Above this line (at 1080 rows) the resource bar covers the coins of the top row.
HUD_BOTTOM = 95
#: Below this line the party portraits begin; nothing there is a node's coin.
PARTY_TOP = 900


def coin_badges(image):
    """``[(x, y, r)]`` of the orange coin rings on a MAP frame."""
    height, width = image.shape[:2]
    scale = width / 1920
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    mask = ((hsv[..., 0] >= 8) & (hsv[..., 0] <= 28) & (hsv[..., 1] > 140)
            & (hsv[..., 2] > 170)).astype(np.uint8) * 255
    circles = cv2.HoughCircles(cv2.GaussianBlur(mask, (5, 5), 0), cv2.HOUGH_GRADIENT, dp=1,
                               minDist=40 * scale, param1=100, param2=18,
                               minRadius=int(18 * scale), maxRadius=int(30 * scale))
    if circles is None:
        return []
    return [(int(x), int(y), int(r)) for x, y, r in circles[0]
            if HUD_BOTTOM * scale < y < PARTY_TOP * scale]


def point_of(row):
    if row.get('point'):
        return tuple(row['point'][:2])
    x, y, w, h = row['target']
    return (x + w // 2, y + h // 2)


def kind_of(point, coins, size):
    """``battle`` when a coin hangs over the node, ``hidden`` when it would be under
    the resource bar, else ``open`` (an event or another no-fight node)."""
    scale = size[0] / 1920
    x, y = point
    for cx, cy, _ in coins:
        if abs(cx - x) <= 80 * scale and -150 * scale <= cy - y <= 15 * scale:
            return 'battle'
    if y - 150 * scale < HUD_BOTTOM * scale:
        return 'hidden'
    return 'open'


def order(rows, image, weights=None):
    """``(rows, kinds)``: the rows by score, highest first, and each row's kind."""
    weights = dict(DEFAULT, **(weights or {}))
    size = (image.shape[1], image.shape[0])
    coins = coin_badges(image)
    kinds = [kind_of(point_of(row), coins, size) for row in rows]
    ranked = sorted(range(len(rows)), key=lambda i: -weights.get(kinds[i], 0))
    return [rows[i] for i in ranked], [kinds[i] for i in ranked]
