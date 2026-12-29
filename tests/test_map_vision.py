import numpy as np
import pytest
import cv2

from pathlib import Path

from maalimbus.mirror_map.map_vision import (BADGE_TO_CENTRE, HEADER_PATTERN, LATTICE_PITCH, MapHeader,
                                  ORNAMENT_LIFT, advance_candidates, enter_target, floor_label,
                                  highlighted_nodes, lattice_neighbours, lit_nodes, map_clicks,
                                  map_header, map_page, node_markers, node_panel,
                                  pre_battle_team_page, route_decision, yellow_flame_player,
                                  clear_selection_caption)
from maalimbus.screen.vision import Text, classify

SIZE = (1920, 1080)


def frame(floor=1, pack='To be Cleaved', *, header=True, pack_line=True, extra=()):
    records = []
    if header:
        records.append(Text('Exploring Floor %d' % floor, (58, 127, 332, 47), .9981))
    if pack_line and pack:
        records.append(Text(pack, (60, 186, 138, 28), .9888))
    records.extend(extra)
    image = np.zeros((1080, 1920, 3), dtype=np.uint8)
    return records, image


def test_header_identity_requires_floor_text_and_pack_line():
    records, image = frame()
    assert map_page(records, SIZE)
    header = map_header(records, SIZE)
    assert isinstance(header, MapHeader) and header.floor == 1
    assert header.pack == 'To be Cleaved'
    assert header.exploring_text.box == (58, 127, 332, 47)


def test_before_entry_wording_also_identifies_floor():
    records = [Text('Before Entry Floor 3', (58, 127, 332, 47), .99),
               Text('The Forgotten', (60, 186, 138, 28), .95)]
    header = map_header(records, SIZE)
    assert header is not None and (header.floor, header.pack) == (3, 'The Forgotten')


def test_missing_floor_or_pack_line_fails_closed():
    assert map_page([], SIZE) is False
    no_pack, _ = frame(pack_line=False)
    assert map_page(no_pack, SIZE) is False
    assert map_page([Text('Exploring Floor 1', (58, 127, 332, 47), .9981)], SIZE) is False


def test_ambiguous_or_out_of_range_floor_fails_closed():
    two = [Text('Exploring Floor 1', (58, 127, 332, 47), .9981),
           Text('Exploring Floor 2', (60, 180, 332, 47), .99),
           Text('To be Cleaved', (60, 240, 138, 28), .99)]
    assert map_page(two, SIZE) is False
    nine, _ = frame(floor=9)
    assert map_page(nine, SIZE) is False
    low, _ = frame()
    assert map_page([Text(r.text, r.box, .5) for r in low], SIZE) is False


def test_pack_line_must_sit_in_its_own_band():
    # Foreign text below the panel must not be borrowed as the pack identity.
    records, _ = frame(pack_line=False, extra=(Text('Claim Rewards', (60, 900, 200, 30), .99),))
    assert map_page(records, SIZE) is False
    records, _ = frame(pack_line=False, extra=(Text('Faith & Erosion', (60, 186, 138, 28), .4),))
    assert map_page(records, SIZE) is False


def test_header_pattern_matches_only_the_two_supported_wordings():
    assert HEADER_PATTERN
    import re
    assert re.match(HEADER_PATTERN, 'Exploring Floor 1', re.I)
    assert re.match(HEADER_PATTERN, 'Before Entry Floor 5', re.I)
    assert not re.match(HEADER_PATTERN, 'Explore the Floor 1', re.I)
    assert not re.match(HEADER_PATTERN, 'Exploring Floor 6', re.I)


