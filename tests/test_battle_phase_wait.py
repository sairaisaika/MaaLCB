"""A battle animation is not an unknown page (D126).

The measured archive shows 9-17 consecutive unreadable reads right after `BATTLE_HUD`,
each costing one read plus one wait, while the game plays the fight and offers nothing to
click.  Polling that phase at the page's own pace spends reads for no information, so the
wait takes its interval from the page that came before it -- and says which wait it was.
"""
import json
from types import SimpleNamespace

from maalimbus.mirror import runner

UNKNOWN_PLAN = {'page': 'UNKNOWN', 'action': 'wait', 'target': None, 'node': None,
                'expect': (), 'reason': 'the_page_could_not_be_named', 'advance': False}


class _Journal:
    def __init__(self, directory):
        self.path = directory / 'events.jsonl'

    def record(self, event, **fields):
        row = {'event': event}
        row.update(fields)
        with self.path.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + '\n')


class _Observer:
    def __init__(self, scene='UNKNOWN', *, controls=()):
        self.scene = scene
        self.controls = list(controls)

    def record(self):
        return {'scene': self.scene, 'image_sha256': 'same', 'size': [1920, 1080],
                'ocr': self.controls}


def _waits(tmp_path, monkeypatch, *, before, controls=(), **settings):
    loop = runner.MirrorRunner(runner.FakeDevice(), settings={'rounds': 1, 'interval': 0,
                                                             **settings},
                               directory=tmp_path, journal=_Journal(tmp_path))
    loop.observer = _Observer(controls=controls)
    sleeps = []
    monkeypatch.setattr(runner, 'plan_step', lambda page, **kw: dict(UNKNOWN_PLAN))
    monkeypatch.setattr(runner, 'observe', lambda observer, deadline=None: observer.record())
    base = runner.time
    start = base.monotonic()
    elapsed = [0.0]
    def sleep(seconds):
        sleeps.append(seconds)
        elapsed[0] += seconds
    monkeypatch.setattr(runner, 'time', SimpleNamespace(
        monotonic=lambda: start + elapsed[0], sleep=sleep, time=base.time))
    loop.state['last_named_page'] = before
    loop.run(steps=1, interval=0, round_limit=1)
    rows = [json.loads(line) for line in (tmp_path / 'events.jsonl').read_text(
        encoding='utf-8').splitlines()]
    waits = [row for row in rows if row['event'] == 'window_unknown_wait']
    return waits, sleeps


def test_a_battle_phase_wait_uses_its_own_interval(tmp_path, monkeypatch):
    """D129 superseded the mechanism, not the rule.

    D126 gave an unreadable battle frame its own *unknown* wait.  D129 measured that the
    unknown budget was still polling the same animation 10-14 times because one frame
    carried a control word, so a battle frame now goes to the transition clock -- one
    poller, with the measured backoff.  The rule D126 wrote ("not at the page's pace")
    still has to hold: no unknown wait is spent, and the pause is the transition's.
    """
    waits, sleeps = _waits(tmp_path, monkeypatch, before='BATTLE_HUD',
                           battle_phase_interval=2.5, unknown_interval=1.5)
    assert not waits, 'a battle frame may not spend the unknown budget any more'
    rows = [json.loads(line) for line in (tmp_path / 'events.jsonl').read_text(
        encoding='utf-8').splitlines()]
    transitions = [row for row in rows if row['event'] == 'window_transition_wait']
    assert transitions, 'the frame was not waited on at all'
    assert transitions[0]['after'] == 'BATTLE_HUD'
    assert transitions[0]['interval_s'] <= runner.settings().interval


def test_an_unreadable_non_battle_page_keeps_the_page_interval(tmp_path, monkeypatch):
    # A control-bearing page that classification cannot name is different from an
    # empty first read, which satisfies looks_like_transition by design.
    controls = [dict(text='Cancel', box=[700, 760, 120, 34], score=.99)]
    waits, sleeps = _waits(tmp_path, monkeypatch, before='MAP',
                           controls=controls, battle_phase_interval=2.5, unknown_interval=1.5)
    assert waits[0]['interval_s'] == 1.5
    assert waits[0]['battle_phase'] is False
    assert 1.5 in sleeps and 2.5 not in sleeps, sleeps[:3]


