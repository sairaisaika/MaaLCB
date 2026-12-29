"""One score per event option; the highest is taken (player, 2026-12-10).

The player's rule: the option that yields more E.G.O gifts, and more surely, is taken;
an option that leads to a fight whose reward is gifts is taken like any other gift
option. So nothing is written per event here: an option scores what the table in
``assets/resource/base/event-score.json`` says its outcome is worth, and the page's
own announcement ("Select to gain a ... E.G.O Gift") or a declining row ("Refuse",
"Leave") scores what the same table gives those.

What each known option yields comes from ``assets/resource/base/event-outcomes.json``:
short in-game option strings with their outcome (gifts, certainty, battle, costs),
matched to the OCR'd row by spelling. A row nobody described scores ``unknown``.
"""
from __future__ import annotations

import difflib
import functools
import json
from pathlib import Path

SCORE_FILE = 'event-score.json'
OUTCOME_FILE = 'event-outcomes.json'
DEFAULT = dict(per_gift=10, certainty=dict(certain=1.0, check=0.6, random=0.5, unknown=0.5),
               battle=0, per_cost=2, hint_gift=10, decline=1, unknown=0, match_least=0.8,
               map_node=dict(open=2, hidden=1, battle=0))


def _normalized(text):
    return ''.join(c.casefold() for c in str(text or '') if c.isalnum())


@functools.lru_cache(maxsize=4)
def _read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def load_policy(base):
    raw = _read(str(Path(base) / SCORE_FILE))
    if not isinstance(raw, dict) or raw.get('version') != 1:
        raise ValueError('event-score.json needs version 1')
    policy = dict(DEFAULT)
    for key in DEFAULT:
        if key in raw:
            policy[key] = raw[key]
    return policy


def load_outcomes(base):
    """``[dict(text, gifts, certainty, battle, costs, event)]`` from the outcome table."""
    path = Path(base) / OUTCOME_FILE
    if not path.exists():
        return []
    raw = _read(str(path))
    rows = []
    for event in raw.get('events') or ():
        for option in event.get('options') or ():
            if option.get('text'):
                rows.append(dict(option, event=event.get('name')))
    return rows


def outcome_of(text, outcomes, *, least=0.8):
    """The described outcome this OCR'd row is a reading of, or None."""
    mine = _normalized(text)
    if not mine:
        return None
    best, score = None, 0.0
    for row in outcomes:
        ratio = difflib.SequenceMatcher(None, mine, _normalized(row['text'])).ratio()
        if ratio > score:
            best, score = row, ratio
    return best if score >= least else None


def score_outcome(outcome, policy):
    gifts = outcome.get('gifts')
    if not isinstance(gifts, (int, float)):
        return policy['unknown']
    sure = policy['certainty'].get(outcome.get('certainty') or 'unknown', policy['certainty']['unknown'])
    costs = outcome.get('costs') or ()
    return (gifts * policy['per_gift'] * sure + (policy['battle'] if outcome.get('battle') else 0)
            - policy['per_cost'] * len(costs))


def choose(options, *, hinted=(), declining=None, outcomes=(), policy=None):
    """``(index, scores)``: the best-scoring option, earliest on a tie.

    ``options`` are ``[(box, text)]`` top to bottom; ``hinted`` the indices a gift
    announcement sits under; ``declining`` the one declining row, if the page has one.
    """
    policy = policy or DEFAULT
    scores = []
    for index, (_box, text) in enumerate(options):
        outcome = outcome_of(text, outcomes, least=policy['match_least'])
        if outcome is not None:
            value, source = score_outcome(outcome, policy), 'outcome:%s' % (outcome.get('event') or '?')
        elif index in hinted:
            value, source = policy['hint_gift'], 'gift_announcement'
        elif index == declining:
            value, source = policy['decline'], 'declining_row'
        else:
            value, source = policy['unknown'], 'unknown'
        scores.append(dict(index=index, text=text, score=value, source=source))
    if not scores:
        return 0, scores
    best = max(scores, key=lambda row: (row['score'], -row['index']))
    return best['index'], scores
