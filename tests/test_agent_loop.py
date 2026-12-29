"""The `limbus_mirror_loop` action: what it reads, where it writes, what it reports.

The action drives `maalimbus.mirror.runner` from inside a Maa task, so these tests hand it the
same things the PI hands it -- a controller that only posts jobs, and a context whose
`run_task` is the pipeline -- and then read the run directory it leaves behind. The
pipeline is replayed from archived pages, so no device, no game, and no ADB is involved.
"""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from maalimbus.mirror.whole_source import whole_function

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'agent'))

import recognition
from recognition import (AgentTasker, Journal, LimbusRecognition, MirrorLoopAction,
                         loop_budget, loop_directory, loop_parameters, loop_store)
from maalimbus.mirror import runner

#: A real archived page: the run summary that only needs its claim clicked, and the page
#: the run reads back afterwards to see what that click did.
CLAIM_FRAME = ROOT / 'evidence/runtime/window-20261007-021150/frame-0001.json'
CLAIM_SUCCESSOR = ROOT / 'evidence/runtime/window-20261007-021150/frame-0002.json'


class FakeJob:
    """A Maa job that has already finished, the way a post is finished when it returns."""

    def __init__(self, done=True, succeeded=True):
        self.done = done
        self.succeeded = succeeded


class FakeController:
    """Only what the loop reaches for: input, the screenshot size, the screenshot target."""

    def __init__(self):
        self.clicks = []
        self.swipes = []
        self.long_side = None
        self.cached_image = None

    def set_screenshot_target_long_side(self, value):
        self.long_side = value

    def post_screencap(self):
        return FakeJob()

    def post_click(self, x, y):
        self.clicks.append((x, y))
        return FakeJob()

    def post_swipe(self, *args):
        self.swipes.append(args)
        return FakeJob()


class BrokenController(FakeController):
    """A controller that is gone by the time the run starts."""

    def set_screenshot_target_long_side(self, value):
        raise RuntimeError('the controller is gone')


class HangingController(FakeController):
    """A controller whose input job never finishes, so only the deadline can end the run."""

    def post_click(self, x, y):
        self.clicks.append((x, y))
        return FakeJob(done=False, succeeded=False)


class FakeContext:
    """The context a mirror loop needs: a controller, and `run_task` as the pipeline.

    The real observation nodes read the screen and journal one record; this replays an
    archived page through the same `events.jsonl` and frame files the runner reads, so a
    whole run can be driven offline from recorded evidence.
    """

    def __init__(self, directory, *, controller=None, frames=()):
        self.tasker = SimpleNamespace(controller=controller or FakeController())
        self.directory = Path(directory)
        self.frames = [Path(frame) for frame in frames]
        self.opened = []
        self.entries = []
        self.cleared = []

    def clear_hit_count(self, name):
        self.cleared.append(name)
        return True

    def run_task(self, entry, pipeline_override=None):
        self.entries.append(entry)
        observed = {'WindowMapObserve': 'map_observed',
                    'WindowBattleObserve': 'battle_observed'}
        if entry in observed:
            Journal(self.directory).record(observed[entry], **self.page())
        return SimpleNamespace(status=SimpleNamespace(succeeded=True))

    def page(self):
        """Copy the next archived page into the run directory as its newest frame.

        A fixture that runs out of scripted frames used to raise ``IndexError``,
        which the loop reported as ``mirror_loop_failed; list index out of range``
        -- a fixture shortage dressed up as a product failure.  Supplying the input
        is not the fixture's job to enforce: reuse the last frame and count the
        overshoot, so a test that genuinely iterates too often can assert on
        ``ran_past_frames`` instead of dying inside the harness.
        """
        if len(self.opened) >= len(self.frames):
            self.ran_past_frames = getattr(self, 'ran_past_frames', 0) + 1
            source = self.opened[-1] if self.opened else self.frames[-1]
        else:
            source = self.frames[len(self.opened)]
        self.opened.append(source)
        name = 'frame-%04d' % len(self.opened)
        for suffix in ('.json', '.png'):
            (self.directory / (name + suffix)).write_bytes(
                source.with_suffix(suffix).read_bytes())
        record = json.loads(source.read_text(encoding='utf-8'))
        return dict(record, frame=name, input_sent=False)


@pytest.fixture(autouse=True)
def clean_loop_environment(monkeypatch):
    """The loop is aimed through the environment; a stray setting must not reach a test."""
    for name in runner.settings().as_dict():
        monkeypatch.delenv('MAALIMBUS_LOOP_' + name.upper(), raising=False)
    monkeypatch.delenv('MAALIMBUS_LOOP_BUDGET', raising=False)
    monkeypatch.delenv('MAALIMBUS_RUN_DIR', raising=False)


