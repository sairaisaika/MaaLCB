"""Developer mode: off by default, nothing kept for diagnosis; on, kept within a limit.

The player, 2026-12-10: a player does not know what to delete and will not ask an AI to
find out, so the program keeps nothing for troubleshooting unless a developer turns that
on, and even then not without limit; turning it off cleans what it kept.
"""
import json
import os
import time
from pathlib import Path

from maalimbus.evidence import capture_retention as cr, log_retention
from maalimbus.common import workspace

ROOT = Path(__file__).resolve().parents[1]


def setting(root, **values):
    (root / 'config').mkdir(exist_ok=True)
    (root / 'config/mxu-MaaLimbus.json').write_text(
        json.dumps({'globalOptionValues': values}), encoding='utf-8')


def developer(root, on, **more):
    setting(root, developer_mode={'type': 'switch', 'value': on}, **more)


def archived_runs(archive, count):
    folders = []
    for index in range(count):
        folder = archive / 'evidence/runtime' / f'pi-{index:02d}'
        folder.mkdir(parents=True)
        frame = folder / 'frame-0001.png'
        frame.write_bytes(b'x' * 1000)
        stamp = time.time() - 3600 * (count - index)
        os.utime(frame, (stamp, stamp))
        folders.append(folder)
    return folders


def test_developer_mode_is_off_unless_ticked(tmp_path):
    assert not cr.developer_mode(tmp_path)
    setting(tmp_path)
    assert not cr.developer_mode(tmp_path)
    developer(tmp_path, True)
    assert cr.developer_mode(tmp_path)


def test_off_the_archive_keeps_nothing_and_the_storage_choices_do_not_apply(tmp_path):
    developer(tmp_path, False, evidence_archive_keep={'type': 'select', 'caseName': 'keep'})
    assert cr.archive_policy(tmp_path) == cr.LEAN_ARCHIVE
    assert cr.archive_keep_runs(tmp_path) == 0
    assert cr.settle_line(tmp_path) == cr.LEAN_LINE < workspace.BUDGET_BYTES
    assert cr.eager(tmp_path)
    assert log_retention.days(tmp_path) == log_retention.LEAN_DAYS


def test_on_keep_all_is_capped_and_the_newest_runs_stay(tmp_path):
    developer(tmp_path, True, evidence_archive_keep={'type': 'select', 'caseName': 'keep'})
    assert cr.archive_policy(tmp_path) == cr.DEVELOPER_ARCHIVE_CAP
    assert cr.archive_keep_runs(tmp_path) == cr.ARCHIVE_KEEP_RUNS
    assert cr.settle_line(tmp_path) == workspace.BUDGET_BYTES
    assert log_retention.days(tmp_path) == log_retention.DAYS


def test_off_the_archive_is_emptied_on_the_next_trim(tmp_path):
    archive = tmp_path / 'project-evidence-archive'
    archived_runs(archive, 3)
    developer(tmp_path, False)
    deleted, _ = cr.trim_archive(archive, *cr.archive_policy(tmp_path),
                                 keep_runs=cr.archive_keep_runs(tmp_path))
    assert deleted == 3
    assert not list(archive.rglob('frame-*.png'))


def test_on_the_two_newest_archived_runs_stay(tmp_path):
    archive = tmp_path / 'project-evidence-archive'
    folders = archived_runs(archive, 4)
    developer(tmp_path, True)
    cr.trim_archive(archive, 0, 0, keep_runs=cr.archive_keep_runs(tmp_path))
    assert [f.exists() for f in folders] == [False, False, True, True]


def test_turning_it_off_makes_the_log_tidy_due_at_once(tmp_path):
    root = tmp_path / 'project'
    (root / 'evidence/runtime').mkdir(parents=True)
    stamp = log_retention._stamp(root)
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text('2026-12-10T00:00:00Z developer', encoding='utf-8')
    developer(root, True)
    assert not log_retention.due(root)
    developer(root, False)
    assert log_retention.due(root)


def test_the_switch_is_first_in_the_storage_settings_and_off_by_default():
    data = json.loads((ROOT / 'assets/interface.json').read_text(encoding='utf-8'))
    storage = next(s for s in data['setting'] if s['name'] == 'storage')
    assert storage['option'][0] == 'developer_mode'
    option = data['option']['developer_mode']
    assert option['type'] == 'switch' and option['default_case'] == 'No'
    assert 'developer_mode' in data['global_option']
    for language in ('zh_cn', 'en_us', 'ja_jp'):
        labels = json.loads((ROOT / f'assets/i18n/{language}.json').read_text(encoding='utf-8'))
        assert labels['developer_mode'] and '30' in labels['developer_mode_description']
