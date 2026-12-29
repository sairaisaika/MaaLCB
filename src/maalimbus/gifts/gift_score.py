"""One score per owned gift and one cut line (player, 2026-12-10).

The player's rule: the team's own system weighs most and a higher tier weighs more;
economic gifts weigh more than anything until the last floor, where they drop; a gift
that scores under the cut line is fusion fodder. So no case is written out for "floor
5" or "economic gifts": the table below says what each kind of gift weighs, the final
floor changes the economic weight, and the cut line decides what is spent.

The fusion grid sees a gift's keyword badge and tier, not its name, so a gift without
a badge is scored as economic (the packaged economic presets carry no badge). A badge
read as unsure scores None and is never spent.

The numbers live in ``assets/resource/base/gift-score.json`` so they can be edited and
re-tested without touching code.
"""
from __future__ import annotations

import functools
import json
from pathlib import Path

FILE = 'gift-score.json'
KEYS = ('team_keyword', 'other_keyword', 'economy', 'economy_final_floor', 'per_tier', 'cut')
DEFAULT = dict(team_keyword=100, other_keyword=0, economy=90, economy_final_floor=0, per_tier=10, cut=50)


def _team(team_keywords):
    team = {str(k).casefold() for k in team_keywords or ()}
    if team & {'slash', 'pierce', 'blunt'}:
        team.add('damage')      # one tan badge stands for all three damage types
    return team


@functools.lru_cache(maxsize=4)
def _load(path):
    raw = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(raw, dict) or raw.get('version') != 1:
        raise ValueError('gift-score.json needs version 1')
    policy = {}
    for key in KEYS:
        value = raw.get(key)
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError('gift-score.json needs a number for %r' % key)
        policy[key] = value
    return policy


def load(base):
    """The policy from ``base / gift-score.json`` (``base`` is assets/resource/base)."""
    return dict(_load(str(Path(base) / FILE)))


def economy_weight(policy, *, final_floor):
    """What an economic gift weighs on this floor."""
    return policy['economy_final_floor'] if final_floor else policy['economy']


def of_cell(cell, team_keywords, *, final_floor=False, policy=None):
    """The score of one owned gift as the grid reads it, or None when unsure."""
    policy = policy or DEFAULT
    keyword, tier = cell.get('keyword'), cell.get('tier')
    if keyword is None or not tier:
        return None
    if keyword == 'none':
        base = economy_weight(policy, final_floor=final_floor)
    elif str(keyword).casefold() in _team(team_keywords):
        base = policy['team_keyword']
    else:
        base = policy['other_keyword']
    return base + policy['per_tier'] * tier


def is_fodder(cell, team_keywords, *, final_floor=False, policy=None):
    """Whether this gift scores under the cut line."""
    score = of_cell(cell, team_keywords, final_floor=final_floor, policy=policy)
    return score is not None and score < (policy or DEFAULT)['cut']
