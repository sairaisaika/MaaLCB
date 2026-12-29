"""Turn a researched Mirror Dungeon event table into assets/resource/base/event-outcomes.json.

Input: a JSON file with ``events`` (each ``event_name_en``, ``scope``, ``options`` with
``option_text_en``, ``outcome`` and nested ``followups``), ``sources`` and ``gaps``, as
compiled from the community wiki (limbuscompany.wiki.gg, CC BY-SA 4.0). Only short
in-game option strings and structured outcome fields are kept: no wiki prose.

A check whose failure still grants the gift, or leads to a fight that grants it, is a
certain gift for scoring (the player's rule, 2026-12-10: a fight for gifts is taken).

    python tools/data/import_event_outcomes.py RESEARCH.json [--out assets/resource/base/event-outcomes.json]
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'assets/resource/base/event-outcomes.json'


def _costs(value):
    if not value or str(value).strip().casefold() in ('none', 'nothing', '-'):
        return []
    return [str(value).strip()[:80]]


def option_row(option):
    outcome = option.get('outcome') or {}
    gifts = outcome.get('gifts')
    certainty = outcome.get('certainty') or 'unknown'
    on_fail = outcome.get('gifts_on_fail')
    if certainty == 'check' and isinstance(gifts, (int, float)) and (
            (isinstance(on_fail, (int, float)) and on_fail >= gifts) or outcome.get('battle_on_fail')):
        certainty = 'certain'
    return dict(text=option.get('option_text_en'), gifts=gifts if isinstance(gifts, (int, float)) else None,
                certainty=certainty, battle=bool(outcome.get('battle')),
                battle_on_fail=bool(outcome.get('battle_on_fail')), costs=_costs(outcome.get('costs')),
                inferred=option.get('text_confidence') == 'inferred')


def walk(options):
    for option in options or ():
        if option.get('option_text_en'):
            yield option_row(option)
        yield from walk(option.get('followups'))


def convert(research):
    events = []
    for event in research.get('events') or ():
        rows = list(walk(event.get('options')))
        if rows:
            events.append(dict(name=event.get('event_name_en'), scope=event.get('scope'), options=rows))
    return dict(version=1,
                source=dict(urls=list(research.get('sources') or []),
                            license='Creative Commons Attribution-ShareAlike 4.0 License',
                            license_url='https://creativecommons.org/licenses/by-sa/4.0',
                            converted_utc=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                            scope='option text as printed in game, gift count, certainty, battle, costs; no prose',
                            gaps=list(research.get('gaps') or [])[:40]),
                events=events)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('research')
    parser.add_argument('--out', default=str(OUT))
    args = parser.parse_args(argv)
    research = json.loads(Path(args.research).read_text(encoding='utf-8'))
    table = convert(research)
    Path(args.out).write_text(json.dumps(table, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('events %d, options %d' % (len(table['events']), sum(len(e['options']) for e in table['events'])))


if __name__ == '__main__':
    main()
