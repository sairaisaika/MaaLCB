"""A team's keyword priority, written by the player: the first keyword matters most.

The client's checkboxes save the ticked keywords in their listed order, not in the order
they were clicked (2026-11-29: team 2 ticked as 烧 充 震 arrived as Burn, Tremor, Charge).
So the priority is a short text under the checkboxes: names or one-character
abbreviations, with or without separators -- ``烧伤 充能 震颤``, ``烧充震``,
``Burn > Charge > Tremor`` all read the same. Ticked keywords the text leaves out follow
in their listed order; an empty text keeps the listed order.

Every choice that depends on the team's keywords reads this order: floor and shop gifts,
gift search, fusion direction, the starting gift and theme packs.
"""
import re

#: The listed order of the client's checkboxes (the game's keyword refresh order).
LISTED = ('Burn', 'Bleed', 'Tremor', 'Rupture', 'Sinking', 'Poise', 'Charge',
          'Slash', 'Pierce', 'Blunt', 'Keywordless')

ALIASES = {
    'Burn': ('烧伤', '燃烧', '烧', 'burn'),
    'Bleed': ('流血', '出血', '血', 'bleed'),
    'Tremor': ('震颤', '振动', '震', 'tremor'),
    'Rupture': ('破裂', '裂', 'rupture'),
    'Sinking': ('沉沦', '沉', 'sinking'),
    'Poise': ('呼吸法', '呼吸', '呼', 'poise'),
    'Charge': ('充能', '充', 'charge'),
    'Slash': ('斩击', '斩', 'slash'),
    'Pierce': ('突刺', '刺', 'pierce'),
    'Blunt': ('打击', '打', 'blunt'),
    'Keywordless': ('无关键词', '通用', '无', 'keywordless'),
}
_NAMES = sorted(((alias, key) for key, aliases in ALIASES.items() for alias in aliases),
                key=lambda pair: -len(pair[0]))
_SEPARATORS = re.compile(r'[\s,，、;；>＞/|+＋→\-]+')


def parse(text):
    """The keywords `text` names, in its order; ValueError names what it could not read."""
    if not isinstance(text, str):
        raise ValueError('The keyword order is text')
    found, rest = [], _SEPARATORS.sub('', text).lower()
    while rest:
        for alias, key in _NAMES:
            if rest.startswith(alias):
                if key in found:
                    raise ValueError('%s is named twice in the keyword order' % key)
                found.append(key)
                rest = rest[len(alias):]
                break
        else:
            raise ValueError('The keyword order has a word that is not a keyword: %s' % rest[:12])
    return tuple(found)


def ordered(ticked, text=''):
    """The ticked keywords in priority order: the text's order, then the rest as listed.

    The checkboxes say which keywords the team has; the text only orders them. A keyword
    the text names but the boxes do not tick is left out (live 2026-12-11: team 2 was
    re-ticked as 充震 with 烧充震 still written below, and its run kept picking Burn gifts).
    """
    chosen = set(ticked)
    named = tuple(k for k in parse(text or '') if k in chosen)
    return named + tuple(k for k in LISTED if k in chosen and k not in named)


def priority(team):
    """The systems a saved team is built around, most important first; none for no team.

    The one answer every choice uses (starting gifts, floor and shop gifts, fusion, theme
    packs): the order saved from the ticked boxes, else the imported names by alphabet.
    """
    saved = tuple(getattr(team, 'keyword_order', ()) or ())
    if saved:
        return saved
    for field in ('formation_keywords', 'keywords'):
        names = sorted(getattr(team, field, None) or ())
        if names:
            return tuple(names)
    return ()
