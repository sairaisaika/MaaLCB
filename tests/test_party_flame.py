"""我方标记按灰度几何找：竖直细长高亮块 + 其下方有节点（D281）。

颜色不参与判定：主题包背景色变化不影响（m18524 的批评）。正例来自一次真实运行帧，
反例证明“没有节点框就没有我方”。
"""
import pathlib

import cv2
import pytest

from maalimbus.mirror_map import map_vision


def test_no_boxes_is_no_party():
    assert map_vision.party_from_flame(None, []) is None
    assert map_vision.party_from_flame(None, [[0, 0, 190, 190]]) is None


