"""A battle whose frames stay unreadable is a stop with a name (2026-10-25).

Measured on `packaged-mirror-20261025-013933`: 40 transition waits, every one after
`BATTLE_HUD`, 36 of them followed by another unreadable frame and 42 of 71 battle frames
carrying no turn badge -- ~144 s of a 300 s budget spent waiting for a picture that never
resolved.  The clock is the answer; the counter-examples are a page that resolves in time
and a non-battle page, which keeps D163's own clock.

D216 adds the second counter-example: a battle is not a page name, it is a screen that
prints its own captions.  Measured on `packaged-mirror-20261025-015256`, the screen had
stopped being a battle while the name still said `BATTLE_HUD`, and the clock counted
twelve rounds of a page that could no longer answer.
"""

import json

import maalimbus.mirror.runner as runner


def test_the_ending_has_a_name_and_a_kind():
    import maalimbus.screen.pages as pages
    assert runner.BATTLE_UNREADABLE == 'the_battle_stayed_unreadable'
    assert pages.kind_of(reason=runner.BATTLE_UNREADABLE) == 'unreadable_text'
    assert pages.STOP_KINDS[runner.BATTLE_UNREADABLE] == 'unreadable_text'


def test_the_clock_is_far_below_a_run_budget():
    settings = runner.settings()
    limit = float(getattr(settings, 'battle_unreadable_seconds', 30.0))
    assert 5.0 <= limit <= 60.0


def test_a_named_battle_page_clears_nothing_by_itself():
    state = runner._fresh_state(runner.settings())
    assert 'battle_unknown_since' not in state


class _Journal:
    """One row per line, which is the shape the audits read."""

    def __init__(self, path):
        self.path = path

    def record(self, event, **fields):
        row = {'event': event}
        row.update(fields)
        with self.path.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(row) + '\n')


class _Pages:
    """A battle first, then a screen that is not one."""

    def __init__(self, directory):
        self.directory = directory
        self.reads = 0

    def observe(self, deadline=None):
        self.reads += 1
        if self.reads == 1:
            return {'scene': 'BATTLE_HUD', 'image_sha256': 'battle',
                    'size': [1920, 1080],
                    'ocr': [{'text': 'MAX', 'box': [1650, 50, 40, 20], 'score': 0.99},
                            {'text': 'Win', 'box': [1600, 800, 40, 20], 'score': 0.99},
                            {'text': 'Rate', 'box': [1600, 812, 40, 20], 'score': 0.99}],
                    'frame': None}
        return {'scene': 'UNKNOWN', 'image_sha256': 'sha-%d' % self.reads,
                'size': [1920, 1080],
                'ocr': [{'text': 'a fragment', 'box': [10, 10, 40, 20], 'score': 0.6}],
                'frame': None}


def test_a_frame_without_the_board_captions_is_not_a_battle(tmp_path, monkeypatch):
    # 这条用例原本跑 175 s：循环里的 0.5 s settle 等待与看门狗休眠都是真实时间。
    # 把 sleep 变成 no-op，测的仍是「不可读的战斗帧会被命名」这一行为。
    monkeypatch.setattr(runner.time, 'sleep', lambda *a, **k: None)
    events = tmp_path / 'events.jsonl'
    loop = runner.MirrorRunner(runner.FakeDevice(),
                               settings={'rounds': 1, 'interval': 0,
                                         'battle_unreadable_seconds': 0.01},
                               directory=tmp_path, journal=_Journal(events))
    loop.observer = _Pages(tmp_path)
    loop.run(steps=3, interval=0, round_limit=9)
    rows = [json.loads(line) for line in
            events.read_text(encoding='utf-8').splitlines() if line.strip()]
    # 事件在后续轮次改名为 battle_frame_unreadable（runner.note 的调用点）；断言跟着实现走。
    assert any(row['event'] == 'battle_frame_unreadable' for row in rows)
    assert not [row for row in rows if row.get('reason') == runner.BATTLE_UNREADABLE]


