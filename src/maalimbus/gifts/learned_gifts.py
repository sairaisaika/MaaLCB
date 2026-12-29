"""Gifts the tables do not name, learned from three reads (player, 2026-12-10).

The player's rule: a gift that cannot be recognised is read three times; when all three
fail and at least two of the readings are the same, it is recorded under the system its
keyword badge shows and scored by the tier its numeral shows. The record lives with the
player's data (``user-learned-gifts.json``), and is added to the gift facts the shop and
the floor-gift ranking already sort by system and tier, so nothing else is special-cased.

A gift whose badge is the shared tan damage badge (Slash, Pierce or Blunt are not told
apart) is recorded with no keyword and as ``restricted``: it is not bought on a keyword
alone. A badge-less gift is keywordless, as the game files those.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from ..common.storage import read_json, write_json

FILE = 'user-learned-gifts.json'
READS = 3
AGREE = 2
#: Badge names as fusion_grid.badge_of prints them -> the facts table's keyword.
KEYWORDS = {'Burn': 'Burn', 'Bleed': 'Bleed', 'Tremor': 'Tremor', 'Rupture': 'Rupture',
            'Sinking': 'Sinking', 'Poise': 'Poise', 'Charge': 'Charge', 'none': None}


def normalized(text):
    return re.sub(r'[^\w]', '', str(text or '').casefold())


def _majority(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    counts = Counter(values)
    best = max(counts.values())
    return next(v for v in reversed(values) if counts[v] == best)


#: Shelf rows that are not gifts: the skill service "Replace <Sinner>'s Skill".
#: Live pi-20261210-101921 frame-0085 learned one as a gift before this existed.
SERVICE = re.compile(r"^\s*Replace\b.*\bSkill\b", re.I)


def is_service(text):
    return bool(SERVICE.match(str(text or '')))


def observe(memory, slot, reading, identified):
    """Feed one read of one shelf slot; the learned gift once the rule is met, else None.

    ``reading`` is ``dict(text, keyword, tier)``; ``identified`` says whether the
    tables knew the name. A recognised read clears the slot. After three unrecognised
    reads, the text seen at least twice is learned; with no two alike the slot starts over.
    """
    if identified or is_service(reading.get('text')):
        memory.pop(slot, None)
        return None
    reads = memory.setdefault(slot, [])
    reads.append(dict(reading))
    if len(reads) < READS:
        return None
    last = reads[-READS:]
    counts = Counter(normalized(r.get('text')) for r in last if normalized(r.get('text')))
    memory.pop(slot, None)
    if not counts:
        return None
    key, agree = counts.most_common(1)[0]
    if agree < AGREE:
        return None
    agreeing = [r for r in last if normalized(r.get('text')) == key]
    badge = _majority([r.get('keyword') for r in last])
    tier = _majority([r.get('tier') for r in last])
    if tier is None:
        # Every gift card prints its tier numeral; a row without one is not a gift
        # card (or was not read), and is not recorded.
        return None
    return dict(name=agreeing[-1]['text'].strip(), badge=badge, tier=tier,
                reads=[r.get('text') for r in last])


def load(config):
    path = Path(config) / FILE
    if not path.exists():
        return []
    data = read_json(path)
    return [row for row in data.get('gifts') or []
            if row.get('name') and not is_service(row['name']) and row.get('tier') is not None]


def record(config, learned, evidence=None):
    """Write a learned gift once; False when the name is already recorded."""
    path = Path(config) / FILE
    data = read_json(path) if path.exists() else dict(version=1, gifts=[])
    if any(normalized(row.get('name')) == normalized(learned['name']) for row in data['gifts']):
        return False
    data['gifts'].append(dict(learned, evidence=str(evidence) if evidence else None,
                              learned_utc=datetime.now(timezone.utc).isoformat(timespec='seconds')))
    write_json(path, data)
    return True


def fact_row(learned):
    """The gift-facts row a learned gift stands for."""
    badge = learned.get('badge')
    keyword = KEYWORDS.get(badge) if badge in KEYWORDS else None
    tier = learned.get('tier') if learned.get('tier') in (1, 2, 3, 4) else 1
    return dict(name=learned['name'], tier=tier, cost=None, keyword=keyword, sin=None, enhancements=0,
                systems=[keyword] if keyword else [], terms=['learned'], sins=[], damage_types=[],
                restricted=badge not in KEYWORDS, learned=True)


def add_to_facts(facts, learned_rows):
    """Add learned gifts the facts table does not already know; the names added."""
    added = []
    for learned in learned_rows:
        if facts.of(learned['name']) is not None:
            continue
        key = normalized(learned['name'])
        facts.by_name[key] = fact_row(learned)
        getattr(facts, '_near', {}).pop(key, None)
        added.append(learned['name'])
    if added and hasattr(facts, '_near'):
        facts._near.clear()
    return added
