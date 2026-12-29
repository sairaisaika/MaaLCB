"""Apply the Mirror team settings of the app's global section without performing device input.

These settings say how a team is used in the Mirror Dungeon; they are not the team itself,
which the game owns. A team has two, and each can be left alone on its own:

- its gift systems: "keep", or a fresh choice of any number of systems by ticking them.
  None ticked is a choice too: the team is tied to no system and the run buys by its
  own scoring. (The first version offered fixed combinations such as "Charge+Tremor";
  the user asked for free ticking on 2026-11-23.)
- its deployment order: "keep"; "game", which forgets the saved order so the run deploys
  whatever order the game itself shows for that team (the run records the order it read,
  with its screenshot: `team_order_record`); or "custom", the whole order written as
  sinner numbers or names. A version that ticked "who deploys first" was dropped the
  day it was made: ticking cannot say an order.

Until 2026-11-23 a team took fifteen options: an edit switch, a name nothing read, the
systems and twelve dropdowns, one per deployment position, each listing all twelve
sinners (600 options for 40 teams). The dropdowns defaulted to the roster order, did not
show what was saved, and let the same sinner be chosen twice.

Only fields that are not "keep" replace saved fields. Other team data and the rotation
stay intact. The whole edit is validated before the file is replaced.
"""
from dataclasses import replace
import re

from ..common.policies import Team
from ..common.storage import ProfileStore, SINNERS, KEYWORDS, read_json

KEEP = 'keep'
GAME = 'game'
#: What a player may type instead of the two English words.
KEEP_WORDS = ('', 'keep', '不变', '保持', '保持不变', 'そのまま')
GAME_WORDS = ('game', '游戏', '跟随游戏', 'ゲーム')
#: The names a player may type for each sinner, besides the number and the English name.
ALIASES = {
    'Yi Sang': ('李箱', 'イサン'), 'Faust': ('浮士德', 'ファウスト'),
    'Don Quixote': ('堂吉诃德', '唐吉诃德', 'don', 'ドンキホーテ'), 'Ryoshu': ('良秀',),
    'Meursault': ('默尔索', 'ムルソー'), 'Hong Lu': ('鸿璐', 'ホンル'),
    'Heathcliff': ('希斯克利夫', 'ヒースクリフ'), 'Ishmael': ('以实玛利', 'イシュメール'),
    'Rodion': ('罗佳', 'rodya', 'ロージャ'), 'Sinclair': ('辛克莱', 'シンクレア'),
    'Outis': ('奥提斯', 'ウーティス'), 'Gregor': ('格里高尔', 'グレゴール'),
}


def _names():
    table = {}
    for number, sinner in enumerate(SINNERS, 1):
        for word in (str(number), sinner.replace(' ', ''), *ALIASES[sinner]):
            table[word.casefold()] = sinner
    return table


def parse_order(text):
    """Read the one-line deployment order: KEEP, GAME, or a tuple of all twelve sinners.

    Sinners are written as their roster number (1 Yi Sang ... 12 Gregor) or their name,
    separated by spaces, commas or arrows. A line may name only the first few; the
    sinners it does not name follow in roster order. A word that is not a sinner, or a
    sinner named twice, is refused by name.
    """
    if not isinstance(text, str):
        raise ValueError('The deployment order must be a line of text')
    plain = text.strip()
    if plain.casefold() in KEEP_WORDS:
        return KEEP
    if plain.casefold() in GAME_WORDS:
        return GAME
    table = _names()
    # Two-word English names are joined before the line is split into words.
    line = plain.casefold()
    for sinner in SINNERS:
        if ' ' in sinner:
            line = line.replace(sinner.casefold(), sinner.replace(' ', '').casefold())
    order = []
    for word in (word for word in re.split(r'[\s,，、;；>→\-]+', line) if word):
        sinner = table.get(word)
        if sinner is None:
            raise ValueError('"%s" is not a sinner: write numbers 1-12 or names' % word)
        if sinner in order:
            raise ValueError('%s is named twice in the deployment order' % sinner)
        order.append(sinner)
    if not order:
        raise ValueError('The deployment order names no sinner')
    return tuple(order) + tuple(sinner for sinner in SINNERS if sinner not in order)


