"""Waits and repeated work that only cost time: gone, without moving a press closer to a read."""
import difflib
import json
from pathlib import Path

import numpy as np
import pytest

from maalimbus.device.native_gestures import INPUT_SETTLES_MS, pinch_node
from maalimbus.mirror import loop_limits, loop_settings, theme_vision
from maalimbus.mirror.game_input import point_override
from maalimbus.mirror.steps.gifts import GiftSteps
from maalimbus.mirror_map import map_node_geometry, map_vision

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('node', ['WindowMapObserve', 'WindowBattleObserve'])
def test_a_read_has_no_delay_of_the_frameworks_own(node):
    shipped = json.loads((ROOT / 'assets/resource/base/pipeline/mirror.json').read_text(encoding='utf-8'))[node]
    ours = loop_settings.PIPELINE[node]
    for row in (shipped, ours):
        assert (row['pre_delay'], row['post_delay']) == (0, 0)
    assert shipped == ours


def test_an_input_and_the_next_picture_stay_as_far_apart_as_before():
    # 150 ms of the input's own and 200 ms that used to stand in front of every read.
    assert INPUT_SETTLES_MS == 350
    for payload in (('click', 5, 5), ('swipe', 1, 1, 9, 9, 300), ('pinch', 960, 540, 300, .55, .9)):
        assert point_override('Entry', payload)['post_delay'] == 350
    assert pinch_node((960, 540), 300, .55, .9)['post_delay'] == 350
    assert loop_limits.READ_LEAD == .2


def test_the_theme_names_are_compared_once(tmp_path, monkeypatch):
    names = ['The Noon of Violet', 'The Noon of Violett', 'Yield My Flesh to Claim Their Bones']
    (tmp_path / 'theme-catalog.json').write_text(json.dumps(dict(
        version=1, reference_width=1280, reference_height=720, names=[dict(name=n) for n in names], glyphs={})),
        encoding='utf-8')
    first = theme_vision.ThemeCatalog(tmp_path)
    kept = dict(first.alias)
    first.alias.clear()
    first.merged.clear()

    def compared(*args):
        raise AssertionError('compared again')
    monkeypatch.setattr(difflib, 'SequenceMatcher', compared)
    second = theme_vision.ThemeCatalog(tmp_path)
    assert second.alias == kept and len(second.merged) == 1


def test_the_gift_pictures_are_read_once_per_loop(monkeypatch):
    from maalimbus.gifts import gift_vision
    built = []
    monkeypatch.setattr(gift_vision, 'GiftCatalog', lambda root: built.append(root) or object())
    loop = GiftSteps.__new__(GiftSteps)
    assert loop._gift_catalog() is loop._gift_catalog() and len(built) == 1


@pytest.mark.parametrize('kind', [np.uint8, np.int16, np.int64])
def test_the_channel_helpers_equal_the_reductions(kind):
    pixels = np.random.default_rng(3).integers(0, 256, (40, 60, 3)).astype(kind)
    for ours, theirs in ((map_vision.brightest_channel(pixels), pixels.max(axis=2)),
                         (map_vision.darkest_channel(pixels), pixels.min(axis=2))):
        assert ours.dtype == theirs.dtype and np.array_equal(ours, theirs)


def test_one_picture_is_measured_once_and_each_caller_gets_its_own_rows(monkeypatch):
    asked = []
    monkeypatch.setattr(map_node_geometry, 'connected_nodes',
                        lambda image, template=None: asked.append(1) or [dict(target=[1, 2, 3, 4])])
    image = np.zeros((20, 30, 3), np.uint8)
    first = map_node_geometry.connected_rooms(image)
    first[0]['node_kind'] = 'boss'
    assert map_node_geometry.connected_rooms(image.copy()) == [dict(target=[1, 2, 3, 4])] and len(asked) == 1
    image[0, 0] = 9
    map_node_geometry.connected_rooms(image)
    assert len(asked) == 2


def test_a_run_folder_that_does_not_exist_yet_has_no_picture(tmp_path):
    from maalimbus.mirror.frames import frame_file, latest_frame
    assert latest_frame(tmp_path / 'later')[0] is None
    assert frame_file(tmp_path / 'later') is None or not frame_file(tmp_path / 'later').exists()