class _Board:
    """A battle, then a board whose captions the OCR keeps half-losing."""

    def __init__(self, directory, moving):
        self.directory = directory
        self.moving = moving
        self.reads = 0

    def observe(self, deadline=None):
        self.reads += 1
        if self.reads == 1:
            return _Pages(None).observe()
        sha = 'board-%d' % self.reads if self.moving else 'board-still'
        return {'scene': 'UNKNOWN', 'image_sha256': sha, 'size': [1920, 1080],
                'ocr': [{'text': 'MAX', 'box': [1634, 37, 62, 42], 'score': 0.99},
                        {'text': 'Win', 'box': [1662, 796, 38, 21], 'score': 0.99}],
                'frame': None}


def _board_rows(tmp_path, monkeypatch, moving):
    monkeypatch.setattr(runner.time, 'sleep', lambda *a, **k: None)
    clock = iter(range(10**6))
    monkeypatch.setattr(runner.time, 'monotonic', lambda: float(next(clock)))
    events = tmp_path / 'events.jsonl'
    loop = runner.MirrorRunner(runner.FakeDevice(),
                               settings={'rounds': 1, 'interval': 0,
                                         'battle_unreadable_seconds': 30.0},
                               directory=tmp_path, journal=_Journal(events))
    loop.observer = _Board(tmp_path, moving)
    loop.run(steps=3, interval=0, round_limit=400)
    return [json.loads(line) for line in events.read_text(encoding='utf-8').splitlines() if line.strip()]


def test_a_board_whose_picture_keeps_changing_earns_bounded_extra_windows(tmp_path, monkeypatch):
    """Wiki 9.3.18: live pi-20261210-200329 ended a moving turn-4 board after 31.5 s."""
    rows = _board_rows(tmp_path, monkeypatch, moving=True)
    windows = [row for row in rows if row['event'] == 'battle_board_still_moving']
    assert 1 <= len(windows) <= runner.BOARD_EXTENSIONS


def test_a_still_board_still_ends_on_the_base_clock(tmp_path, monkeypatch):
    rows = _board_rows(tmp_path, monkeypatch, moving=False)
    assert not [row for row in rows if row['event'] == 'battle_board_still_moving']
    assert [row for row in rows if row.get('reason') == runner.BATTLE_UNREADABLE]


class _ChromeBoard(_Board):
    """An unreadable fight whose fixed buttons say it is a battle (wiki 9.3.18)."""

    chrome = {'gear': .99, 'max': .2}  # gear without MAX: the fight is resolving

    def observe(self, deadline=None):
        record = super().observe(deadline)
        if self.reads > 1:
            record['chrome'] = dict(self.chrome)
        return record


class _UnreadBoard(_ChromeBoard):
    chrome = {'gear': .99, 'max': .99}  # gear and MAX: the planning board itself


def test_an_unread_board_is_read_three_more_times_then_stops(tmp_path, monkeypatch):
    """The user's rule (2026-12-10): TURN does not move; three re-reads, then a failure."""
    monkeypatch.setattr(runner.time, 'sleep', lambda *a, **k: None)
    events = tmp_path / 'events.jsonl'
    loop = runner.MirrorRunner(runner.FakeDevice(),
                               settings={'rounds': 1, 'interval': 0,
                                         'battle_unreadable_seconds': 30.0},
                               directory=tmp_path, journal=_Journal(events))
    loop.observer = _UnreadBoard(tmp_path, moving=True)
    loop.run(steps=3, interval=0, round_limit=200)
    rows = [json.loads(line) for line in events.read_text(encoding='utf-8').splitlines() if line.strip()]
    ended = [row for row in rows if row['event'] == 'battle_stayed_unreadable']
    assert ended and ended[0]['reads'] == runner.TURN_REREADS + 1
    assert not [row for row in rows if row['event'] == 'battle_held_by_its_buttons']


