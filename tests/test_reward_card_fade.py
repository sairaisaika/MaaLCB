"""A confirmed reward page that has handed over is waited out, not confirmed again.

Live pi-20261210-204830, frames 0975-0979: Confirm on "Selectable 1/1", the gift notice,
its own Confirm, then the same reward page at 1/1 while it faded out.  A second Confirm
1.2 s later landed on the floor gift page already under it, picked its third card, and the
run stopped on floor_gift_selected_without_scoped_evidence.
"""
import json

import maalimbus.mirror.runner as runner


def _row(text, box, score=.99):
    return {'text': text, 'box': list(box), 'score': score}


REWARD = [_row('Select Encounter Reward Card', (434, 174, 734, 54), 1.0),
          _row('X Cancel', (690, 770, 150, 41), .94),
          _row('Gain 60~90 Cost', (742, 538, 180, 27), .98),
          _row('E.G.O Resource +6 for', (1028, 551, 226, 28)),
          _row('Confirm', (1130, 766, 164, 45)),
          _row('Selectable 1/1', (1326, 178, 214, 48))]
NOTICE = [_row('Select Encounter Reward Card', (436, 176, 732, 48)),
          _row('Ardent Flower', (518, 649, 188, 33)),
          _row('E.G.O Gift GET!', (828, 250, 260, 41), 1.0),
          _row('Confirm', (924, 776, 134, 41), 1.0),
          _row('Selectable 1/1', (1328, 180, 208, 42))]


class _Journal:
    def __init__(self, path):
        self.path = path

    def record(self, event, **fields):
        row = {'event': event}
        row.update(fields)
        with self.path.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(row) + '\n')


class _Screens:
    def __init__(self, directory, script):
        self.directory = directory
        self.script = script
        self.reads = 0

    def observe(self, deadline=None):
        scene, ocr = self.script[min(self.reads, len(self.script) - 1)]
        self.reads += 1
        return {'scene': scene, 'image_sha256': 'shot-%d' % self.reads, 'size': [1920, 1080],
                'ocr': ocr, 'frame': None}


def _rows(tmp_path, monkeypatch, script, steps):
    monkeypatch.setattr(runner.time, 'sleep', lambda *a, **k: None)
    events = tmp_path / 'events.jsonl'
    loop = runner.MirrorRunner(runner.FakeDevice(), settings={'rounds': 1, 'interval': 0},
                               directory=tmp_path, journal=_Journal(events))
    loop.observer = _Screens(tmp_path, script)
    loop.run(steps=steps, interval=0, round_limit=steps * 4)
    return [json.loads(line) for line in events.read_text(encoding='utf-8').splitlines() if line.strip()]


def _confirms(rows):
    return [row for row in rows if row['event'] == 'window_intent'
            and row.get('reason') == 'confirm_grants_the_picked_encounter_reward']


def test_the_fading_reward_page_is_not_confirmed_twice(tmp_path, monkeypatch):
    # Each step reads once and settles once after a click, as the live loop does.
    script = [('REWARD_CARD', REWARD), ('GIFT_GET', NOTICE), ('GIFT_GET', NOTICE),
              ('REWARD_CARD', REWARD)]
    rows = _rows(tmp_path, monkeypatch, script, steps=5)
    assert len(_confirms(rows)) == 1
    assert [row for row in rows if row['event'] == 'window_page_retry'
            and row.get('reason') == 'no_new_reward_page_after_its_confirm']


def test_a_reward_page_that_never_left_may_be_confirmed_again(tmp_path, monkeypatch):
    """Without a page in between, the first Confirm may simply have missed."""
    rows = _rows(tmp_path, monkeypatch, [('REWARD_CARD', REWARD)], steps=3)
    assert len(_confirms(rows)) >= 2
    assert not [row for row in rows if row.get('reason') == 'no_new_reward_page_after_its_confirm']


def test_the_wait_ends_and_the_page_is_confirmed_again():
    from maalimbus.mirror import window
    reward = {'chosen': 1, 'required': 1,
              'last_click': {'reason': 'confirm_grants_the_picked_encounter_reward', 'page': 'REWARD_CARD',
                             'left': True, 'back_for': window.REWARD_FADE_SECONDS + .1}}
    controls = {'reward_card.confirm_button': (1130, 766, 164, 45), 'reward_card.card_01': (700, 300, 260, 400)}
    plan = window.plan_step('REWARD_CARD', controls=controls, reward=reward)
    assert plan['reason'] == 'confirm_grants_the_picked_encounter_reward'
    reward['last_click']['back_for'] = 1.2
    assert window.plan_step('REWARD_CARD', controls=controls, reward=reward)['reason'] ==         'no_new_reward_page_after_its_confirm'
