"""A pressed Stop ends the task at once and is not reported as a failure.

2026-11-30, live pi-20261130-173854: Stop was pressed right after a Mirror run had
claimed its payout. The loop ended on the_page_read_did_not_come_back_inside_its_window
(a pressed Stop makes every page read come back empty), the log said "已停止" as for a
failure, and the end-of-task tidy then held the task list for about four minutes, during
which Stop did nothing. The user saw a finished run "fail" and not stop.
"""
import json
import sys
import threading
import time
from pathlib import Path

from maalimbus.evidence import capture_retention as retention
from maalimbus.common import workspace
from test_capture_settle import project
import pytest


@pytest.fixture(autouse=True)
def _developer_mode_on(monkeypatch):
    """These tests describe the developer-mode tidy; the default (off) is tested in
    test_developer_mode.py."""
    from maalimbus.evidence import capture_retention as _retention
    monkeypatch.setattr(_retention, 'developer_mode', lambda application_root: True)


def agent_module():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'agent'))
    import recognition
    return recognition


class Tasker:
    def __init__(self, stopping):
        self.stopping = stopping


def test_a_stop_before_the_tidy_moves_nothing(tmp_path, monkeypatch):
    root, folder, line = project(tmp_path, monkeypatch, over=50_000)
    summary = retention.settle(root, folder, headroom=10_000, stop=lambda: True)
    assert summary['skipped'] == 'stop_requested' and summary['interrupted'] and summary['moved'] == 0
    assert all((folder / f'frame-{n:04}.png').exists() for n in (2, 5, 6))


def test_a_stop_while_the_plan_is_still_working_returns_within_a_second(tmp_path, monkeypatch):
    root, folder, line = project(tmp_path, monkeypatch, over=50_000)
    release = threading.Event()
    real = retention._plan

    def slow_plan(*args, **kwargs):
        release.wait(10)
        return real(*args, **kwargs)
    monkeypatch.setattr(retention, '_plan', slow_plan)
    asked = []

    def stop():
        asked.append(time.monotonic())
        return len(asked) >= 2          # not at the door, then pressed while the plan works
    began = time.monotonic()
    summary = retention.settle(root, folder, headroom=10_000, stop=stop)
    release.set()
    assert time.monotonic() - began < 3
    assert summary['skipped'] == 'stop_requested' and summary['moved'] == 0
    assert all((folder / f'frame-{n:04}.png').exists() for n in (2, 5, 6))


def test_a_stop_during_the_move_ends_after_the_frame_in_hand(tmp_path, monkeypatch):
    root, folder, line = project(tmp_path, monkeypatch, over=50_000)
    real = retention.retire_capture
    state = dict(moved=0)

    def counting(*args, **kwargs):
        state['moved'] += 1
        return real(*args, **kwargs)
    monkeypatch.setattr(retention, 'retire_capture', counting)
    summary = retention.settle(root, folder, headroom=10_000, stop=lambda: state['moved'] >= 1)
    assert summary['moved'] == 1 and summary['left'] == 2 and summary['interrupted']
    # What was not reached keeps its written intent and is finished by the next pass.
    again = retention.settle(root, folder, headroom=10_000)
    assert again['moved'] == 2


def test_without_a_stop_the_tidy_is_what_it_was(tmp_path, monkeypatch):
    root, folder, line = project(tmp_path, monkeypatch, over=50_000)
    summary = retention.settle(root, folder, headroom=10_000, stop=lambda: False)
    assert summary['moved'] == 3 and 'interrupted' not in summary


def test_the_task_end_skips_the_tidy_and_says_who_ended_it(tmp_path, monkeypatch, capsys):
    recognition = agent_module()
    root, folder, line = project(tmp_path, monkeypatch, over=50_000)
    monkeypatch.setattr(recognition, 'ROOT', root)
    monkeypatch.setattr(recognition, 'record_history', lambda directory, task, storage=None: dict(storage=storage))
    monkeypatch.setitem(recognition._STOP, 'tasker', Tasker(True))
    assert recognition.stop_requested()
    assert recognition.finish_task(folder, 'mirror_loop') == dict(storage=None)
    said = capsys.readouterr().out
    assert '已按停止请求结束本任务' in said and '正在整理' not in said
    assert all((folder / f'frame-{n:04}.png').exists() for n in (2, 5, 6))
    with workspace.live_writes():       # as the task itself runs (MainTaskAction.run)
        path = recognition.write_loop_result(folder, dict(
            passed=False, reason='the_page_read_did_not_come_back_inside_its_window', clicks_sent=3))
    saved = json.loads(Path(path).read_text(encoding='utf-8'))
    assert saved['stopped_on_request'] is True
    assert saved['reason'] == 'the_page_read_did_not_come_back_inside_its_window'
    said = capsys.readouterr().out
    assert '已停下：按你的停止请求结束，不是出错。' in said


def test_without_a_pressed_stop_nothing_changes(tmp_path, monkeypatch, capsys):
    recognition = agent_module()
    root, folder, line = project(tmp_path, monkeypatch, over=50_000)
    monkeypatch.setattr(recognition, 'ROOT', root)
    for tasker in (None, Tasker(False), object()):
        monkeypatch.setitem(recognition._STOP, 'tasker', tasker)
        assert not recognition.stop_requested()
    with workspace.live_writes():
        path = recognition.write_loop_result(folder, dict(passed=False, reason='window_no_progress', clicks_sent=1))
    assert 'stopped_on_request' not in json.loads(Path(path).read_text(encoding='utf-8'))
    assert '没有完成：' in capsys.readouterr().out


def test_a_stop_after_the_plan_deletes_no_archived_run(tmp_path, monkeypatch):
    from maalimbus.evidence import capture_retention
    answers = iter([False])
    root = tmp_path / 'project'
    run = root / 'evidence/runtime/pi-1'
    run.mkdir(parents=True)
    monkeypatch.setattr(capture_retention, 'trim_archive', lambda *a, **k: pytest.fail('deleted after Stop'))
    summary = capture_retention.settle(root, run, stop=lambda: next(answers, True))
    assert summary['interrupted']