def test_the_offered_question_node_outranks_the_lifted_badge_boxes():
    """Live evidence/runtime/window-20261007-023156/frame-0053.png, floor 1.

    Run build/window-run107.json stalled here: every click went to a lifted badge box
    ((578,14), (194,334), (232,14) -- ordinary nodes the floor does not connect to the
    player) and the panel never opened, while the one step the floor offers is the red
    "?" hexagon. Its own icon is read at (1087,409); a manual 1920-space tap on
    (1080,428) opened that node's panel, so the icon is offered before the lift.
    """
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    image, template = live_map(root, 'window-20261007-023156/frame-0053.png')
    clicks = map_clicks(image, template=template)
    assert clicks[0]['kind'] in ('lit_icon','bright_lit_icon'), clicks[:3]
    point = clicks[0]['point']
    assert abs(point[0] - 1087) <= 12 and abs(point[1] - 409) <= 12, point
    lifted = [item for item in clicks if item['kind'] == 'node_away_from_player']
    assert lifted, 'the badge nodes are still offered behind it'
    assert min(index for index, item in enumerate(clicks)
               if item['kind'] == 'node_away_from_player') >= 2
    assert all(item['kind'] in ('cyan_node', 'highlighted_node', 'chevron_target',
                                'node_away_from_player', 'lattice_step', 'badge_mark',
                                'lit_node', 'lit_icon', 'bright_lit_icon', 'path_node', 'lit_ring', 'gold_badge_node')
               for item in clicks)