def test_an_empty_first_frame_after_a_non_battle_page_uses_transition_wait(tmp_path, monkeypatch):
    waits, sleeps = _waits(tmp_path, monkeypatch, before='MAP',
                           battle_phase_interval=2.5, unknown_interval=1.5)
    rows = [json.loads(line) for line in (tmp_path / 'events.jsonl').read_text(
        encoding='utf-8').splitlines()]
    transitions = [row for row in rows if row['event'] == 'window_transition_wait']
    assert transitions
    assert transitions[0]['after'] == 'MAP'
    assert transitions[0]['battle'] is False
    assert transitions[0]['input_sent'] is False


def test_the_battle_phase_interval_is_a_bounded_setting():
    assert 1.0 <= runner.settings().battle_phase_interval <= 10.0
    for bad in (0, -1, 31):
        try:
            runner.settings({'battle_phase_interval': bad})
        except ValueError:
            continue
        raise AssertionError(f'{bad} was accepted')


class _FrameObserver(_Observer):
    def record(self):
        return dict(super().record(), frame='frame-0007')


def _finished_step(tmp_path, monkeypatch, *, before, controls=()):
    """One waiting step on an unreadable frame, past the transition clock; its `step_finished` row."""
    loop = runner.MirrorRunner(runner.FakeDevice(), settings={'rounds': 1, 'interval': 0},
                               directory=tmp_path, journal=_Journal(tmp_path))
    loop.observer = _FrameObserver(controls=controls)
    monkeypatch.setattr(runner, 'plan_step', lambda page, **kw: dict(UNKNOWN_PLAN))
    monkeypatch.setattr(runner, 'observe', lambda observer, deadline=None: observer.record())
    base = runner.time
    start = base.monotonic()
    elapsed = [0.0]
    monkeypatch.setattr(runner, 'time', SimpleNamespace(
        monotonic=lambda: start + elapsed[0],
        sleep=lambda seconds: elapsed.__setitem__(0, elapsed[0] + seconds), time=base.time))
    loop.state['last_named_page'] = before
    loop.state['transition_since'] = start - 1000.0        # the transition clock has run out
    loop.state['turn_wait_until'] = start + 120.0          # a submitted turn is playing
    loop.run(steps=1, interval=0, round_limit=1)
    rows = [json.loads(line) for line in (tmp_path / 'events.jsonl').read_text(
        encoding='utf-8').splitlines()]
    assert [row for row in rows if row['event'] == 'window_unknown_wait']
    return [row for row in rows if row['event'] == 'step_finished' and row['page'] == 'UNKNOWN'][0]


def test_an_animation_poll_past_the_transition_clock_is_declared_releasable(tmp_path, monkeypatch):
    # live pi-20261130-173854: 298 such waits in one Mirror run, none declared, so the
    # journal released none of their frames while the run went on.
    row = _finished_step(tmp_path, monkeypatch, before='BATTLE_HUD')
    assert row['waiting'] is True and row['dispatched'] is False
    assert row['capture_role'] == 'owner_diagnostic_poll' and row['capture_owner'] == 'battle_animation'


def test_an_unreadable_page_outside_a_battle_is_not_declared(tmp_path, monkeypatch):
    controls = [dict(text='Cancel', box=[700, 760, 120, 34], score=.99)]
    row = _finished_step(tmp_path, monkeypatch, before='MAP', controls=controls)
    assert row['waiting'] is True and row['capture_role'] is None and row['capture_owner'] is None


