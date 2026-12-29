"""A dim page is still offered its nodes, and a loose read never outranks a proven one.

Measured 2026-10-25: the same page read 18 candidates at full size and **2** on the live
1280x720 frame, whose ornaments sit below the tuned cut (7 at grey>=60, 1 at >=90, 0 at
>=175).  The relaxed read runs only when nothing else found a node, and its candidates are
added after every proven kind, so they can never displace a gold badge, a cyan step, a
path node or the boss room.
"""
import pathlib

import cv2
import pytest

from maalimbus.mirror_map import map_vision
from maalimbus.mirror import runner

ROOT = pathlib.Path(__file__).resolve().parents[1]
DIM = ROOT / 'evidence/runtime/lattice-probe/zoomed2.png'


def _clicks(path):
    image = cv2.imread(str(path))
    if image is None:
        pytest.skip(f'no retained frame at {path}')
    return map_vision.map_clicks(image, template=runner.node_badge_template())


def test_a_dim_page_is_offered_its_ornaments():
    got = _clicks(DIM)
    assert len(got) >= 8, [c['kind'] for c in got]
    assert any(c['kind'] == 'relaxed_node' for c in got)


