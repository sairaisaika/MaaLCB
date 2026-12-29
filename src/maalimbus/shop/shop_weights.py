"""The player's own shop weights, typed in the Mirror task as "name=weight" pairs.

Asked for on 2026-12-10: the packaged `shop-priorities.json` was the only place a weight
could be set, a rebuild overwrote it, and the settings had no entry for it. The text is
kept as written in the data folder (`user-shop-weights.json`) and read at each shop
visit. A weight written here replaces the packaged one for that gift; 0 takes a
packaged priority away. These are the player's preferences, not learned values.
"""
import re

from ..common.storage import read_json, write_json

FILE = 'user-shop-weights.json'
LOW, HIGH = 0, 100
_SPLIT = re.compile(r'[;；\n]+')
_PAIR = re.compile(r'^(.+?)\s*[=＝:：]\s*(-?\d+)\s*$')


def parse(text, catalog):
    """Return (weights, problems). Each problem names the piece and why it was left out."""
    weights, problems = {}, []
    by_fold = {name.casefold(): name for name in catalog.entries}
    for piece in _SPLIT.split(text or ''):
        piece = piece.strip().strip(',，')
        if not piece:
            continue
        match = _PAIR.match(piece)
        if not match:
            problems.append(dict(text=piece, reason='not_name_equals_weight'))
            continue
        written, weight = match.group(1).strip(), int(match.group(2))
        name = written if written in catalog.entries else by_fold.get(written.casefold())
        if name is None:
            problems.append(dict(text=piece, reason='not_a_catalog_gift'))
        elif not LOW <= weight <= HIGH:
            problems.append(dict(text=piece, reason='weight_outside_0_100'))
        elif name in weights:
            problems.append(dict(text=piece, reason='named_twice'))
        else:
            weights[name] = weight
    return weights, problems


def save(config, text):
    write_json(config / FILE, dict(version=1, text=str(text or '')))


def load(config, catalog):
    path = config / FILE
    if not path.exists():
        return {}, []
    data = read_json(path)
    if data.get('version') != 1 or not isinstance(data.get('text'), str):
        raise ValueError('Invalid saved shop weights')
    return parse(data['text'], catalog)


def overlay(packaged, players):
    """The packaged priorities with the player's own weights written over them."""
    merged = dict(packaged)
    merged.update(players)
    return merged


def summary(weights, problems, language='zh'):
    """One log line for the player."""
    if language != 'zh':
        line = 'Shop weights of your own: %d read' % len(weights)
        if weights:
            line += ' (' + ', '.join('%s=%d' % item for item in weights.items()) + ')'
        if problems:
            why = dict(not_name_equals_weight='not "name=weight"', not_a_catalog_gift='no gift of that name',
                       weight_outside_0_100='weight outside 0-100', named_twice='named twice')
            line += '; not used: ' + ', '.join('%s (%s)' % (p['text'], why[p['reason']]) for p in problems)
        return line + '.'
    line = '商店手动权重：已读到 %d 项' % len(weights)
    if weights:
        line += '（' + '，'.join('%s=%d' % item for item in weights.items()) + '）'
    if problems:
        why = dict(not_name_equals_weight='不是「名字=权重」', not_a_catalog_gift='礼物名不在目录里',
                   weight_outside_0_100='权重不在 0–100', named_twice='重复写了')
        line += '；没用上：' + '，'.join('%s（%s）' % (p['text'], why[p['reason']]) for p in problems)
    return line + '。'


def demote_economy(priorities, economic, weight=0):
    """The floor-5 shop: economic gifts weigh what gift-score.json gives the final floor.

    Before floor 5 an economic gift is worth more than anything, because it pays back
    over the floors still to come; on floor 5 nothing is left for it to pay back, so it
    drops (``economy_final_floor``, 0 as shipped) and the team's own system, best tier
    first, is bought instead (player, 2026-12-10).
    """
    return {name: (weight if name in economic else value) for name, value in priorities.items()}