def _peeking(tmp_path, monkeypatch, looks, *, before='BATTLE_HUD'):
    """A loop waiting on a battle animation with the unrecorded look answering from `looks`."""
    loop = runner.MirrorRunner(runner.FakeDevice(), settings={'rounds': 1, 'interval': 0},
                               directory=tmp_path, journal=_Journal(tmp_path))
    loop.observer = _FrameObserver()
    reads, sleeps, asked = [], [], []
    monkeypatch.setattr(runner, 'plan_step', lambda page, **kw: dict(UNKNOWN_PLAN))
    monkeypatch.setattr(runner, 'observe', lambda observer, deadline=None: (reads.append(1), observer.record())[1])
    base = runner.time
    start = base.monotonic()
    elapsed = [0.0]

    def sleep(seconds):
        sleeps.append(round(seconds, 2))
        elapsed[0] += seconds
    monkeypatch.setattr(runner, 'time', SimpleNamespace(monotonic=lambda: start + elapsed[0], sleep=sleep, time=base.time))
    queue = list(looks)

    def look():
        asked.append(1)
        answer = queue.pop(0) if queue else 'UNKNOWN'
        if isinstance(answer, Exception):
            raise answer
        return answer
    loop.peek = look
    loop.state['last_named_page'] = before
    loop.state['transition_since'] = start - 1000.0
    loop.state['turn_wait_until'] = start + 120.0
    loop.run(steps=1, interval=0, round_limit=1)
    rows = [json.loads(line) for line in (tmp_path / 'events.jsonl').read_text(encoding='utf-8').splitlines()]
    return loop, rows, sleeps, reads, asked


def test_the_wait_ends_the_moment_a_look_names_the_board(tmp_path, monkeypatch):
    # live pi-20261201-112320: two stored reads every six seconds, and the board found
    # up to 4.8 s late on every turn. The looks store nothing and end the wait at once.
    loop, rows, sleeps, reads, asked = _peeking(tmp_path, monkeypatch, ['UNKNOWN', 'UNKNOWN', 'BATTLE_HUD'])
    first = [row for row in rows if row['event'] == 'battle_wait_peeked'][0]
    assert first['looks'] == 3 and first['named'] == 'BATTLE_HUD' and first['waited'] == 1.5
    assert sleeps[:3] == [0.5, 0.5, 0.5] and first['input_sent'] is False
    # One stored read a step: the immediate second read of an unreadable frame is not
    # taken while the look is there to do its work.
    steps = [row for row in rows if row['event'] == 'step_finished']
    assert len(reads) == len(steps)


def test_a_wait_nobody_names_lasts_its_six_seconds_and_then_reads(tmp_path, monkeypatch):
    loop, rows, sleeps, reads, asked = _peeking(tmp_path, monkeypatch, [])
    first = [row for row in rows if row['event'] == 'battle_wait_peeked'][0]
    assert first['named'] is None and first['looks'] == 12 and first['waited'] == runner.PEEK_WAIT_SECONDS
    assert [row for row in rows if row['event'] == 'window_unknown_wait']


def test_a_look_that_fails_ends_looking_and_the_wait_goes_on_as_before(tmp_path, monkeypatch):
    loop, rows, sleeps, reads, asked = _peeking(tmp_path, monkeypatch, ['UNKNOWN', RuntimeError('no picture')])
    assert loop.peek is None and len(asked) == 2
    assert [row['error'] for row in rows if row['event'] == 'wait_peek_unavailable'] == ['no picture']
    first = [row for row in rows if row['event'] == 'battle_wait_peeked'][0]
    assert first['waited'] == runner.PEEK_WAIT_SECONDS and first['named'] is None
    # From then on an unreadable battle frame is read twice again and waited out by the clock.
    assert len(reads) > len([row for row in rows if row['event'] == 'step_finished'])


def test_outside_a_battle_nothing_is_looked_at(tmp_path, monkeypatch):
    controls = [dict(text='Cancel', box=[700, 760, 120, 34], score=.99)]
    loop = runner.MirrorRunner(runner.FakeDevice(), settings={'rounds': 1, 'interval': 0},
                               directory=tmp_path, journal=_Journal(tmp_path))
    loop.observer = _FrameObserver(controls=controls)
    asked = []
    loop.peek = lambda: asked.append(1) or 'UNKNOWN'
    monkeypatch.setattr(runner, 'plan_step', lambda page, **kw: dict(UNKNOWN_PLAN))
    monkeypatch.setattr(runner, 'observe', lambda observer, deadline=None: observer.record())
    base = runner.time
    start = base.monotonic()
    elapsed = [0.0]
    monkeypatch.setattr(runner, 'time', SimpleNamespace(
        monotonic=lambda: start + elapsed[0],
        sleep=lambda seconds: elapsed.__setitem__(0, elapsed[0] + seconds), time=base.time))
    loop.state['last_named_page'] = 'MAP'
    loop.run(steps=1, interval=0, round_limit=1)
    assert asked == []
