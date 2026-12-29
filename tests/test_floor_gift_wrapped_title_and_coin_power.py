"""The floor 4 boss gift page that stopped live pi-20261129-214443 (2026-11-29).

Frame-0842: four cards, both picks already made (2/2). The third title,
"Material Interference Force Field", wraps onto two rows and came back in four OCR
pieces; three was the limit, so the run stopped with floor_gift_title_not_unique
before pressing Select. On the same page "Carpenter's Nail" is a +1 trial of
"Plus Coin Power +1, Minus Coin Power -1", which the grammar could not price: it was
never offered, and the second pick went to a +2 against the player's rule (+1 first).
The rows are that frame's OCR at .85 and above, below the top bar.
"""
from maalimbus.gifts import floor_gifts
from maalimbus.screen.vision import Text

SIZE = (1920, 1080)
ROWS = [
    ('+1', (214, 673, 26, 25), 1.0),
    ('Plus Coin Power +1, Minus', (228, 728, 268, 28), 0.997),
    ('[Effects apply only to #4', (248, 420, 216, 26), 0.991),
    ('Deployed Identity]', (248, 448, 166, 26), 0.998),
    ('If this unit has 2+ Pierce Attack', (248, 504, 270, 26), 0.99),
    ('Skills, gain 1Pierce DMG Up', (248, 534, 264, 27), 0.986),
    ('at Tum Start', (250, 563, 110, 22), 0.967),
    ("Carpenter's Nail", (266, 270, 192, 27), 0.999),
    ('Coin Power -1', (288, 760, 146, 28), 0.979),
    ('Brutality', (368, 665, 114, 39), 1.0),
    ('Acquire E.G.O Gift', (378, 232, 156, 28), 0.98),
    ('Mounting Trials', (380, 625, 150, 38), 0.995),
    ('Owned', (598, 228, 82, 28), 1.0),
    ('+1', (608, 671, 32, 27), 1.0),
    ('Offense Level +3, Max HP', (626, 728, 262, 28), 0.997),
    ('Potency ontarget.', (642, 504, 166, 30), 0.976),
    ('When using a SI', (642, 561, 142, 24), 0.924),
    ('damage to an enemy with a', (644, 450, 246, 26), 0.97),
    ('Skill, inflict 2 Rupture', (644, 476, 204, 28), 0.959),
    ('Whenever an ally deals 12+ HP', (646, 422, 270, 20), 0.977),
    ('Talisman Bundle', (660, 271, 198, 28), 1.0),
    ('+15%', (726, 760, 64, 30), 1.0),
    ('Acqulre E.G.O Gif', (776, 232, 146, 28), 0.972),
    ('Reen IV', (776, 673, 94, 29), 0.936),
    ('Mounting Trials', (780, 631, 144, 28), 0.999),
    ('ash Skill, inflict', (786, 561, 126, 24), 0.98),
    ('+2', (1006, 669, 30, 29), 1.0),
    ('Material Interfer', (1016, 264, 170, 25), 0.999),
    ('Defense Level +2, Max HP', (1020, 746, 268, 26), 0.997),
    ('allles galn 3Charge Barrier.', (1038, 446, 262, 30), 0.986),
    ('First Turn Start of a wave: all', (1040, 420, 252, 26), 0.993),
    ('Offense Level +3', (1064, 712, 178, 28), 0.999),
    ('+10%', (1124, 778, 62, 30), 1.0),
    ('Field', (1134, 287, 40, 16), 0.933),
    ('Body Up III', (1150, 669, 138, 35), 0.983),
    ('Mounting Trials', (1172, 625, 154, 38), 0.998),
    ('Acqulre E.G.O Gift', (1174, 232, 150, 28), 0.938),
    ('rence', (1178, 268, 58, 19), 1.0),
    ('X', (1194, 383, 26, 25), 0.987),
    ('Force', (1228, 268, 64, 19), 0.999),
    ('Refuse Gift', (1350, 851, 150, 34), 0.982),
    ('+2', (1400, 667, 36, 33), 1.0),
    ('Clash Power +1, Max HP', (1430, 728, 244, 28), 0.98),
    ('Tum Start: This Gift activates', (1436, 420, 258, 26), 0.988),
    ('T-1B Octagonal Bolt', (1438, 270, 230, 27), 0.997),
    ('for the whole Encounter when', (1438, 448, 266, 26), 0.999),
    ('5 or more Identitles have', (1438, 478, 222, 26), 0.979),
    ('Attack Skills that gain', (1438, 506, 192, 26), 0.999),
    ("XCharge Count or 'Unique", (1438, 532, 240, 29), 0.961),
    ("Charge'. (exce", (1438, 561, 134, 26), 0.922),
    ('Clash Power Spurt', (1516, 667, 200, 37), 0.995),
    ('+15%', (1522, 758, 62, 32), 1.0),
    ('Acquire E.G.O Gift', (1572, 232, 146, 28), 0.991),
    ('Mounting Trials', (1572, 625, 148, 38), 0.996),
    ('tE.G.O Skills', (1580, 563, 112, 22), 0.939),
    ('Select', (1614, 839, 136, 54), 1.0),
    ('2/2', (1728, 841, 78, 52), 1.0),
]
TEAM = type('Team', (), dict(block=(), allow=(), keywords=frozenset({'Burn', 'Charge', 'Tremor'}),
                             keyword_order=('Burn', 'Charge', 'Tremor')))()


class Catalog:
    entries = {}

    def text_identity(self, text):
        return None


def observe(monkeypatch):
    monkeypatch.setattr(floor_gifts, 'identity_of', lambda catalog, title: title)
    return floor_gifts.observe([Text(t, b, s) for t, b, s in ROWS], SIZE, Catalog())


def test_a_title_wrapped_into_four_pieces_is_still_one_title(monkeypatch):
    offers, state = observe(monkeypatch)
    assert state == dict(chosen=2, required=2)
    assert [o.title for o in offers][1:] == ['Talisman Bundle', 'Material Interfer rence Force Field', 'T-1B Octagonal Bolt']


def test_coin_power_is_priced_and_the_plus_one_comes_first(monkeypatch):
    offers, _ = observe(monkeypatch)
    nail = offers[0]
    assert nail.title == "Carpenter's Nail" and not nail.unpriced
    assert dict(nail.trial.components) == {'plus_coin_power': 1.0, 'minus_coin_power': 1.0}
    ranking = floor_gifts.rank(offers, TEAM, selected=())
    assert [r['title'] for r in ranking][:2] == ["Carpenter's Nail", 'Talisman Bundle']
    assert all(r['trial']['level'] == 2 for r in ranking[2:])