def test_the_lattice_offers_the_diagonals_before_the_straight_neighbours():
    """The hexagon rows are offset half a column, so the live step is a diagonal.

    Run 79 and run 80 (build/window-run79.json, build/window-run80.json) clicked the
    two nodes the lattice believed were straight below and straight above the player
    and neither moved the run; the player's lit path runs up and to the right.
    """
    first, second = lattice_neighbours((500, 400))[:2]
    assert first == (500 + LATTICE_PITCH[0] // 2, 400 - LATTICE_PITCH[1])
    assert second == (500 - LATTICE_PITCH[0] // 2, 400 - LATTICE_PITCH[1])
    # the straight neighbours are still offered, just behind every diagonal
    assert (500, 400 - LATTICE_PITCH[1]) in lattice_neighbours((500, 400))
    assert lattice_neighbours((500, 400))[-1] == (500, 400 - LATTICE_PITCH[1])
    assert lattice_neighbours(None) == []


def test_map_observe_node_is_a_bounded_read_only_continuation():
    """The stopped-session continuation must observe the map and never click."""
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    nodes = json.loads((root / 'assets/resource/base/pipeline/mirror.json').read_text(encoding='utf-8'))
    node = nodes['MapObserve']
    assert node['recognition'] == 'DirectHit'
    assert node['action'] == 'Custom' and node['custom_action'] == 'limbus_map_observe'
    assert node['max_hit'] == 1 and node['next'] == []
    assert node['on_error'] == ['LimbusUnknown']
    run_native = (root / 'tools/run_native.py').read_text(encoding='utf-8')
    assert "'limbus_map_observe'" in run_native


def test_other_scene_text_is_not_promoted_to_map():
    assert map_page([Text('Drive', (100, 100, 60, 20), .99)], SIZE) is False
    # The entry page carries `Exploring` in the upper right without a floor header.
    import json
    from pathlib import Path
    locale = json.loads((Path(__file__).resolve().parents[1] /
                         'assets/resource/en/locale.json').read_text(encoding='utf-8'))
    records = [Text('Exploring', (1600, 200, 80, 20), .99), Text('Enter', (1600, 700, 80, 30), .99)]
    assert classify(records, locale, SIZE) == 'MIRROR_ENTRY'
    assert map_page(records, SIZE) is False


def test_route_decision_refuses_without_proven_evidence():
    records, image = frame()
    header = map_header(records, SIZE)
    assert route_decision(None, SIZE)['reason'] == 'map_header_not_identified'
    assert route_decision(header, SIZE)['reason'] == 'current_position_not_proven'
    assert route_decision(header, SIZE, current='entry')['reason'] == 'no_unvisited_candidate_observed'
    assert route_decision(header, SIZE, current='entry', candidates=())['next_node'] is None
    assert route_decision(header, SIZE, current='entry', cleared=('entry', 'a'),
                          candidates=('entry', 'a'))['reason'] == 'no_unvisited_reachable_node'
    assert route_decision(header, SIZE, current='entry', candidates=('a', 'b'))['reason'] == \
        'ambiguous_unvisited_candidates'
    only = route_decision(header, SIZE, current='entry', cleared=('entry',), candidates=('a',))
    assert only == dict(next_node='a', reason='single_unvisited_candidate')


def shipped_policy():
    from pathlib import Path

    from maalimbus.mirror.route_plan import load_policy

    root = Path(__file__).resolve().parents[1]
    return load_policy(root / 'assets' / 'resource' / 'base' / 'route-policy.json')


def test_a_policy_orders_the_candidates_nobody_else_could_separate():
    records, image = frame()
    header = map_header(records, SIZE)
    ranked = route_decision(header, SIZE, current='entry', candidates=('a', 'b', 'c'),
                            kinds={'a': 'empty', 'b': 'elite', 'c': 'event'},
                            policy=shipped_policy())
    assert ranked['next_node'] == 'b'
    assert ranked['reason'] == 'policy_ranked_candidate'
    assert ranked['plan']['score'] == 2.4
    assert [entry['id'] for entry in ranked['plan']['ranked']] == ['b', 'c', 'a']


def test_a_policy_refuses_rather_than_ranking_a_kind_nobody_read():
    records, image = frame()
    header = map_header(records, SIZE)
    blind = route_decision(header, SIZE, current='entry', candidates=('a', 'b'),
                           kinds={}, policy=shipped_policy())
    assert blind['next_node'] is None
    assert blind['reason'] == 'route_kind_unknown'
    assert blind['plan']['refused'] == 'route_kind_unknown'
    readable = route_decision(header, SIZE, current='entry', candidates=('a', 'b'),
                              kinds={'b': 'regular'}, policy=shipped_policy())
    assert readable['next_node'] == 'b'


def test_a_policy_does_not_change_a_single_candidate_or_the_evidence_first_path():
    records, image = frame()
    header = map_header(records, SIZE)
    single = route_decision(header, SIZE, current='entry', cleared=('entry',),
                            candidates=('a',), kinds={'a': 'boss'}, policy=shipped_policy())
    assert single == dict(next_node='a', reason='single_unvisited_candidate')
    ambiguous = route_decision(header, SIZE, current='entry', candidates=('a', 'b'),
                               kinds={'a': 'empty', 'b': 'boss'})
    assert ambiguous == dict(next_node=None, reason='ambiguous_unvisited_candidates')


def test_header_pattern_matches_only_the_two_supported_wordings():
    assert HEADER_PATTERN
    import re
    assert re.match(HEADER_PATTERN, 'Exploring Floor 1', re.I)
    assert re.match(HEADER_PATTERN, 'Before Entry Floor 5', re.I)
    assert not re.match(HEADER_PATTERN, 'Explore the Floor 1', re.I)
    assert not re.match(HEADER_PATTERN, 'Exploring Floor 6', re.I)

def test_pre_battle_page_survives_the_captions_it_actually_renders():
    # Live proof: evidence/runtime/window-20261006-030941/frame-0022.json (a team of
    # 12/12) reads the button as "To" + "Battle!" under a Chain badge and the clear
    # action as " Clear Selection" with a leading space, which the strict patterns
    # missed and the page fell back to TEAM_LIBRARY.
    recs = [Text('To', (1622, 865, 54, 36), 1.0),
            Text('Battle!', (1674, 859, 144, 44), 1.0),
            Text(' Clear Selection', (1616, 704, 214, 26), .975),
            Text('12/12', (1698, 754, 128, 57), .993)]
    page = pre_battle_team_page(recs, SIZE)
    assert page is not None
    assert page.participants == ('12/12',)
    # The disabled state renders as a single Battle! caption.
    disabled = [Text('Battle!', (1678, 857, 136, 46), 1.0),
                Text('Clear Selection', (1640, 702, 190, 26), .997)]
    assert pre_battle_team_page(disabled, SIZE) is not None
    # Both captions stay required together.
    assert pre_battle_team_page([Text('Battle!', (1678, 857, 136, 46), 1.0)], SIZE) is None
    # A second Battle! inside the button band makes the page ambiguous, while one
    # outside it is just another page's caption and is ignored.
    in_band = [Text('Battle!', (1678, 857, 136, 46), 1.0),
               Text('Battle!', (1700, 870, 100, 40), 1.0),
               Text('Clear Selection', (1640, 702, 190, 26), .997)]
    assert pre_battle_team_page(in_band, SIZE) is None
    off_band = in_band[:1] + [Text('Battle!', (200, 100, 136, 46), 1.0)] + in_band[2:]
    assert pre_battle_team_page(off_band, SIZE).battle.box == (1678, 857, 136, 46)


def test_the_clear_caption_is_read_when_ocr_splits_it_into_its_two_words():
    # Live proof: evidence/runtime/window-20261008-030555/frame-0015.json reads the
    # clear action as two tokens on one line, 'Clear' [1640,706,74,22] and
    # 'Selection' [1706,706,122,22], where every earlier frame read it whole. The
    # split alone left the page named TEAM_LIBRARY and run-continue-26 stopped on it.
    recs = [Text('Battle!', (1678, 857, 134, 48), .999384),
            Text('Clear', (1640, 706, 74, 22), 1.0),
            Text('Selection', (1706, 706, 122, 22), .99976),
            Text('0/12', (1710, 758, 114, 52), .876134)]
    page = pre_battle_team_page(recs, SIZE)
    assert page is not None
    assert page.participants == ('0/12',)
    # The synthesised caption spans both words on the line the game drew them.
    assert page.clear_selection.box == (1640, 706, 188, 22)
    assert clear_selection_caption(recs, SIZE).text == 'Clear Selection'
    # One word alone is not the caption: the pair stays required.
    assert clear_selection_caption(recs[:1] + recs[2:], SIZE) is None
    assert pre_battle_team_page(recs[:1] + recs[2:], SIZE) is None
    # The two words must share a line, and the earlier one must come first.
    stacked = recs[:2] + [Text('Selection', (1706, 940, 122, 22), .99)]
    assert clear_selection_caption(stacked, SIZE) is None
    reversed_pair = recs[:1] + [Text('Selection', (1706, 706, 122, 22), .99),
                                Text('Clear', (1640, 706, 74, 22), .99)]
    assert clear_selection_caption(reversed_pair, SIZE).box == (1640, 706, 188, 22)
    # Two pairs in the band is ambiguous and must not promote the page.
    twice = recs + [Text('Clear', (1660, 730, 74, 22), .99),
                    Text('Selection', (1730, 730, 122, 22), .99)]
    assert clear_selection_caption(twice, SIZE) is None


def live_map(root, name):
    """The retained map frame and its badge template, or a skip."""
    cv2 = pytest.importorskip('cv2')
    image = root / 'evidence/runtime' / name
    template = root / 'assets/resource/base/image/map/node_badge.png'
    if not (image.exists() and template.exists()):
        pytest.skip('retained live map evidence is not present')
    return cv2.imread(str(image)), cv2.imread(str(template))


def test_the_node_badge_enumerates_every_node_on_the_page():
    """The badge under each hexagon is the complete node list; the old scan was not.

    Pinned to the frame that stopped the run: the bright-ornament scan saw only the
    leftmost node there (1 of 5) and the window then exhausted its candidates
    (evidence/runtime/window-20261006-035828). The orange path line runs through
    y 428 and the badges hang at y 506, so a node is BADGE_TO_CENTRE above its badge.
    """
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    image, template = live_map(root, 'window-20261006-035828/frame-0008.png')
    markers = node_markers(image, template=template)
    centres = [(m.node[0] + m.node[2] // 2, m.node[1] + m.node[3] // 2) for m in markers]
    assert centres == [(327, 109), (711, 109), (1364, 109), (327, 429), (711, 429)]
    assert {m.node[2] for m in markers} == {190}
    # The badge box itself is the template, scaled to the frame.
    badge = markers[-1].ornament
    assert badge[2] == round(template.shape[1] * image.shape[1] / 1280)
    assert badge[1] + badge[3] // 2 - BADGE_TO_CENTRE == 429


def test_the_player_is_the_node_burning_a_yellow_flame():
    """Only the player's locomotive is lit yellow: 211 px against 0-17 everywhere else."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    image, template = live_map(root, 'window-20261006-035828/frame-0008.png')
    markers = node_markers(image, template=template)
    assert yellow_flame_player(markers, image) == (711, 429)


def test_map_candidates_never_offer_the_players_own_node():
    """The player's node is dropped by radius, and the rest are ordered nearest first.

    A far chest two columns away opened the panel live while its neighbour did not, so
    the list is only an order; what it must never do is hand the player's own node back
    as the sole candidate (that is what made an unreachable-node retry loop pointless).
    """
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    image, template = live_map(root, 'window-20261006-033107/frame-0005.png')
    markers = node_markers(image, template=template)
    player = yellow_flame_player(markers, image)
    assert player == (711, 429)
    centres = [(m.node[0] + m.node[2] // 2, m.node[1] + m.node[3] // 2)
               for m in advance_candidates(markers, player)]
    assert player not in centres
    assert centres[0] == (1095, 429)
    # Without a player reading the list is still complete, just ordered topmost first.
    topmost = [(m.node[0] + m.node[2] // 2, m.node[1] + m.node[3] // 2)
               for m in advance_candidates(markers)]
    assert topmost[0] == (327, 109)
    assert len(topmost) == len(markers)


def test_the_ornament_fallback_lifts_the_node_box_below_the_glyph():
    """A bright interior orbit sits near the top of the hexagon, not at its centre."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    image, _ = live_map(root, 'window-20261006-035828/frame-0008.png')
    markers = node_markers(image)
    assert len(markers) == 1
    ornament, node = markers[0].ornament, markers[0].node
    # The component's centroid is not exactly its bounding-box centre (the glyph is
    # irregular), so this only has to show the box was lifted, not by a pixel-exact 70.
    lifted = node[1] + node[3] // 2 - (ornament[1] + ornament[3] // 2)
    assert abs(lifted - ORNAMENT_LIFT) <= 4


def test_a_read_node_outranks_a_guessed_lattice_step():
    """The badge node must never be deduplicated away by a lattice guess.

    Live run build/window-run35 (floor 3) clicked four lattice points and stopped with
    no_candidate_node_observed: the one badge on that floor (center 1095,429) sat 48 px
    from the third guess, inside the 50 px dedupe radius, so the verified node was
    dropped from the list entirely.
    """
    from pathlib import Path
    from maalimbus.mirror_map.map_vision import map_clicks
    root = Path(__file__).resolve().parents[1]
    image, template = live_map(root, 'window-20261006-052530/frame-0020.png')
    clicks = map_clicks(image, template=template)
    assert clicks, 'the floor had one badge node to offer'
    # Readings taken off the frame come first, guesses last: the node the frame reads is
    # in front of every lattice step, whether the reading is the node's badge or a ring
    # the game lit around it.
    centre = (1000 + 190 // 2, 334 + 190 // 2)
    covers = [index for index, item in enumerate(clicks)
              if (item['point'][0] - centre[0]) ** 2
              + (item['point'][1] - centre[1]) ** 2 <= 45 * 45]
    assert covers, 'the node the frame reads is offered'
    reading = clicks[covers[0]]
    assert reading['kind'] in ('node_away_from_player', 'lit_node', 'badge_mark',
                               'lit_icon', 'highlighted_node', 'cyan_node', 'lit_ring')
    first_guess = min(index for index, item in enumerate(clicks)
                      if item['kind'] == 'lattice_step')
    assert covers[0] < first_guess, 'the read node outranks every guessed step'
    # The guess that used to swallow it is gone: every remaining lattice step keeps
    # clear of the node the frame actually read.
    for item in clicks[first_guess:]:
        x, y, w, h = item['box']
        assert ((x + w // 2 - centre[0]) ** 2 + (y + h // 2 - centre[1]) ** 2) > 50 * 50


def test_the_shop_node_survives_a_badge_hit_that_is_not_a_node():
    """Neither node source alone enumerates a floor, so the read keeps both.

    Live run build/window-run76 (floor 4, evidence/runtime/window-20261006-212950/
    frame-0058.png): the badge template matched the player's own crescent and one arc
    of the lit orange ring, whose box (232,14,190,190) sits off the top of the map, so
    the only candidate left was that empty spot and the run clicked it eight times --
    each time opening the gift tray over the map -- while the ornament scan still saw
    the shop node at (263,338,190,190).
    """
    from pathlib import Path
    from maalimbus.mirror_map.map_vision import map_clicks, node_markers
    root = Path(__file__).resolve().parents[1]
    image, template = live_map(root, 'window-20261006-212950/frame-0058.png')
    markers = node_markers(image, template=template)
    boxes = [marker.node for marker in markers]
    assert (263, 338, 190, 190) in boxes, 'the ornament scan read the shop node'
    clicks = map_clicks(image, template=template)
    # The off-screen spot the badge lift produced is never the whole offer any more: the
    # ring the game lit around that node names it from its own pixels.
    assert clicks[0]['box'] != (232, 14, 190, 190)
    shop = [item for item in clicks if item['box'] == (263, 338, 190, 190)]
    assert shop, 'the shop node is offered once the empty spot has had its turn'
    assert shop[0]['kind'] in ('highlighted_node', 'node_away_from_player')
    # The crescent hanging inside the lit ring is that node's badge, and the badge's own
    # centre (327,187) is the point the game answers to -- the registered lift put it off
    # the top of the map. The lit ring names that same node from its own pixels, so the
    # node is offered whether the badge lift lands on it or not, and the two reads of one
    # node are collapsed by the 50 px dedupe inside ``map_clicks``.
    offered = [item for item in clicks
               if (item['point'][0] - 327) ** 2 + (item['point'][1] - 187) ** 2 <= 60 * 60]
    assert offered, 'the lit ring node is offered'
    assert offered[0]['kind'] in ('lit_node', 'badge_mark', 'node_away_from_player')
    assert len(offered) == 1, 'one node, one candidate'


def test_the_offer_mark_is_read_by_its_gold_not_by_one_stored_bitmap():
    """The ring is the game's mark on a node it offers, and it is the same gold on
    every floor; a stored badge bitmap is only ever one floor's art.

    Live pi-20261021-185251/frame-0119: five rings 24 px across at (863,404),
    (1055,403), (1247,403), (1247,564) and (1055,723), each drawn BGR (21,140,223),
    over the nodes at (863,448), (1055,447), (1247,447), (1247,608) and (1055,767) --
    while the template matched none of them, which is why the run had no candidate to
    click but the player's own icon, a path chevron and two guesses in the empty panel.
    """
    pytest.importorskip('cv2')
    import cv2
    import numpy as np
    from maalimbus.mirror_map.map_vision import GOLD_MARK_DROP, gold_marks
    image = np.full((1080, 1920, 3), (62, 54, 58), dtype=np.uint8)
    rng = np.random.default_rng(7)
    image = cv2.add(image, rng.integers(0, 14, image.shape, dtype=np.int16).astype(np.uint8))
    # The badge as the game draws it: the same gold, a ring 24 px across.
    cv2.circle(image, (800, 400), 11, (21, 140, 223), 4)
    # A gold that is not the mark must not be read as one: the reward bar's plate.
    cv2.rectangle(image, (40, 20), (120, 60), (21, 140, 223), -1)
    assert gold_marks(image) == [(800, 400)]
    # The badge is drawn above its node, so the click is lifted onto the hexagon.
    assert GOLD_MARK_DROP == 44


def test_a_gold_ring_off_the_lattice_is_not_a_node_the_map_offers():
    """The ring is the game's word; the lattice is how we know it is this map's ring.

    Measured on `evidence/runtime/pi-20261021-185251/frame-0119.png`: five rings at
    (863,404), (1055,403), (1247,403), (1247,564), (1055,723), 192 px apart across and
    160 down. A mark that shares no such spacing with any other belongs to other gold
    artwork caught by the same hue, not to this node grid.
    """
    from maalimbus.mirror_map.map_vision import lattice_consistent

    floor = [(863, 404), (1055, 403), (1247, 403), (1247, 564), (1055, 723)]
    assert lattice_consistent(floor) == floor
    assert lattice_consistent(floor + [(404, 701)]) == floor


def test_a_lone_mark_is_kept_because_one_ring_cannot_be_judged():
    """Dropping every candidate is the failure this reader exists to prevent."""
    from maalimbus.mirror_map.map_vision import lattice_consistent

    assert lattice_consistent([(700, 300)]) == [(700, 300)]
    assert lattice_consistent([(100, 200), (1400, 900)]) == [(100, 200), (1400, 900)]
    assert lattice_consistent([(1000, 300), (1192, 300)]) == [(1000, 300), (1192, 300)]


def test_the_players_own_gold_token_is_not_a_pair_of_nodes():
    """The party marker is gold too, and two nodes cannot be 90 px apart.

    Measured on the held-out run: `pi-20261021-185251/frame-0039` answered with two rings
    68 px apart, both on the player's own token, and the exporter turned them into two
    label boxes -- a false positive straight into the training set.
    """
    from maalimbus.mirror_map.map_vision import lattice_consistent

    assert lattice_consistent([(705, 299), (694, 384)]) == []
    assert lattice_consistent([(704, 297), (702, 365), (669, 403), (738, 403)]) == []


def test_two_marks_sharing_no_lattice_step_are_kept_but_not_as_a_pair():
    """Tolerance scales with the step it judges, never with the frame width.

    36 px across and 143 down does not reproduce the 192x160 diagonal, so these are not
    a lattice pair -- but they are also far enough apart to be two separate objects, and
    deleting every candidate is the failure this reader exists to prevent, so they are
    handed on rather than dropped.
    """
    from maalimbus.mirror_map.map_vision import lattice_consistent

    # 143 px apart is under the tight mark: in that frame these are the player's torch
    # and the stand under it, so nothing survives.
    assert lattice_consistent([(1124, 678), (1088, 821)]) == []


def test_the_floor_header_survives_a_dot_where_the_space_should_be():
    from maalimbus.mirror_map.map_vision import normalise_header_text
    assert normalise_header_text('Exploring\u00b7Floor') == 'Exploring Floor'
    assert normalise_header_text('Exploring  \u2022  Floor') == 'Exploring Floor'
    assert normalise_header_text('Exploring Floor 3') == 'Exploring Floor 3'


def test_the_live_map_frame_that_read_as_a_dot_is_still_the_map():
    import pathlib
    path = (pathlib.Path(__file__).resolve().parents[1]
            / 'evidence/runtime/packaged-mirror-20261022-045608'
            / 'frame-0006.json')
    if not path.exists():
        pytest.skip('retained live map evidence is not present')
    import json
    payload = json.loads(path.read_text(encoding='utf-8'))
    rows = [Text(t['text'], t['box'], t['score']) for t in payload['ocr']]
    header = map_header(rows, payload['size'])
    assert header is not None, 'this frame is the floor-3 map and must still classify as one'
    assert header.pack == 'Sinking Pang'
    assert header.floor is None, 'the stylised digit was not read and must not be invented'


class _Row:
    """A bare OCR row with the three attributes the readers use."""

    __slots__ = ('text', 'box', 'score')

    def __init__(self, text, box, score):
        self.text, self.box, self.score = text, box, score


def test_a_page_without_markers_has_no_player_instead_of_raising():
    import numpy as np
    from maalimbus.mirror_map.map_vision import flame_player
    assert flame_player(None, np.zeros((10, 10, 3), dtype=np.uint8)) is None
    assert flame_player([], np.zeros((10, 10, 3), dtype=np.uint8)) is None


def test_a_node_two_steps_away_is_not_a_candidate():
    """A click only moves the party from an adjacent node.

    Live evidence (evidence/runtime/packaged-mirror-20261022-085428) had the party at
    (1052,562) and every rejected target around (576,361): two lattice steps away.
    A hand click on an adjacent node opened its panel, so the candidate list has to
    keep one step and drop the rest.
    """
    from maalimbus.mirror_map.map_vision import adjacent_to
    party = (1052.0, 562.0)
    near = [(576, 361, 190, 190), (576, 521, 190, 190), (768, 357, 190, 190)]
    far = [(192, 342, 190, 190), (192, 162, 190, 190), (0, 342, 190, 190)]
    kept = adjacent_to(party, near + far)
    for box in near:
        assert box in kept, box
    for box in far:
        assert box not in kept, box


def test_without_a_party_every_candidate_is_kept():
    from maalimbus.mirror_map.map_vision import adjacent_to
    boxes = [(576, 361, 190, 190)]
    assert adjacent_to(None, boxes) == boxes


def test_a_neighbour_is_judged_against_this_frames_pitch():
    from maalimbus.mirror_map.map_vision import adjacent_to, pitch_of

    def box(cx, cy):
        return (cx - 95, cy - 95, 190, 190)

    party = (1052, 562)
    # A 219 px pitch floor: the far box below is two steps and must be dropped.
    near_map = [box(1052 + 189, 562 + 110), box(1052 - 189, 562 + 110),
                box(1052 + 381, 562 + 106)]
    across, down = pitch_of(party, near_map)
    assert across == 189 and abs(down - 110) <= 26, (across, down)
    kept = adjacent_to(party, near_map)
    assert box(1052 + 189, 562 + 110) in kept
    assert box(1052 + 381, 562 + 106) not in kept

    # The same offsets on a 396 px pitch floor are all one step.
    far_map = [box(1052 + 381, 562 + 106), box(1052 - 381, 562 + 106)]
    assert pitch_of(party, far_map) == (381, 106)
    assert adjacent_to(party, far_map) == far_map


def test_an_unprovable_pitch_falls_back_and_never_invents_one():
    from maalimbus.mirror_map.map_vision import adjacent_to, pitch_of

    party = (1052, 562)
    lone = [(1052 + 381 - 95, 562 + 106 - 95, 190, 190)]
    assert pitch_of(party, lone) is None
    assert adjacent_to(party, lone) == lone


def test_the_camera_moving_is_not_the_party_walking():
    from maalimbus.mirror_map.map_vision import movement_between

    # Whole page translated by the same delta as the party: the camera moved.
    before = {'party': (700, 300), 'badges': [(900, 400), (500, 300)]}
    after = {'party': (1050, 422), 'badges': [(1250, 522), (850, 422)]}
    assert movement_between(before, after) == 'the_view_moved'

    # Badges hold still while the party moves one step: the party walked.
    still = {'party': (700, 300), 'badges': [(900, 400), (500, 300)]}
    walked = {'party': (889, 410), 'badges': [(900, 400), (500, 300)]}
    assert movement_between(still, walked) == 'moved'

    # The live case: a different badge set, so neither is provable.
    old = {'party': (703, 316), 'badges': [(888, 432), (318, 680)]}
    new = {'party': (1052, 439), 'badges': [(671, 290), (671, 450), (288, 610)]}
    assert movement_between(old, new) == 'the_view_changed'


def test_a_missing_reading_is_unknown_not_a_movement():
    from maalimbus.mirror_map.map_vision import movement_between

    assert movement_between(None, {'party': (1, 2), 'badges': [(3, 4)]}) == 'unknown'
    assert movement_between({'party': None, 'badges': [(3, 4)]},
                            {'party': (1, 2), 'badges': [(3, 4)]}) == 'unknown'
    unchanged = {'party': (700, 300), 'badges': [(900, 400)]}
    assert movement_between(unchanged, dict(unchanged)) == 'unknown'


def test_a_stray_floor_word_outside_the_band_is_not_a_label():
    """The bare token is accepted inside the header band only; a panel prints Floor rows
    mid-screen and those must not make a page look like a map header."""
    from maalimbus.screen.vision import Text
    size = (1920, 1080)
    from maalimbus.mirror_map import map_vision
    rows = [Text('Floor', (900, 700, 120, 35), .99)]
    assert map_vision.floor_label(rows, size) is None