def run_loop(tmp_path, params, *, frames=(CLAIM_FRAME, CLAIM_SUCCESSOR), controller=None):
    """Run one action over archived pages and hand back everything it left behind."""
    directory = tmp_path / 'run'
    # The node always aims the run at a directory; a test that left it out would let the
    # action write a stamp into the repository's own evidence tree.
    params = dict({'directory': str(directory)}, **params)
    context = FakeContext(directory, controller=controller or FakeController(), frames=frames)
    reader = LimbusRecognition('en', Journal(directory))
    action = MirrorLoopAction(reader)
    argv = SimpleNamespace(custom_action_param=json.dumps(params), node_name='MirrorLoop')
    returned = action.run(context, argv)
    return SimpleNamespace(context=context, directory=directory, recognition=reader,
                           action=action, returned=returned)


def read_result(directory):
    return json.loads((Path(directory) / 'agent-result.json').read_text(encoding='utf-8'))


def test_too_few_modules_for_the_payout_ends_the_task_without_failing_the_list(tmp_path, monkeypatch):
    import recognition
    endings = iter([dict(passed=False, reason='not_enough_enkephalin_modules_for_the_payout'),
                    dict(passed=False, reason='page_unreadable_after_waiting'),
                    dict(passed=True, reason='run_count_reached')])

    class Loop:
        def __init__(self, *args, **kwargs):
            pass

        def run(self, **kwargs):
            return dict(next(endings), steps=[], clicks_sent=0)

        def summary(self):
            return {}

        def __getattr__(self, name):
            # The action also configures the runner before it runs; none of that matters here.
            return lambda *args, **kwargs: None

    monkeypatch.setattr(runner, 'MirrorRunner', Loop)
    monkeypatch.setenv('MAALIMBUS_DATA_PATH', str(tmp_path / 'private'))

    def run_loop(place, params, frames=()):
        # No page is read: the loop is a stand-in, so no archived frame is reached.
        directory = place / 'run'
        context = FakeContext(directory, controller=FakeController(), frames=frames)
        argv = SimpleNamespace(custom_action_param=json.dumps(dict(params, directory=str(directory))),
                               node_name='MirrorLoop')
        returned = MirrorLoopAction(LimbusRecognition('en', Journal(directory))).run(context, argv)
        return SimpleNamespace(directory=directory, returned=returned)

    short = run_loop(tmp_path / 'a', dict(steps=1, run_store='', interval=0), frames=())
    assert short.returned is True and read_result(short.directory)['passed'] is False
    events = [json.loads(line)['event'] for line in (short.directory / 'events.jsonl').read_text(encoding='utf-8').splitlines()]
    assert 'mirror_task_ended_normally' in events
    other = run_loop(tmp_path / 'b', dict(steps=1, run_store='', interval=0), frames=())
    assert other.returned is False
    cleared = run_loop(tmp_path / 'c', dict(steps=1, run_store='', interval=0), frames=())
    assert cleared.returned is True
    assert recognition.ends_the_task(dict(passed=False, reason='mirror_loop_failed')) is False


def test_the_node_defaults_to_a_whole_run():
    settings, ignored = loop_parameters({})
    assert settings.steps == 400
    assert settings.run_store == 'config/user-run-ledger.json'
    assert settings.observe_only is False
    assert ignored == []


def test_a_node_parameter_wins_and_a_stranger_is_reported():
    settings, ignored = loop_parameters({'steps': 12, 'team': 2, 'typo': 1})
    assert (settings.steps, settings.team) == (12, 2)
    assert ignored == ['typo']


def test_the_environment_aims_a_run_without_editing_the_pipeline(monkeypatch):
    monkeypatch.setenv('MAALIMBUS_LOOP_STEPS', '7')
    monkeypatch.setenv('MAALIMBUS_LOOP_OBSERVE_ONLY', 'yes')
    monkeypatch.setenv('MAALIMBUS_LOOP_INTERVAL', '0.5')
    settings, _ = loop_parameters({})
    assert (settings.steps, settings.observe_only, settings.interval) == (7, True, 0.5)


def test_a_node_parameter_beats_the_environment(monkeypatch):
    monkeypatch.setenv('MAALIMBUS_LOOP_STEPS', '7')
    settings, _ = loop_parameters({'steps': 9})
    assert settings.steps == 9


def test_the_directory_follows_the_node_then_the_environment(tmp_path, monkeypatch):
    monkeypatch.setattr(recognition, 'ROOT', tmp_path)
    chosen = loop_directory({'directory': str(tmp_path / 'node')})
    assert chosen == tmp_path / 'node' and chosen.is_dir()
    monkeypatch.setenv('MAALIMBUS_RUN_DIR', 'evidence/runtime/marked')
    assert loop_directory({}) == tmp_path / 'evidence' / 'runtime' / 'marked'
    monkeypatch.delenv('MAALIMBUS_RUN_DIR')
    stamped = loop_directory({})
    assert stamped.parent == tmp_path / 'evidence' / 'runtime'
    assert stamped.name.startswith('pi-') and stamped.is_dir()