def test_the_battle_buttons_hold_the_clock_but_not_forever(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.time, 'sleep', lambda *a, **k: None)
    clock = iter(range(10**6))
    monkeypatch.setattr(runner.time, 'monotonic', lambda: float(next(clock)))
    events = tmp_path / 'events.jsonl'
    loop = runner.MirrorRunner(runner.FakeDevice(),
                               settings={'rounds': 1, 'interval': 0,
                                         'battle_unreadable_seconds': 30.0},
                               directory=tmp_path, journal=_Journal(events))
    loop.observer = _ChromeBoard(tmp_path, moving=True)
    loop.run(steps=3, interval=0, round_limit=4000)
    rows = [json.loads(line) for line in events.read_text(encoding='utf-8').splitlines() if line.strip()]
    held = [row for row in rows if row['event'] == 'battle_held_by_its_buttons']
    ended = [row for row in rows if row['event'] == 'battle_stayed_unreadable']
    assert len(held) == 1 and held[0]['chrome'] == 'resolving'
    assert ended, 'the hold is bounded'
    started = held[0]['ts'] if 'ts' in held[0] else None
    assert ended[0]['waited'] >= 30
    # Nothing ended the fight before the hold ran out: no window was spent early.
    assert not [row for row in rows if row['event'] == 'battle_stayed_unreadable'
                and row is not ended[0]]


SPOTS = {'assign': [1662, 796, 90, 21], 'start': [1700, 900, 86, 79]}


def test_an_unread_board_is_pressed_at_the_fights_remembered_spots(tmp_path, monkeypatch):
    """The user's rule (2026-12-10): what counts is whether the press moves the fight on.

    A board that stays unread is pressed at the spots this fight's read board had,
    BOARD_PRESSES times at most, and the run stops only after that.
    """
    from maalimbus.battle.battle_chrome import BOARD_PRESSES
    monkeypatch.setattr(runner.time, 'sleep', lambda *a, **k: None)
    events = tmp_path / 'events.jsonl'
    device = runner.FakeDevice()
    loop = runner.MirrorRunner(device, settings={'rounds': 1, 'interval': 0,
                                                 'battle_unreadable_seconds': 30.0},
                               directory=tmp_path, journal=_Journal(events))
    loop.state['battle_spots'] = dict(SPOTS)
    loop.observer = _UnreadBoard(tmp_path, moving=True)
    loop.run(steps=3, interval=0, round_limit=200)
    rows = [json.loads(line) for line in events.read_text(encoding='utf-8').splitlines() if line.strip()]
    pressed = [row for row in rows if row['event'] == 'battle_pressed_at_remembered_spots']
    assert [row['attempt'] for row in pressed] == list(range(1, BOARD_PRESSES + 1))
    assert pressed[0]['points'] == [[1707, 806], [1743, 939]]
    assert [row for row in rows if row['event'] == 'battle_stayed_unreadable']


def test_spots_are_kept_per_fight():
    from maalimbus.battle import battle_chrome
    spots = {}
    battle_chrome.remember(spots, {'reason': 'win_rate_is_the_proven_auto_assign_control',
                                   'target': (1662, 796, 90, 21)})
    assert battle_chrome.remembered_presses(spots) is None
    battle_chrome.remember(spots, {'reason': 'start_button_submits_the_assigned_turn',
                                   'target': (1700, 900, 86, 79)})
    battle_chrome.remember(spots, {'reason': 'confirm_grants_the_picked_encounter_reward',
                                   'target': (1, 2, 3, 4)})
    assert battle_chrome.remembered_presses(spots) == [SPOTS['assign'], SPOTS['start']]
    state = {'battle_spots': spots}
    battle_chrome.forget_outside_battle(state, 'BATTLE_HUD')
    assert 'battle_spots' in state
    battle_chrome.forget_outside_battle(state, 'MAP')
    assert 'battle_spots' not in state
