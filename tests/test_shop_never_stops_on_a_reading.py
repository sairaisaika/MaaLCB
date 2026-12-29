"""A shop reading that does not fit never ends the run: re-read twice, then leave.

The player's rule (2026-12-10, repeated 2026-12-11 after a Super Shop counter read at
OCR 0.87 stopped the Mirror task): book what is pending as unproven, buy nothing more
in this visit, and press Leave -- which spends nothing.
"""
import json

import maalimbus.mirror.runner as runner


class _Journal:
    def __init__(self, path):
        self.path = path

    def record(self, event, **fields):
        row = {'event': event}
        row.update(fields)
        with self.path.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(row, default=str) + '\n')


class _Shop:
    def __init__(self, directory):
        self.directory = directory
        self.reads = 0

    def observe(self, deadline=None):
        self.reads += 1
        return {'scene': 'SHOP', 'image_sha256': 'shop-%d' % self.reads, 'size': [1920, 1080], 'frame': None,
                'ocr': [{'text': 'Super Shop', 'box': [282, 154, 202, 54], 'score': 0.96},
                        {'text': '1740', 'box': [852, 174, 88, 56], 'score': 0.87},
                        {'text': 'Refresh', 'box': [1478, 168, 86, 28], 'score': 1.0},
                        {'text': 'Leave', 'box': [1630, 945, 140, 60], 'score': 0.99}]}


class _UnreadableShop:
    """A shop record whose counter never proves itself, faint value or not."""

    data = None

    def begin_visit(self, *args, **kwargs):
        raise ValueError('Unique high-confidence shop currency not proven')


def test_a_shop_that_cannot_be_read_is_left_after_two_rereads(tmp_path, monkeypatch):
    monkeypatch.setattr(runner.time, 'sleep', lambda *a, **k: None)
    events = tmp_path / 'events.jsonl'
    loop = runner.MirrorRunner(runner.FakeDevice(), settings={'rounds': 1, 'interval': 0},
                               directory=tmp_path, journal=_Journal(events))
    loop.observer = _Shop(tmp_path)
    loop.shop_transaction = _UnreadableShop()
    loop.run(steps=4, interval=0, round_limit=12)
    rows = [json.loads(line) for line in events.read_text(encoding='utf-8').splitlines() if line.strip()]
    events_seen = [r['event'] for r in rows]
    first_leave = events_seen.index('mismatch_accepted_and_continued')
    rereads = [r for r in rows[:first_leave] if r['event'] == 'mismatch_reread' and r.get('page') == 'SHOP']
    assert len(rereads) == runner.MISMATCH_REREADS and rows[first_leave].get('leaving_the_shop')
    # The next input is Leave (the fake page never changes, so it is pressed again).
    intents = [r for r in rows[first_leave:] if r['event'] == 'window_intent']
    assert intents[0]['reason'] == 'leaving_the_shop_is_the_only_budget_safe_input'
    assert not [r for r in rows if r['event'] == 'step_finished'
                and r.get('reason') == 'Unique high-confidence shop currency not proven']
    # The faint 1740 was tried as the reading seen most often before the shop was left.
    tried = [r for r in rows if r['event'] == 'mismatch_reread']
    assert tried[0]['read'] == 1740