def collect_builds(get_node):
    """Read each team's option nodes; a team with both settings left at "keep" is not an edit.

    Ticked systems arrive as one attach key each (`kw_<System>`): the framework merges the
    attach keys of every ticked case onto the node.
    """
    result = {}
    for slot in range(1, 41):
        prefix = f'Global_global_team_{slot}'
        systems = get_node(prefix + '_systems')['attach'].get('mode', KEEP)
        order = get_node(prefix + '_order')['attach'].get('mode', KEEP)
        try:
            stars = get_node(prefix + '_stars')['attach'].get('mode', KEEP)
        except KeyError:
            stars = KEEP    # a pipeline packaged before the team's starlight setting existed
        if (systems not in (KEEP, 'choose') or order not in (KEEP, GAME, 'custom')
                or stars not in (KEEP, 'none', 'all', 'all_plus', 'all_plusplus', 'custom')):
            raise ValueError('Unknown Mirror team setting')
        if systems == KEEP and order == KEEP and stars == KEEP:
            continue
        keywords = KEEP
        if systems == 'choose':
            ticked = get_node(prefix + '_keywords').get('attach') or {}
            ticked = [key[3:] for key, on in ticked.items() if key.startswith('kw_') and on is True]
            try:
                text = get_node(prefix + '_keyword_order')['attach'].get('order', '')
            except KeyError:
                text = ''   # a pipeline packaged before the keyword order existed
            from ..gifts.keyword_order import ordered
            # Most important first: the written order, then the other ticked keywords.
            keywords = list(ordered(ticked, text))
        if order == 'custom':
            order = get_node(prefix + '_order_text')['attach'].get('order', '')
            if not isinstance(order, str) or not order.strip():
                raise ValueError('Write the deployment order, or choose another way to set it')
        result[str(slot)] = dict(keywords=keywords, order=order)
        if stars != KEEP:
            # The team's own starlight plan: a preset or ticked cards, each at its level,
            # and what may be taken from the stock (mirror_starlight.from_nodes).
            from ..mirror.mirror_starlight import from_nodes, team_nodes
            chosen = from_nodes(get_node, team_nodes(slot))
            result[str(slot)]['stars'] = dict(levels=chosen['levels'], stock=chosen['stock'])
    return result


def ensure_teams(directory, slots):
    """Give every listed team without a saved record an empty one; returns the slots added.

    A player chooses a team by its number in the game and may never open its settings. An
    empty record is what those settings mean: no system, the order the game shows. Records
    that exist are not touched.
    """
    store = ProfileStore(directory / 'user-team-profiles.json')
    teams = list(store.load()) if store.path.exists() else []
    known = {team.slot for team in teams}
    added = [slot for slot in dict.fromkeys(slots) if slot not in known]
    if added:
        store.save(teams + [Team(slot, frozenset()) for slot in added])
    return added


def apply_builds(directory, edits):
    if not isinstance(edits, dict):
        raise ValueError('Global build edits must be an object')
    store = ProfileStore(directory / 'user-team-profiles.json')
    teams = list(store.load()) if store.path.exists() else []
    changed = []
    ledger = directory / 'user-run-ledger.json'
    active = read_json(ledger).get('active') if ledger.exists() else None
    for key, edit in edits.items():
        if not isinstance(key, str) or not key.isdecimal() or not 1 <= int(key) <= 40:
            raise ValueError('Unknown global build slot')
        if not isinstance(edit, dict) or set(edit) - {'stars'} != {'keywords', 'order'}:
            raise ValueError('A team edit names its systems and its deployment order')
        slot = int(key)
        old = next((t for t in teams if t.slot == slot), None)
        keywords, order = edit['keywords'], parse_order(edit['order'])
        fields = {}
        if keywords != KEEP:
            # An empty choice is allowed: the team is tied to no system.
            if (not isinstance(keywords, list) or
                    len(set(keywords)) != len(keywords) or not set(keywords) <= set(KEYWORDS)):
                raise ValueError('Choose known, distinct team systems')
            # The run reads `formation_keywords` before `keywords` for the starting gift, so a
            # choice made here sets both: an imported value must not outrank what was ticked.
            fields['keywords'] = fields['formation_keywords'] = frozenset(keywords)
            fields['keyword_order'] = tuple(keywords)
        if order == GAME:
            fields['deployment'] = ()
        elif order != KEEP:
            fields['deployment'] = order
        if 'stars' in edit:
            from ..mirror.mirror_starlight import notation, plan
            stars = plan(edit['stars'])
            fields['graces'] = notation(stars)
            fields['grace_budget'] = stars['budget']
            fields['grace_stock'] = stars['stock']
        new = replace(old or Team(slot, frozenset()), **fields)
        if active and active.get('team') == slot and old != new:
            # The deployment order may change during a run (the next team page picks it),
            # and since 2026-11-29 so may the systems and their priority order: they only
            # steer the program's own later choices, and the player expects a task's
            # keyword choice to hold for the run it plays (team 2's 烧充震 waited a whole
            # task). Starlight was bought when the run began, so it waits for the next run.
            unchanged = dict(deployment=old.deployment, keywords=old.keywords,
                             formation_keywords=old.formation_keywords,
                             keyword_order=old.keyword_order) if old is not None else None
            if old is None or replace(new, **unchanged) != old:
                raise ValueError('Finish the active run before editing its team')
        if old != new:
            if old is None:
                teams.append(new)
            else:
                teams[teams.index(old)] = new
            changed.append(slot)
    if changed:
        store.save(teams)
    return changed
