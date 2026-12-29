"""An oversized state file is compacted and the run goes on; a crashed loop resumes.

Live 2026-12-10: a shop loop wrote 1465 copies of one accepted-unproven row into
``user-shop-<run>.json`` (9 MB). The next run stopped at once on
``Configuration/state exceeds 2 MiB`` and nothing cleaned the file or resumed the run.
"""
import ast
import copy
from pathlib import Path

import pytest

from maalimbus.common import storage
from maalimbus.common.storage import read_json, write_json
from maalimbus.mirror.whole_source import whole_file

ROOT = Path(__file__).resolve().parents[1]


def shop_record(copies, padding=0):
    row = dict(pending=dict(kind='purchase', name='Ornamental Horseshoe', price=154,
                            shelf=['x' * padding]),
               reason='shop_purchase_delta_unproven', scope='run')
    rows = [dict(copy.deepcopy(row), frame=f'frame-{n}.json') for n in range(copies)]
    return dict(version=1, scope='run', current_visit='3', bought=[dict(name='Keenbranch')],
                visits={'3': dict(accepted_unproven=rows)}, pending=None)


def test_an_oversized_file_of_repeated_log_rows_is_compacted_in_place_and_read(tmp_path):
    path = tmp_path / 'user-shop-run.json'
    write_json(path, shop_record(400, padding=2000))
    assert path.stat().st_size > 512 * 1024
    storage.HEALED.clear()
    data = read_json(path, limit=512 * 1024)
    rows = data['visits']['3']['accepted_unproven']
    assert len(rows) == 1 and rows[0]['repeats'] == 400
    assert rows[0]['last_frame'] == 'frame-399.json'
    assert data['bought'] == [dict(name='Keenbranch')]
    assert path.stat().st_size < 512 * 1024
    # Nothing is left behind for a player to find and delete.
    assert [p.name for p in tmp_path.iterdir()] == ['user-shop-run.json']
    assert storage.HEALED and storage.HEALED[-1]['bytes_after'] < 512 * 1024
    storage.HEALED.clear()


def test_rows_that_differ_in_more_than_the_frame_are_kept(tmp_path):
    record = shop_record(2)
    record['visits']['3']['accepted_unproven'][1]['pending']['name'] = 'Keenbranch'
    storage.compact_log_lists(record)
    assert len(record['visits']['3']['accepted_unproven']) == 2


def test_a_file_that_is_large_for_another_reason_is_still_refused_untouched(tmp_path):
    path = tmp_path / 'user-other.json'
    write_json(path, dict(bought=['y' * 2000 for _ in range(400)]))
    before = path.read_bytes()
    with pytest.raises(ValueError, match='exceeds'):
        read_json(path, limit=512 * 1024)
    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ['user-other.json']


def test_a_crashed_mirror_loop_is_resumed_a_bounded_number_of_times():
    source = whole_file(ROOT / 'agent' / 'recognition.py')
    tree = ast.parse(source)
    constants = {node.targets[0].id: node.value.value for node in tree.body
                 if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                 and isinstance(node.value, ast.Constant)}
    assert constants['LOOP_RESUMES'] == 2
    assert constants['RESUME_MARGIN'] > 0
    block = source[source.index('    def _go_on_after('):source.index("result.update(passed=False, reason='mirror_loop_failed'")]
    assert "journal.record('mirror_loop_error'" in block
    assert "journal.record('mirror_loop_resumed'" in block
    assert 'if (resumes < LOOP_RESUMES and time.monotonic() < deadline - RESUME_MARGIN' in block
    assert 'and not stop_requested()):' in block
    assert 'if self._go_on_after(game, error):' in block and 'continue' in block
    assert "journal.record('state_file_compacted'" in source