def test_saved_launch_graces_are_shared_with_the_gui(tmp_path, monkeypatch):
    import json
    monkeypatch.setenv('MAALIMBUS_DATA_PATH',str(tmp_path))
    (tmp_path/'user-launch.json').write_text(json.dumps({'graces':'2,4,5,7','grace_budget':100,'gift_keyword':'charge'}))
    settings,ignored=loop_parameters({})
    assert settings.graces=='2,4,5,7' and settings.grace_budget==100
    assert settings.gift_keyword=='charge' and not ignored
    settings,_=loop_parameters({'grace_budget':0})
    assert settings.grace_budget==0


def test_the_budget_is_bounded(monkeypatch):
    # One allowance per run asked for: a run measured 115 to 140 minutes, and the old
    # 90 minutes for the whole task cut a three-run task off inside its first run.
    assert loop_budget({}) == 10800.0
    assert loop_budget({}, 0) == 10800.0 and loop_budget({}, 1) == 10800.0
    assert loop_budget({}, 3) == 32400.0
    assert loop_budget({}, 50) == 43200.0                  # never more than twelve hours
    assert loop_budget({}, None) == 10800.0
    assert loop_budget({'budget': 0}) == 1.0
    assert loop_budget({'budget': 3}) == 3.0
    assert loop_budget({'budget': 3}, 3) == 3.0            # an explicit budget is taken as given
    monkeypatch.setenv('MAALIMBUS_LOOP_BUDGET', '12')
    assert loop_budget({}) == 12.0


def test_an_invalid_ledger_stops_before_input_and_is_not_overwritten(tmp_path):
    ledger = tmp_path / 'ledger.json'
    written = {'version': 1, 'team_slots': [3, 5], 'rotation': 9,
               'completed_runs': 2, 'active': None, 'receipts': []}
    ledger.write_text(json.dumps(written), encoding='utf-8')
    settings, _ = loop_parameters({'run_store': str(ledger)})
    with pytest.raises(ValueError, match='saved run ledger'):
        loop_store(settings, Journal(tmp_path))
    skipped, = runner.events(tmp_path, 'mirror_loop_store_rejected')
    assert 'rotation' in skipped['error']
    assert json.loads(ledger.read_text(encoding='utf-8')) == written


def test_a_ledger_decides_which_team_enters(tmp_path):
    ledger = tmp_path / 'ledger.json'
    ledger.write_text(json.dumps({'version': 1, 'team_slots': [3, 5], 'rotation': 1,
                                  'completed_runs': 0, 'active': None, 'receipts': []}),
                      encoding='utf-8')
    settings, _ = loop_parameters({'run_store': str(ledger), 'team': 5})
    store, run_id = loop_store(settings, Journal(tmp_path))
    assert store is not None and run_id
    assert settings.team == 5 and store.team_slot == 5


def test_the_budget_is_checked_between_steps(tmp_path, monkeypatch):
    """A step can block for minutes inside the recogniser; the loop must still honour
    the deadline it was given (live: 420 s budget, 610 s elapsed, one 423.8 s gap).

    This used to grep `MirrorRunner.run`'s source and finish with a vacuous
    ``or True``. It now walks the loop: the deadline branch has to be *taken* and
    the step must never run.
    """
    import time as _time
    from types import SimpleNamespace
    from maalimbus.mirror.runner import MirrorRunner
    clock = {'now': 0.0}
    monkeypatch.setattr(_time, 'monotonic', lambda: clock['now'])
    runner = MirrorRunner.__new__(MirrorRunner)
    runner.store = None  # __new__ skips __init__, which sets it
    runner.journal = None  # likewise; `run` has read it since 8fb28b62 (2026-11-19)
    runner.run_id = 'test-run'
    runner.artifacts = {'steps': [], 'flow_steps': [], 'clicks_sent': 0,
                        'verified_clear': False, 'flow': None}
    runner.deadline = 10.0
    runner.state = {'step': 0}
    runner._last_page = 'MAP'
    runner.settings = SimpleNamespace(observe_only=True, steps=5, interval=0)
    runner._start_stall_watch = lambda: None
    runner.summary = lambda: {'passed': False}
    ended = []
    runner._end_session = lambda reason, **kw: ended.append(reason)
    runner.step = lambda: (_ for _ in ()).throw(AssertionError('must not step'))
    clock['now'] = 11.0
    result = runner.run(steps=5, interval=0, round_limit=2)
    assert ended == ['loop_deadline_exceeded'], 'the overdue budget ended the run'
    assert result == {'passed': False}
    import inspect
    source = whole_function(MirrorRunner._walk)
    assert "loop_deadline_exceeded" in source
    assert "DEEP_STEP_SECONDS" in source
