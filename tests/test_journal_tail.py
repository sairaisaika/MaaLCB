"""`runner.events` reads what the journal gained and still answers what a full read would."""
import json
import sys
from pathlib import Path

import pytest

from maalimbus.mirror import frames, runner

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'agent'))
from recognition import Journal  # noqa: E402


def full_read(directory, name):
    """The answer by definition: every line of the file, parsed."""
    path = directory / 'events.jsonl'
    lines = path.read_text(encoding='utf-8').split('\n') if path.exists() else []
    return [row for row in map(json.loads, filter(str.strip, lines)) if row.get('event') == name]


def write(directory, *rows, mode='a', end='\n'):
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / 'events.jsonl').open(mode, encoding='utf-8') as file:
        file.write('\n'.join(json.dumps(row, ensure_ascii=False) for row in rows) + end)


def seen(number, event='map_observed', **more):
    return dict(event=event, frame='frame-%04d' % number, **more)


def test_rows_appended_between_two_questions_are_found(tmp_path):
    assert runner.events(tmp_path, 'map_observed') == []
    write(tmp_path, seen(1), seen(1, 'step_finished'), seen(2, pack='乐园'))
    assert [row['frame'] for row in runner.events(tmp_path, 'map_observed')] == ['frame-0001', 'frame-0002']
    write(tmp_path, seen(3, 'battle_observed'), seen(4))
    for name in ('map_observed', 'battle_observed', 'step_finished', 'never_written'):
        assert runner.events(tmp_path, name) == full_read(tmp_path, name), name


def test_only_the_appended_part_is_parsed(tmp_path, monkeypatch):
    write(tmp_path, *(seen(number) for number in range(1, 200)))
    runner.events(tmp_path, 'map_observed')
    parsed = []
    loads = json.loads
    monkeypatch.setattr(runner.json, 'loads', lambda text: parsed.append(text) or loads(text))
    assert len(runner.events(tmp_path, 'map_observed')) == 199 and parsed == []
    write(tmp_path, seen(200), seen(200, 'step_finished'))
    assert len(runner.events(tmp_path, 'map_observed')) == 200 and len(parsed) == 1


def test_a_line_still_being_written_waits_for_its_end(tmp_path):
    write(tmp_path, seen(1))
    line = json.dumps(seen(2))
    with (tmp_path / 'events.jsonl').open('a', encoding='utf-8') as file:
        file.write(line[:20])
    assert len(runner.events(tmp_path, 'map_observed')) == 1
    with (tmp_path / 'events.jsonl').open('a', encoding='utf-8') as file:
        file.write(line[20:] + '\n')
    assert runner.events(tmp_path, 'map_observed')[-1] == seen(2)


def test_a_cut_or_replaced_journal_is_read_again(tmp_path):
    write(tmp_path, *(seen(number) for number in range(1, 9)))
    assert len(runner.events(tmp_path, 'map_observed')) == 8
    write(tmp_path, seen(50), mode='w')                                        # shorter
    assert runner.events(tmp_path, 'map_observed') == [seen(50)]
    write(tmp_path, *(seen(number) for number in range(60, 90)), mode='w')     # longer
    assert runner.events(tmp_path, 'map_observed') == full_read(tmp_path, 'map_observed')
    (tmp_path / 'events.jsonl').unlink()
    assert runner.events(tmp_path, 'map_observed') == []


def test_two_folders_do_not_mix(tmp_path):
    first, second = tmp_path / 'a', tmp_path / 'b'
    write(first, seen(1))
    write(second, seen(7), seen(8))
    for _ in range(2):
        assert runner.events(first, 'map_observed') == [seen(1)]
        assert runner.events(second, 'map_observed') == [seen(7), seen(8)]
        write(first, seen(1, 'step_finished'))


def test_a_caller_may_change_the_list_it_was_given(tmp_path):
    write(tmp_path, seen(1), seen(2))
    runner.events(tmp_path, 'map_observed').clear()
    assert len(runner.events(tmp_path, 'map_observed')) == 2


def test_a_row_written_by_the_journal_itself_needs_no_second_look_at_the_file(tmp_path, monkeypatch):
    """Opening a file that was just written waits for the virus scanner, every time."""
    journal = Journal(tmp_path)
    journal.record('map_observed', frame='frame-0001')
    assert len(runner.events(tmp_path, 'map_observed')) == 1
    opened = []
    real = runner._JournalTail._catch_up
    monkeypatch.setattr(runner._JournalTail, '_catch_up', lambda tail: opened.append(1) or real(tail))
    for number in range(2, 6):
        journal.record('map_observed', frame='frame-%04d' % number, pack='乐园')
        journal.record('step_finished')
        assert runner.events(tmp_path, 'map_observed') == full_read(tmp_path, 'map_observed')
    assert opened == []


def test_a_row_from_somewhere_else_is_not_missed_between_two_of_the_journal(tmp_path):
    journal = Journal(tmp_path)
    journal.record('map_observed', frame='frame-0001')
    runner.events(tmp_path, 'map_observed')
    write(tmp_path, seen(2))
    journal.record('map_observed', frame='frame-0003')
    assert [row['frame'] for row in runner.events(tmp_path, 'map_observed')] == [
        'frame-0001', 'frame-0002', 'frame-0003']


def test_a_row_of_another_thread_behind_this_one_is_not_lost(tmp_path):
    path = tmp_path / 'events.jsonl'
    path.write_bytes(b'')
    tail = frames._JournalTail(path)
    assert tail.read('seen') == []
    rows = [json.dumps(dict(event='seen', n=n)) for n in (1, 2)]
    size = len(rows[0]) + 1
    path.write_bytes(('\n'.join(rows) + '\n').encode())
    tail.appended(size, 2 * size, rows[1])       # handed over first: refused, it is not next
    tail.appended(0, size, rows[0])
    assert [row['n'] for row in tail.read('seen')] == [1, 2]


def test_a_broken_line_is_reported_every_time(tmp_path):
    path = tmp_path / 'events.jsonl'
    path.write_text('{"event": "seen", broken\n{"event": "seen", "n": 2}\n', encoding='utf-8')
    tail = frames._JournalTail(path)
    for _ in range(2):
        with pytest.raises(ValueError):
            tail.read('seen')


def test_the_newest_picture_is_the_highest_number_after_9999(tmp_path):
    for number in (9998, 9999, 10000, 10001):
        (tmp_path / f'frame-{number}.json').write_text(json.dumps(dict(image_sha256=str(number), size=[number, 1])))
    assert frames.frame_file(tmp_path).name == 'frame-10001.json' and frames.frame_sha(tmp_path) == '10001'
    assert frames.frame_details(tmp_path)['size'] == [10001, 1]
