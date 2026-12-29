"""Which floor theme pack to take: the team's keywords first, the known-hard packs last.

Until 2026-11-29 every pack scored the same neutral 10 unless the player had typed a
weight for it, and the tie went to the leftmost card, so the run took whatever the game
put first (live pi-20261129-035351: all seven choices `neutral_default`). The facts come
from the Huiji wiki's copy of the game's pack data (`theme-pack-facts.json`):

* a pack's gift pool is weighted towards keywords. The 14 status-keyword packs hold 41
  keywordless gifts and 15-18 of their own keyword; a Canto pack spreads about 7 per
  keyword. The share of the team's keywords in the pool, weighted by the player's
  priority order (keyword_order.priority), is the main score;
* the game data flags 54 packs DIFFICULT (all Railway lines, the La Manchaland trilogy,
  the floor-5-only sin packs, the Hard 4-5 status packs ...), four carry a warning icon,
  and the event pack takes the last floor during its event: each costs points;
* a pack whose exclusive gifts complete a fusion recipe the run has started counts for
  more (the player's rule, 2026-11-29);
* "LV +N" printed at a card's bottom-right raises our identities' level (usually +3,
  the player, 2026-11-29); each level earns points.

The player's own pack weights (Team.pack_weights) still come first: a named pack keeps
its weight as the base, and a weight of 0 still removes it.
"""
import difflib
import json
import re
from pathlib import Path

FILE = 'theme-pack-facts.json'
NEUTRAL = 10
KEYWORD_SCALE = 40
EXCLUSIVE_CAP = 8
RECIPE_POINTS, RECIPE_CAP = 6, 12
DIFFICULT, RAILWAY, WARNING, EVENT, PER_LEVEL = 6, 6, 6, 10, 6
#: A pool holding at least FOCUS_COUNT gifts of one team keyword earns FOCUS x its priority.
FOCUS_COUNT, FOCUS, HIGH_TIERS = 12, 12, 2


def fold(name):
    return re.sub(r'[^0-9a-z]', '', str(name or '').casefold())


class PackFacts:
    def __init__(self, data):
        if data.get('version') != 1 or not isinstance(data.get('packs'), dict):
            raise ValueError('Unsupported theme pack facts')
        self.packs = data['packs']
        self.event = {fold(name) for name in data.get('event_packs') or ()}
        self._folded = {fold(name): name for name in self.packs}

    def lookup(self, name):
        """The facts for a pack name as the catalog read it, or None when unsure."""
        key = fold(name)
        if not key:
            return None
        if key in self._folded:
            return self._folded[key], self.packs[self._folded[key]]
        ranks = sorted(((difflib.SequenceMatcher(None, key, other).ratio(), other) for other in self._folded),
                       reverse=True)
        if ranks and ranks[0][0] >= .88 and (len(ranks) == 1 or ranks[0][0] - ranks[1][0] >= .04):
            name = self._folded[ranks[0][1]]
            return name, self.packs[name]
        prefixed = {other for other in self._folded if len(key) >= 10 and (other.startswith(key) or key.startswith(other))}
        if len(prefixed) == 1:
            name = self._folded[prefixed.pop()]
            return name, self.packs[name]
        return None


#: Grace card 3, Interstellar Travel: each unrecorded pack taken raises every identity by
#: 3 levels, up to 9 (three packs). Worth more than any pack's keyword make-up.
INTERSTELLAR_TRAVEL, UNRECORDED_BONUS, UNRECORDED_MAX = 3, 30, 3


def unrecorded_bonus(graces, taken):
    """The points an unrecorded pack earns now: only with Interstellar Travel, three times."""
    if INTERSTELLAR_TRAVEL not in set(graces or ()) or taken >= UNRECORDED_MAX:
        return 0
    return UNRECORDED_BONUS


def load(root):
    path = Path(root) / FILE
    return PackFacts(json.loads(path.read_text(encoding='utf-8')))


def _weights(team):
    from ..gifts.keyword_order import priority
    order = list(priority(team))
    n = len(order)
    return {k: (n - i) / n for i, k in enumerate(order)} if n else {}


def score(name, team, facts, *, level=0, recipes=None, owned=()):
    """`(points, components)` for one pack; the components say where every point came from."""
    weights = dict(getattr(team, 'pack_weights', ()) or ())
    base = weights.get(name, NEUTRAL)
    parts = dict(base=base)
    found = facts.lookup(name) if facts is not None else None
    if found is not None:
        canonical, fact = found
        parts['facts'] = canonical
        wanted = _weights(team)
        size = fact.get('pool_size') or sum(fact.get('pool', {}).values()) or 0
        if size and wanted:
            share = sum(w * fact['pool'].get(k, 0) / size for k, w in wanted.items())
            parts['keywords'] = round(KEYWORD_SCALE * share, 2)
            # A pack built around one of the team's keywords (the status packs: 15-18 of
            # one keyword, gifts up to tier V) beats a Canto pack's even spread of about
            # 7 per keyword up to tier III, even when the spread touches more keywords.
            focus = max((w for k, w in wanted.items() if fact['pool'].get(k, 0) >= FOCUS_COUNT), default=0)
            if focus:
                parts['focus'] = round(FOCUS * focus, 2)
            if (fact.get('max_tier') or 3) > 3:
                parts['high_tiers'] = HIGH_TIERS
        exclusive = sum(wanted.get(g.get('keyword'), 0) * (g.get('tier') or 1) for g in fact.get('exclusive') or ())
        if exclusive:
            parts['exclusive'] = round(min(EXCLUSIVE_CAP, exclusive), 2)
        if recipes is not None and owned:
            from ..gifts.keyword_order import priority
            needed = {fold(row['name']) for row in recipes.shopping(list(owned), priority(team))}
            hits = sum(1 for g in fact.get('exclusive') or () if fold(g.get('name')) in needed)
            if hits:
                parts['recipe'] = min(RECIPE_CAP, RECIPE_POINTS * hits)
        if fact.get('difficult'):
            parts['difficult'] = -DIFFICULT
        if fact.get('kind') == 'RAILWAY':
            parts['railway'] = -RAILWAY
        if fact.get('warning'):
            parts['warning'] = -WARNING
        if fold(canonical) in facts.event:
            parts['event'] = -EVENT
    if level:
        parts['identity_levels'] = PER_LEVEL * level
    points = sum(v for k, v in parts.items() if k != 'facts')
    return round(points, 2), parts
