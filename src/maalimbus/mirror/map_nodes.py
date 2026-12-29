"""Which nodes of the map may be pressed, and in which order."""
from __future__ import annotations

import cv2
from types import SimpleNamespace

from ..common.runtime_paths import ROOT
from ..device.native_gestures import frame_coordinates
from ..mirror_map import map_vision
from ..mirror_map.map_vision import (
    NODE_BADGE_TEMPLATE, adjacent_to, cyan_step_boxes, edge_target, map_clicks, map_header)
from ..screen.vision import Text
from .frames import frame_file, frame_for
from .loop_limits import MAP_PROGRESS_CONTROL, REUSE_LIMIT
from .page_facts import step_preference

COL_STEP = 190.0   # lattice pitch across a column, measured within single frames
ROW_STEP = 176.0   # pitch between rows; adjacent rows are offset by half a column


def one_step_from(point, cell, *, col=COL_STEP, row=ROW_STEP, slack=0.30):
    """True when `point` is one lattice step from `cell`.

    The floor is a hex lattice.  The pitches are measured, not inferred: taking every
    pair of gold marks inside single frames of
    `evidence/runtime/packaged-mirror-20261022-063646` (298 marks, 120 frames) the
    difference histogram peaks at dx 190 and 100 (half a column) and dy 0 and 180, so a
    walkable neighbour is either the same row one column away or the adjacent row half a
    column away.  Positions must never be taken modulo anything: the map pans, so the
    lattice has no frame-independent origin.
    """
    dx = abs(float(point[0]) - float(cell[0]))
    dy = abs(float(point[1]) - float(cell[1]))
    same_row = dy <= slack * row and abs(dx - col) <= slack * col
    diagonal = abs(dx - col / 2) <= slack * col and abs(dy - row) <= slack * row
    return bool(same_row or diagonal)


# The party can stand against the header: on a fresh floor 1 the torch sits at y about
# 67 of 1080 (build/ob0.png), so a 0.10 top edge excluded the very thing this guard is
# meant to keep and made `party_point` answer None on a page where the dot was visible.
BOARD = (0.0, 0.02, 0.80, 0.88)   # the map is drawn inside these frame fractions


def party_in_board(image, size=None, *, board=BOARD, hud_bottom=0.84):
    """The party reading, refused when it is not on the board.

    `party_point` alone answered (641, 616) on a 1280x720 map frame -- y 616 of 720 is the
    bottom HUD row -- so every measurement built on it (boss distance, line coverage,
    candidate ranking) was measured from the wrong origin (rounds 55-62).  A reading that
    lands in the HUD band or outside the board is not the party; it is a party card.
    """
    point = party_point(image, board=board)
    if not point:
        return None
    width, height = (size if size else (image.shape[1], image.shape[0]))[:2]
    x, y = float(point[0]) / width, float(point[1]) / height
    left, top, right, bottom = board
    if not (left <= x <= right and top <= y <= min(bottom, hud_bottom)):
        return None
    return point


def party_point(image, *, board=BOARD):
    """The party dot inside the board, or None when no reading lands on it.

    `player_of` returns its best-scoring reading even when that reading is the HUD: two
    live frames prove it -- `evidence/runtime/packaged-mirror-20261025-061838/frame-0001.png`
    (1920x1080) and `evidence/runtime/lattice-probe/zoomed2.png` (1280x720) both answer
    `player_of` with the top-right panel, at (1616,82) and (1077,54), while the torch is
    drawn in the middle of the page.  The board gate then refused those points and
    `candidates_of` refused every candidate with them, which is the 0-click stop of
    2026-10-25.

    So the readings are walked in score order and the first one **inside the board** is
    the party; a frame whose every reading is HUD (or that has none) still answers None,
    because a point outside the board is known to be wrong and inventing one costs clicks.
    """
    if image is None:
        return None
    from ..mirror_map.map_node_geometry import occupied_node
    occupied=occupied_node(image)
    if occupied is not None:return tuple(occupied['party'])
    locomotive=map_vision.locomotive_marker(image)
    if locomotive is not None:return locomotive
    height, width = image.shape[:2]
    left, top, right, bottom = board
    try:
        readings = map_vision.player_readings(image, [])
    except (AttributeError, TypeError, ValueError):
        readings = []
    for point in readings:
        if not point:
            continue
        x, y = float(point[0]), float(point[1])
        if left * width <= x <= right * width and top * height <= y <= bottom * height:
            return point
    try:
        fresh = map_vision.party_point(image)
    except (AttributeError, TypeError, ValueError):
        fresh = None
    if fresh:
        x, y = float(fresh[0]), float(fresh[1])
        if left * width <= x <= right * width and top * height <= y <= bottom * height:
            return fresh
    # 灰度几何兜底（D281）：颜色不参与，只在“某节点上方有一枚竖直细长亮块”时成立。
    # 真值依据 evidence/runtime/packaged-mirror-20261025-075711/frame-0002.png（火苗 663,452）。
    try:
        flame = map_vision.party_from_flame(
            image, [item['box'] for item in map_vision.map_clicks(image)])
    except (AttributeError, TypeError, ValueError):
        flame = None
    if flame is not None:
        return flame
    return None


def next_untried(candidates, tried):
    """Index of the first map candidate this page has not already been asked about.

    The map used to click ``candidates[0]`` for ever: `choice_index` starts at 0 and only
    event pages ever moved it, so a rejected node was retried until the page budget ran
    out instead of trying the next one.  Several nodes are usually offered at once (live
    build/t94-now.png has four), and the user's own reading of it is the right one -- try
    the next destination rather than dying on the first.  ``tried`` holds the boxes this
    page already received a click at, and is emptied by the caller when the page changes,
    so a floor that has advanced starts from the best-ranked node again.
    """
    if not candidates:
        return 0
    def box_of(candidate):
        raw = candidate['box'] if isinstance(candidate, dict) else candidate
        return tuple(int(v) for v in raw)

    seen = {tuple(int(v) for v in box) for box in tried or ()}
    for index, candidate in enumerate(candidates):
        if box_of(candidate) not in seen:
            return index
    return 0


def node_badge_template():
    """The crescent emblem every map node hangs under its hexagon, or None."""
    if not hasattr(node_badge_template, 'cache'):
        path = ROOT / 'assets/resource/base' / NODE_BADGE_TEMPLATE
        node_badge_template.cache = cv2.imread(str(path)) if path.exists() else None
    return node_badge_template.cache


def header_chrome(record):
    """The floor caption and pack line of a MAP page, as boxes no node can occupy.

    The top left of the map page carries the page's own chrome over the artwork, and
    lit glyphs under it come back as nodes (live window-20261012-022147/frame-0021.json:
    a ``lit_icon`` at (278,132,40,40) whose centre sits inside the ``Exploring Floor 1``
    caption). A real node never overlaps those captions.
    """
    if record.get('scene') != 'MAP':
        return []
    texts = [Text(item['text'], tuple(item['box']), item['score'])
             for item in record.get('ocr') or ()]
    header = map_header(texts, record.get('size') or (1920, 1080))
    if header is None:
        return []
    boxes = [list(header.exploring_text.box)]
    if header.pack_text is not None:
        boxes.append(list(header.pack_text.box))
    # Caption digits blink and OCR may split Exploring/Floor. Reserve the
    # visible header panel even when the last glyph's OCR box disappears.
    width,height=record.get('size') or (1920,1080)
    boxes.append([round(width*.02),round(height*.105),round(width*.28),round(height*.105)])
    return boxes


def inside_chrome(box, chrome):
    """True when a candidate box's centre falls inside one of ``chrome``'s boxes."""
    centre = (box[0] + box[2] / 2, box[1] + box[3] / 2)
    return any(item[0] <= centre[0] <= item[0] + item[2]
               and item[1] <= centre[1] <= item[1] + item[3] for item in chrome)


def overlaps(box, other):
    """True when two boxes share any area (used to drop page chrome from the map list)."""
    x, y, w, h = (float(v) for v in box)
    ox, oy, ow, oh = (float(v) for v in other)
    return x < ox + ow and ox < x + w and y < oy + oh and oy < y + h


# The reader's kinds, ordered by how much the game's own marking says about them (D75).
# `bright_lit_icon`/`lit_icon`/`lit_node`/`bright_lit_icon` are the glyph the client
# draws on the step it will accept; the badge tiles are destinations whose click box is
# the tile centre, which is empty space when the node sits on a corner.  Everything
# unranked keeps its place after them rather than being dropped -- a frame that offers
# only tiles must still offer something to try.
# D127: the order is the measured one.  Over the archived corpus
# (`python tools/reports/audit_map_clicks.py`, 506 verdicts, 102 of them naming a kind) the
# acceptance rate is lit_icon 7/22, bright_lit_icon 2/9, gold_badge_node 2/21,
# lit_node 3/31, badge_mark 1/9, lit_ring 0/6, lattice_step 0/3 -- so the bright glyph
# still leads, but a ring or a lattice tile has never once moved the party and may not be
# spent while anything else is on offer.
# `path_node` first: it is the cyan step the page lights up between the party and the next
# node (measured on evidence/runtime/window-20261007-174525/frame-0002.png: hue 94, sat 161,
# fully lit), i.e. the game's own answer to "which node may I take next".
CLICK_KIND_ORDER = ('path_node', 'lit_icon', 'bright_lit_icon', 'gold_badge_node', 'lit_node',
                    'relaxed_node',
                    'badge_mark', 'neutral_outline_candidate', 'node_away_from_player',
                    'lit_ring', 'lattice_step')
# Kinds with no accepted click in the whole archive.  They stay in the ranking (an
# unknown kind must not outrank them) and are dropped before the click when any other
# kind is offered: clicking a tile's centre is clicking the empty floor between nodes.
CLICK_KINDS_WITHOUT_EVIDENCE = ('lit_ring', 'lattice_step')


def box_key(box):
    """A click box as a JSON-safe key: ``"678,353,40,40"``."""
    return ','.join(str(int(v)) for v in list(box)[:4])


def _kind_rank(kind):
    """0 for the marked step, then the tiles; an unknown kind sorts with the tiles."""
    try:
        return CLICK_KIND_ORDER.index(kind)
    except ValueError:
        return len(CLICK_KIND_ORDER)


def order_candidates(boxes, kinds):
    """Rank click boxes by what the reader called them, and drop the never-accepted ones.

    ``kinds`` maps :func:`box_key` to the kind the reader gave that box.  A kind in
    ``CLICK_KINDS_WITHOUT_EVIDENCE`` has never moved the party in the archive, so it is
    dropped when anything else is offered; a frame that offers only such kinds returns an
    empty list on purpose, and the window takes its own no-candidate path (a viewport
    nudge and a re-read) instead of clicking empty floor (D127).
    """
    ordered = sorted(boxes, key=lambda box: _kind_rank(kinds.get(box_key(box))))
    tried = [box for box in ordered
             if kinds.get(box_key(box)) not in CLICK_KINDS_WITHOUT_EVIDENCE]
    return tried


def pending_target(state, plan, *, tries=3):
    """The target to click on the map, reusing a click that has not settled yet (D197).

    Measured on `packaged-mirror-20261025-005408`: 29 map clicks produced 2 accepted, 10
    `superseded` and 10 `unjudged`, and every superseded one was the loop chasing a
    candidate list that had moved on.  A click that has not been answered is not evidence
    that another target is better: while one is pending, click it again (bounded by
    `tries`) and let the page answer before the offer is re-read.

    Measured again on 592 settled clicks (2026-10-25): the first attempt at a target is
    accepted 22% of the time and the **second only 3%** (2 of 74), so a re-send is almost
    always a wasted input.  D197's reuse is therefore capped at one extra attempt (D204).
    """
    pending = (state or {}).get('map_pending')
    if not pending:
        return plan.get('target'), False
    budget = min(int(tries), REUSE_LIMIT)
    if budget <= 0:           # an explicit zero means never reuse
        return plan.get('target'), False
    used = int((state or {}).get('map_retries') or 0)
    if used >= budget:
        state['map_retries'] = 0
        return plan.get('target'), False
    state['map_retries'] = used + 1
    return list(pending), True


def blind_map_boxes(directory, record):
    """Ranked click boxes for a page that looks like a map but was not named as one.

    `candidates_of` refuses a scene that is not `MAP`, and the one screen this matters
    on is the map whose theme pack the reader could not read: the header is there, the
    destinations are drawn, and nothing is offered because the page has no name
    (evidence/runtime/packaged-mirror-20261025-033318: 21 map reads, 0 offers, 0 clicks).
    So this reader skips the name and the adjacency filter -- the party is often what
    could not be read in the first place -- and keeps only the page's own chrome out.
    The order is the reader's own kind rank, which is all the frame can say.
    """
    image, name = frame_for(directory, record)
    if image is None:
        return []
    clicks = map_clicks(image, template=node_badge_template())
    chrome = header_chrome(record)
    if chrome:
        clicks = [item for item in clicks if not inside_chrome(item['box'], chrome)]
    clicks = [item for item in clicks if not overlaps(item['box'], frame_coordinates(MAP_PROGRESS_CONTROL,(image.shape[1],image.shape[0])))]
    kinds = record.setdefault('map_candidate_kinds', {})
    for item in clicks:
        kinds.setdefault(box_key(item['box']), item.get('kind'))
    # Distance beats kind here: on the frame this reader exists for
    # (evidence/runtime/packaged-mirror-20261025-035558/frame-0019.png, party read at
    # (861,209)) the nearest marker is the step the player can take, while the kind
    # order put a marker two hops away first -- so the run clicked a shop it could not
    # reach and three empty tiles, and never tried the adjacent node.
    party = party_point(image)
    steps = []
    if party is not None:
        try:
            from ..mirror_map.map_vision import cyan_step_boxes
            steps = cyan_step_boxes(image, party)
        except (ImportError, ValueError):
            steps = []
        order = {tuple(box): index
                 for index, box in enumerate(rank_by_distance([list(i['box']) for i in clicks], party))}
        clicks.sort(key=lambda item: order[tuple(list(item['box']))])
    else:
        clicks.sort(key=lambda item: _kind_rank(item.get('kind')))
    # The outlined step comes first: it is the one the game is offering, and the badge
    # reader does not see it at all (D240).
    ranked = [step for step in steps]
    seen = {tuple(step) for step in ranked}
    for item in clicks:
        box = [int(v) for v in item['box']]
        if tuple(box) in seen:
            continue
        if any(abs(box[0] - s0) < 30 and abs(box[1] - s1) < 30 for s0, s1, _w, _h in ranked):
            continue  # the same node, already listed by its outline
        ranked.append(box)
        seen.add(tuple(box))
    return ranked


def rank_by_distance(boxes, party):
    """Nearest first: the step the player can actually take is the closest one."""
    if party is None:
        return list(boxes)
    def _gap(box):
        return ((box[0] + box[2] / 2 - party[0]) ** 2
                + (box[1] + box[3] / 2 - party[1]) ** 2)
    return sorted(boxes, key=_gap)


def party_probe(directory, record):
    """Read the party from the frame this run just recorded, and say what happened.

    Never raises and never sends input: it exists so "the agent said null" and "the
    package can read this frame" stop being one sentence (D286).
    """
    try:
        import cv2
        from ..mirror_map.map_vision import party_point
        path = frame_file(directory).with_suffix('.png')
        image = cv2.imread(str(path))
        if image is None:
            return {'read': False, 'reason': 'the_frame_png_is_not_readable'}
        point = party_point(image)
        return {'read': point is not None, 'point': list(point) if point else None,
                'size': [int(image.shape[1]), int(image.shape[0])],
                'channels': int(image.shape[2]) if image.ndim == 3 else 1,
                'reason': 'the_same_frame_read_here'}
    except Exception as error:  # noqa: BLE001 - a probe must never end a run
        return {'read': False, 'reason': 'probe_failed:%s' % type(error).__name__}


def party_anchor_gap(party, candidates):
    """Why this frame offers no reachable node, or None when it does (D285).

    A frame whose party cannot be read produces an empty candidate list, and the run
    then stops as `no_candidate_node_observed` -- a message about nodes for a failure
    about the party.  Naming the gap where it happens keeps the two apart.
    """
    if party is not None:
        return None
    return 'no_candidate' if not (candidates or ()) else 'no_party'


def party_anchor_source(record):
    """Where the geometry anchor came from, as one of three words.

    Every downstream decision (adjacency, the lattice, centring) starts at the party,
    and until now the journal could not say whether that point was *read* this frame,
    *carried* from the last frame that read it (D266), or *absent* -- so two rounds of
    measurements were taken on an anchor whose provenance was unknown (m18391/m18406).
    This is the field that makes the question answerable; it is derived from the record
    that `candidates_of` already writes, so it cannot disagree with it.
    """
    source = record.get('map_party_source')
    if source in ('read', 'carried', 'none'):
        return source
    if record.get('map_party_from_cache'):
        return 'carried'
    if record.get('map_candidates_refused'):
        return 'none'
    return 'read' if record.get('map_party') else 'none'


def _far_apart(first, second, *, share=1.0):
    """Are two map targets a different decision, or the same tile re-estimated?

    D337 replaced a reused pending target whenever its box key differed, because a
    reuse had once sent a click three tiles from the intent.  `-191421` showed the
    other half of that rule: the planner alternated between two neighbours 160 px
    apart, so every frame "replaced" the last one and no click ever settled.  A
    replacement now has to move at least one tile (``share=1.0`` of the smaller box's
    side) to be treated as a different decision.
    """
    first, second = list(first or ()), list(second or ())
    if len(first) >= 4 and len(second) >= 4:
        side = min(first[2], first[3], second[2], second[3])
        dx = (first[0] + first[2] / 2.0) - (second[0] + second[2] / 2.0)
        dy = (first[1] + first[3] / 2.0) - (second[1] + second[3] / 2.0)
        return (dx * dx + dy * dy) ** 0.5 >= side * share
    return box_key(first) != box_key(second)


def party_on_a_node(party, boxes, *, share=1.2):
    """Whether the party reading stands on a node, i.e. is a plausible anchor.

    The board gate alone is not enough: live `packaged-mirror-20261025-075247` read the
    party at (162, 430) of 1920x1080 -- inside the board fractions, so every gate passed --
    while the nodes were elsewhere, the adjacency filter then emptied the candidate list
    and the run ended `no_candidate_node_observed`.  The party never stands between nodes;
    it stands on one, so a reading with no node within a fraction of a node's own side is
    not the party and must travel the `carried` / `none` path instead of anchoring geometry.

    ``share`` is the fraction of the box side used as the reach, so the rule is expressed
    in the reader's own units (the boxes it found) and not in pixels of one screen size.
    """
    if not party or not boxes:
        return False
    px, py = float(party[0]), float(party[1])
    for box in boxes:
        try:
            x, y, w, h = [float(v) for v in box[:4]]
        except (TypeError, ValueError):
            continue
        cx, cy = x + w / 2.0, y + h / 2.0
        reach = max(8.0, share * max(w, h))
        if ((px - cx) ** 2 + (py - cy) ** 2) ** 0.5 <= reach:
            return True
    return False


def node_sized_boxes(clicks, *, width, floor_share=0.05):
    """A click must land on a node, and a node is a big box.

    Live `packaged-mirror-20261031-131917` clicked 42 times and was accepted 3: every
    target was a 40x40 box (`neutral_outline_candidate`, `lit_ring`), i.e. the ornament
    drawn on a node rather than the node.  The node itself is `0.10 * width` across
    (190 px at 1920).  So: keep only boxes at node scale, and when a frame offers
    nothing but small boxes, grow those to node size around their own centre instead
    of clicking the ornament.
    """
    sizes = [int(item['box'][2]) for item in clicks]
    widest = max(sizes) if sizes else 0
    min_side = max(48, int(round(float(floor_share) * float(width))))
    kept = [item for item in clicks if int(item['box'][2]) >= min_side]
    expanded = 0
    info = {'min_side': min_side, 'widest': widest, 'kept': len(kept), 'expanded': 0}
    # A small box the page itself draws is the next step, not an ornament (D436).  Live
    # A/B on one frame: a 40x40 `lit_ring` at the tile centre opened the node preview
    # (frame diff 11.16) while the 190px gold badge did nothing (0.13).  Dropping the
    # ring for being small is what left the loop with only the badge to press.
    page_drawn = ('lit_ring', 'chevron_target', 'highlighted_node', 'cyan_node', 'path_node',
                  'bright_lit_icon','lit_icon')
    grown_from_small = []
    side = max(min_side, int(round(0.10 * float(width))))
    for item in clicks:
        if int(item['box'][2]) >= min_side or item.get('kind') not in page_drawn:
            continue
        x, y, w, h = [int(v) for v in item['box']]
        cx, cy = x + w // 2, y + h // 2
        point = item.get('point') or (cx, cy)
        grown_from_small.append(dict(item, box=[cx - side // 2, cy - side // 2, side, side],
                                     point=(int(point[0]), int(point[1])),
                                     grown_from='small'))
    if grown_from_small:
        kept = kept + grown_from_small
        info['grown_from_small'] = len(grown_from_small)
        info['expanded'] = len(grown_from_small)
    if not kept and clicks:
        side = widest if widest >= min_side else max(min_side, int(round(0.10 * float(width))))
        for item in clicks:
            x, y, w, h = [int(v) for v in item['box']]
            cx, cy = x + w // 2, y + h // 2
            point = item.get('point') or (cx, cy)
            kept.append(dict(item, box=[cx - side // 2, cy - side // 2, side, side],
                             point=(int(point[0]), int(point[1]))))
            expanded += 1
        info['expanded'] = expanded
    info['kept'] = len(kept)
    return kept, info


DECORATION_KINDS = ('lattice_step', 'badge_mark', 'node_away_from_player',
                    'neutral_outline_candidate', 'relaxed_node')


def guess_candidates(image, clicks, *, kinds=None):
    """The nodes a frame marks even when the party cannot be read.

    A gold badge sits on a node the game will accept one step later.  Without a party the
    loop used to answer "no candidates" and stop, which is right for a *click* and wrong
    for a *read*: live `packaged-mirror-20261031-133626` offered six of them on every MAP
    frame for ten minutes and walked nowhere.  So the badges become candidates, nearest to
    the frame's centre first, and the caller records that they were guessed.
    """
    wanted = {'gold_badge_node', 'lit_ring', 'lit_node', 'chevron_target',
              'highlighted_node', 'cyan_node'}
    height, width = image.shape[:2]
    centre = (width / 2.0, height / 2.0)
    rows = []
    for item in clicks or ():
        kind = item.get('kind')
        if kinds is not None:
            kind = kinds.get(kind, kind)
        if kind not in wanted:
            continue
        box = [int(v) for v in item['box'][:4]]
        if box[2] < 96 or box[3] < 96:
            continue
        rows.append((abs(box[0] + box[2] / 2 - centre[0]) + abs(box[1] + box[3] / 2 - centre[1]), box))
    rows.sort(key=lambda pair: pair[0])
    return [box for _, box in rows]


def _board_key(boxes):
    """A fingerprint of the board's own boxes, so a carried answer cannot outlive a change."""
    return sorted(tuple(int(v) for v in (item.get('box') if isinstance(item, dict) else item)[:4])
                  for item in (boxes or ()))


def _same_board(record, board):
    if board is None:
        return False
    return _board_key(record.get('map_candidates') or []) == board


def train_distance_ok(point, party, side, *, low=0.8, high=1.6):
    """Is this extrapolation where its own formula says it must be? (D413)

    ``train_next_point`` answers ``party + 2 * (head - party)``: the *direction* is read off
    the head marker and the *distance* is fixed at twice that.  So the result belongs one to
    two steps away, whatever the zoom, the theme or the resolution -- that is algebra, not a
    tuned constant.  Live `-181512` answered (293,796) for a party at (863,456): 910 px,
    nearly five steps, which means the thing it called a head marker was not one.  The
    formula stays as it is; this check rejects the *input*.
    """
    if point is None or party is None or not side:
        return True
    distance = abs(float(point[0]) - float(party[0])) + abs(float(point[1]) - float(party[1]))
    return float(low) * side <= distance <= float(high) * side


def train_distance_bounds(side):
    """The window `train_next_point` must land in, given this frame's step (D414)."""
    return 0.8 * float(side), 1.6 * float(side)


def _promote_lead(ordered, record):
    """Put the mechanism the step table prefers first (D404/D409).

    Called after every mechanism has recorded its answer — the table cannot be
    consulted before the train extrapolation exists, which is what made one step
    alternate between two tiles.
    """
    # One owner for "who goes first" (D404): the three mechanisms only record their answer,
    # this table decides which one leads, and everything else keeps the order it had.
    _source, _lead = step_preference(record)
    if _lead is not None:
        # `train_next` synthesises its box from the extrapolated point (side = 0.10 width),
        # so it never equals a detected box to the pixel: match by centre, not by corners
        # (live `-172710` had lead None on every frame while train_next was present).
        _lead_cx = float(_lead[0]) + float(_lead[2]) / 2.0
        _lead_cy = float(_lead[1]) + float(_lead[3]) / 2.0
        _tol = max(float(_lead[2]), 190.0) / 2.0

        def _same(box):
            return (abs(float(box[0]) + float(box[2]) / 2.0 - _lead_cx) <= _tol
                    and abs(float(box[1]) + float(box[3]) / 2.0 - _lead_cy) <= _tol)

        _hit = [box for box in ordered if _same(box)]
        _distances = [int(abs(float(box[0]) + float(box[2]) / 2.0 - _lead_cx)
                          + abs(float(box[1]) + float(box[3]) / 2.0 - _lead_cy))
                      for box in ordered]
        # Record the miss as loudly as the hit: three rounds went into guessing why lead
        # stayed None while the list it searched was never printed (D407).
        record['map_step_lead'] = {
            'source': _source,
            'lead': [int(v) for v in _lead[:4]],
            'ordered': len(ordered),
            'hit': bool(_hit),
            'nearest_px': min(_distances) if _distances else None,
            'centres': [[int(float(box[0]) + float(box[2]) / 2.0),
                         int(float(box[1]) + float(box[3]) / 2.0)]
                        for box in ordered[:6]],
        }
        if _hit:
            ordered = _hit[:1] + [box for box in ordered if box is not _hit[0]]
            record['map_step_lead']['box'] = [int(v) for v in _hit[0][:4]]
        else:
            # The arrow is the game's own "next step is this way", and the adjacency filter
            # is our inference: when they disagree the game wins, so the lead is appended
            # even if `ordered` never contained it (live `-173218`: ordered 1, lead 352 px
            # away).  `added` keeps "it was already there" apart from "we put it there".
            ordered = [_lead] + [box for box in ordered]
            record['map_step_lead']['added'] = True
            record['map_step_lead']['box'] = [int(v) for v in _lead[:4]]
    # The warm bracket is a *node type*, not the step the game has selected: the operator
    return ordered


def _on_axis(box, party, axis, *, share=0.5):
    """Whether ``box`` sits inside the cone the page's arrow points into."""
    cx, cy = box[0] + box[2] / 2.0, box[1] + box[3] / 2.0
    dx, dy = cx - party[0], cy - party[1]
    length = (dx * dx + dy * dy) ** 0.5
    if length < 1e-6:
        return True
    cos = (dx * axis[0] + dy * axis[1]) / (length * ((axis[0] ** 2 + axis[1] ** 2) ** 0.5))
    return cos >= share


def _connected_candidates(look):
    """The nodes joined to the train by a drawn track, when the page shows them."""
    if look.alternatives:
        # Measurement returns all independently supported bodies. Keep selection
        # in this planner consumer, using its existing nearest-step preference.
        look.alternatives=sorted(look.alternatives,key=lambda row:
            (_kind_rank(row.get('candidate_kind','lit_ring')),row['step']))
        # Events first where the map offers one (the player's rule, 2026-12-10): a
        # node without a coin badge is not a fight (map_node_kinds).
        from maalimbus.mirror import event_score
        from maalimbus.mirror_map import map_node_kinds
        try:
            weights=event_score.load_policy(ROOT/'assets/resource/base')['map_node']
        except (OSError,ValueError):
            weights=None
        look.alternatives,node_kinds=map_node_kinds.order(look.alternatives,look.image,weights)
        for row,kind in zip(look.alternatives,node_kinds):
            row['node_kind']=kind
        connected=look.alternatives[0];look.boxes=[row['target'] for row in look.alternatives]
        box = connected['target']
        look.record.update(map_connected_step=connected, map_party=connected['party'],
                      map_party_source='locomotive', party_node=connected['party'],
                      map_seen_node=True,
                      map_frame_seen=dict(image=look.name, size=list(look.image.shape[:2]),
                                          party=connected['party']),
                      map_connected_alternatives=look.alternatives,
                      map_candidate_kinds={box_key(row['target']):row.get('candidate_kind','lit_ring')
                                           for row in look.alternatives},
                      map_step_reach=dict(step=max(row['step'] for row in look.alternatives),
                                          reach=round(1.25 * max(row['step'] for row in look.alternatives)),
                                          source='measured_connected_segment', before=len(look.boxes), after=len(look.boxes)),
                      map_candidate_scores=[dict(box=row['target'],kind=row.get('candidate_kind','lit_ring'),final_rank=i+1,
                          policy='no_coin_event_first_then_kind_then_nearest_step',distance_px=row['step'],
                          node_kind=row.get('node_kind'),
                          **{k:row[k] for k in ('warm_share','saturated_share','bright_share') if k in row})
                          for i,row in enumerate(look.alternatives)])
        return look.name, look.boxes
    return None


def _read_party(look):
    """Where the party stands, and which picture and reading said so."""
    look.party, look._party_source = map_vision.party_tracked(look.image, look.previous_party)
    if look._party_source == 'tracked':
        look.record['map_party_source'] = 'tracked'
    # `-154351` answered `adjacency {before: 1, after: 1}` and `offered 0` together, and
    # `party_snap_failed` never fired: the list had already been emptied by the
    # `fallback_party is None` return, while the step's own anchor read (1091,252) was on
    # the same frame.  So the two readings disagree and this line says which way: `read`
    # is this function's own reading, `fallback` is what the caller handed over, and
    # `size` names the frame it was read from (D319).
    _read_party = None if look.party is None else [int(v) for v in look.party]
    look.record['map_party_in_candidates'] = {
        'read': _read_party,
        'size': [int(look.image.shape[1]), int(look.image.shape[0])],
        'fallback': None if look.fallback_party is None else [int(v) for v in look.fallback_party]}
    # Which picture and which size this process read (D310).  Live `-150912` shows
    # `record_party: None` while the repository, on the same run's archived frame, answers
    # (1091,252) -- the reader itself has been proven right at 720p and 1080p, so the only
    # remaining variable is the input: this line names it.
    look.record['map_frame_seen'] = {'image': look.name,
                                'size': [int(v) for v in look.image.shape[:2]],
                                'party': None if look.party is None else [int(v) for v in look.party]}
    # The chevron the page draws is its own statement of which step it will accept,
    # and every reading of it needs the party: this caller never passed it, so
    # `chevron_target` was answered None for its whole life and the ranking fell back
    # to distance (live `-135349`: nine clicks at a node the page never accepted, with
    # an arrow one tile away).  The party is read for the adjacency filter anyway (D299).
    # A party cannot move more than a step between two frames, and that is a kinematic
    # limit rather than a geometric one: live `-182829` frame 2 read (489,326) on blank
    # screen while the flame was still at (860,210) -- 530 px, 2.8 steps -- and every
    # candidate was then filtered against that point (D415/D416).  The previous centre is
    # the better answer when the new reading is impossible; without one there is nothing to
    # compare against and the reading stands.
    _previous_party = look.record.get('party_node')
    if look.party is not None and _previous_party is not None:
        _jump_limit = 0.12 * look.image.shape[1]
        _jump = abs(float(look.party[0]) - float(_previous_party[0])) + abs(
            float(look.party[1]) - float(_previous_party[1]))
        if _jump > _jump_limit:
            look.record['party_jumped'] = {'read': [int(v) for v in look.party],
                                      'previous': [int(v) for v in _previous_party],
                                      'jump': int(_jump), 'limit': int(_jump_limit)}
            look.party = (float(_previous_party[0]), float(_previous_party[1]))


def _read_nodes(look):
    """The nodes the page offers and the one the party stands on."""
    look.clicks = map_clicks(look.image, template=node_badge_template(), player=look.party)
    look.record['map_native_glyphs']=[item['native_glyph'] for item in look.clicks if item.get('native_glyph')]
    look.record['map_filter_funnel'] = {'raw': len(look.clicks)}   # D410: 真漏斗，每一层记一次
    # A reading has to be on the board the game drew, and the board is exactly the boxes
    # `map_clicks` found -- not a fraction of the screen.  Live `-165116` read the flame at
    # (862,552) while `glow_point` answered (860,209): the grey decoration above the
    # lattice, inside the old 0.10-0.90 h band.  The boxes do not lie (D390).
    if look.party is not None and not map_vision.inside_lattice(look.party, look.clicks):
        look.record['party_outside_lattice'] = {'party': [int(look.party[0]), int(look.party[1])],
                                           'boxes': len(look.clicks)}
        look.party = None
        look.clicks = map_clicks(look.image, template=node_badge_template(), player=None)
    # The party stands on a node and the node does not move, so the reading is only needed
    # once: snap it to that node's centre and keep the centre until the loop actually
    # walks.  Without this the board's 17 fixed boxes get a different "nearest" answer
    # every frame (D393).
    _nearest_px = None
    if look.party is not None and look.clicks:
        def _centre(item):
            box = item.get('box') if isinstance(item, dict) else item
            return (box[0] + box[2] / 2.0, box[1] + box[3] / 2.0)
        _nearest_px = min(int(abs(look.party[0] - _centre(item)[0])
                             + abs(look.party[1] - _centre(item)[1])) for item in look.clicks)
    if look._party_source=='locomotive' and look.party is not None:
        _confirmed=look.party
        look.record['map_locomotive_anchor']=list(look.party)
    else:
        look.party, _confirmed = map_vision.lock_party_to_node(
            look.party, look.clicks, previous=look.record.get('party_node'))
    look.record['party_node'] = list(_confirmed) if _confirmed else None
    look.record['party_nearest_px'] = _nearest_px
    look.record['map_seen_node'] = True


def _drop_decorations(look):
    """Drawings and page buttons are framed like nodes but cannot be walked to."""
    # 节点上画着装饰，装饰也是框：实跑 `-135856` 的 22 次点击里绝大多数 target 是
    # `lattice_step`（装饰），距离我方 297-485 px（1.5-2.5 格），点了页面不动。
    # 只保留“节点语义”的读法，装饰留给 `guess_candidates` 之外的分析。
    _real = [item for item in look.clicks if item.get('kind') not in DECORATION_KINDS]
    if _real:
        look.clicks = _real
    look.record['map_filter_funnel']['after_decoration'] = len(look.clicks)

    # D331: what the drawn line says, recorded before any decision uses it.  The share of lit
    # pixels along the segment is the only reading that separates a connected tile from a bare
    # one on this screen (median grey 4, p90 22), so it is measured here and kept next to the
    # party the step already records.
    _party_for_line = look.party if look.party is not None else look.fallback_party
    if _party_for_line is not None:
        look.record.setdefault('map_lattice', {})['line_step'] = map_vision.neighbour_by_line(
            look.image, _party_for_line, [list(item['box']) for item in look.clicks])
    chrome = header_chrome(look.record)
    if chrome:
        look.clicks = [item for item in look.clicks if not inside_chrome(item['box'], chrome)]
    # The map page's own progress button is warm and framed like a node, so it was offered
    # as a destination -- and because opening it dims the board, the party reading moved and
    # the click was booked `accepted` (evidence/runtime/packaged-mirror-20261023-050219:
    # the only two acceptances are target=[1780,8,128,104], the progress button, while all
    # six real nodes came back `rejected`).  A control is never a destination.
    look.clicks = [item for item in look.clicks if not overlaps(item['box'], frame_coordinates(MAP_PROGRESS_CONTROL,(look.image.shape[1],look.image.shape[0])))]


def _keep_reachable(look):
    """Only a node one step from the party can move it; note what each box is."""
    # Only a node one step from the party can move it.  Without this filter the list
    # was ordered but unconstrained, so runs kept clicking nodes two or more steps out
    # and every verdict came back `rejected` while the party stood still
    # (evidence/runtime/packaged-mirror-20261022-085428: party (1052,562), targets from
    # (576,361) outward).  If the party cannot be read the list is left whole, because
    # an unread party must not leave the run with nothing to try.
    if (look.party is not None and look._party_source!='locomotive'
            and not party_on_a_node(look.party, [item['box'] for item in look.clicks])):
        # Inside the board is not the same as on a node (D280): the live reading
        # (162, 430) passed every fraction gate and then emptied the candidate list.
        look.record['map_party_rejected'] = [int(v) for v in look.party]
        # A refused reading is the node's own marker a constant offset away (D306), so the
        # row it belongs to is adopted instead of dropping the anchor altogether.
        snapped = map_vision.nearest_centre(look.party, [item['box'] for item in look.clicks])
        if snapped is None:
            # When the row snap also fails the anchor is dropped, and a dropped anchor is
            # what empties the candidate list -- `-154148` answered `adjacency {after: 1}`
            # and `map_nodes_offered {offered: 0}` together, and this branch is the only
            # place between them.  How far the nearest box actually was decides whether
            # that drop is right or whether the snap rule is too strict (D318), so the
            # measurement is written here instead of being inferred later.
            nearest = None
            for item in look.clicks:
                box = item['box']
                gap = max(abs(box[0] + box[2] / 2 - look.party[0]),
                          abs(box[1] + box[3] / 2 - look.party[1]))
                if nearest is None or gap < nearest[0]:
                    nearest = (gap, [int(v) for v in box])
            look.record['party_snap_failed'] = {
                'read': [int(v) for v in look.party],
                'nearest_px': None if nearest is None else int(round(nearest[0])),
                'nearest_box': None if nearest is None else nearest[1]}
            look.party = None
        else:
            look.record['party_snapped'] = {'read': [int(v) for v in look.party],
                                       'snapped': [int(v) for v in snapped]}
            look.party = snapped
    # The verdict that follows this click must carry the same party the candidates
    # were filtered against; nothing else records it (see `_map_verdict`).
    # D147: `party_point` can answer with an array, and `if party` on an array is a
    # ValueError, not a truth test.  Measured 2026-10-24
    # (packaged-mirror-20261024-155435): the run ended with "The truth value of an
    # array with more than one element is ambiguous" one event after its first read.
    party_source=('locomotive' if look._party_source=='locomotive' and look.party is not None
                  else 'read' if look.party is not None else 'none')
    # Perception and click targets have different scales. A unique 40px native
    # party mark remains an anchor even when node_sized_boxes drops ornaments
    # from the 190px destination targets. Multiple marks do not name one party.
    lit_boxes=[item['box'] for item in look.clicks if item.get('kind')=='lit_node']
    if len(lit_boxes)==1:
        lit_box=lit_boxes[0]
        lit_centre=(int(lit_box[0])+int(lit_box[2])//2,
                    int(lit_box[1])+int(lit_box[3])//2)
        if look.party is None:
            look.party=lit_centre;party_source='lit_node'
        elif abs(int(look.party[0])-lit_centre[0])+abs(int(look.party[1])-lit_centre[1])<=60:
            look.party=lit_centre;party_source='lit_node_refined'
    look.record['map_party'] = [int(v) for v in look.party] if look.party is not None else None
    look.record['map_party_source'] = party_source
    look.clicks, _size = node_sized_boxes(look.clicks, width=look.image.shape[1])
    look.record['map_click_size'] = dict(_size)
    look.boxes = [list(item['box']) for item in look.clicks]
    # The kind the reader gave a box never reached the journal, so a verdict could say
    # which box was refused but not what the reader thought it was -- and `map_clicks`
    # returns nine kinds across the archive (`gold_badge_node`, `lattice_step`,
    # `lit_icon`, `bright_lit_icon`, `lit_ring`, ...).  A click that lands and a click
    # that does nothing differ by kind, and that is the question the next run has to
    # answer (D75).  The kind travels on the record the same way the party does.
    # Keyed by the box as text, not as a tuple: this dict travels into the loop's state
    # and the final result, and a tuple key makes `json.dumps` raise
    # `TypeError: keys must be str, int, float, bool or None, not tuple` -- live run
    # `packaged-mirror-20261023-233056` ended with `callback_failed` for exactly that.
    look.record['map_candidate_kinds'] = {box_key(box): item.get('kind')
                                     for box, item in zip(look.boxes, look.clicks)
                                     if item.get('kind')}


def _without_party(look):
    """No party was read: say what the page did show."""
    if look.party is None:
        # No party, no adjacency, no click.  Every frame of
        # `evidence/runtime/packaged-mirror-20261022-090550` read None while the board
        # band stopped short of where the party stood, and the "unread party filters
        # nothing" fallback then let the loop spend six clicks on nodes two steps away.
        # A frame that cannot say where the party is must say so, not guess -- and it
        # must say *which* reading failed: live
        # `evidence/runtime/packaged-mirror-20261025-061838/frame-0001.png` read 8
        # candidates (6 gold badges) with the party unreadable, and the run died with
        # `no_candidate_node_observed`, which points at the nodes and not at the party.
        if look.fallback_party is None:
            # ... but a frame with a gold badge on it is a frame that says where a walkable
            # node is, and refusing every candidate there is how `-133626` spent 600 s on
            # the first floor: 27 frames offered 6 gold badges each and answered 0
            # candidates.  The badge is the game's own mark for a node reached with one
            # step, so it is a guess with evidence, and the guess is journalled as such.
            _guess = guess_candidates(look.image, look.clicks)
            look.record['map_candidates_refused'] = {'party': None, 'read': len(look.clicks),
                                                'guessed': len(_guess)}
            if _guess:
                look.record['map_candidate_kinds'] = {box_key(b): 'guessed_badge' for b in _guess}
                return look.name, _guess
            return look.name, []
        # The party does not teleport inside one floor, so a frame that cannot read it is
        # not a frame without a party: the last point the same floor produced is the best
        # evidence there is, and it is journalled as such (D266).
        look.party = tuple(int(v) for v in look.fallback_party)
        look.record['map_party'] = [int(v) for v in look.party]
        look.record['map_party_from_cache'] = True
        look.record['map_party_source'] = 'carried'
    return None


def _measure_steps(look):
    """Bosses apart, the drawn edge, and the distance between two nodes on this frame."""
    # Which box the loop tries first is a policy, and the reader has already said what
    # each box is.  `map_clicks` claims in its own docstring that the marked step comes
    # first, but it returns the 190x190 badge tiles before the bright glyph, and a tile's
    # centre is often the empty floor between two nodes: live run
    # `packaged-mirror-20261023-232612` clicked `gold_badge_node` twice and the map
    # refused both (`the_page_stayed_on_the_map_after_the_click`), while the one
    # `bright_lit_icon` box was never reached because it sat fourth in the list.  The
    # bright glyph is the game's own "this is the step it will accept" mark, so it goes
    # first; the tie inside a rank keeps the reader's order.
    # D127: rank by what the reader called the box and drop the kinds that have never
    # moved the party.  An empty list is a verdict: the window nudges the view instead.
    look.boss_boxes = [list(item['box']) for item in look.clicks if item.get('kind') == 'boss_node']
    walkable = [box for box in look.boxes if list(box) not in look.boss_boxes]
    # The room that ends the floor is drawn beside the last node, not on the ring the
    # player can already reach: the band filter is right for ordinary nodes and wrong for
    # it (measured 2026-10-25: boss centre 711 px from the player against far=430), so the
    # boss keeps its place after the ordered walk rather than being dropped with the rest.
    look.kinds = look.record['map_candidate_kinds']
    look.bosses = [box for box in walkable if look.kinds.get(box_key(box)) == 'boss_node']
    look.rest = [box for box in walkable if box not in look.bosses]
    # The drawn edge names the step the page will accept (D277): the lit segment leaving
    # the party is the game's own statement about which node is reachable, and it is the
    # one adjacency signal that does not depend on the zoom -- `pitch_of` answers None on
    # both retained fixtures, so the distance band kept a two-step box on the 192 px zoom
    # while the same 385 px is one step on the 384 px zoom.
    look.edge = edge_target(look.image, look.party, look.rest or walkable)
    if look.edge is not None:
        look.record['map_edge_target'] = [int(v) for v in look.edge[:4]]
    # The lattice's own step, measured on this frame (D314).  `adjacent_to` falls back to the
    # constant STEP_CENTRES when it cannot measure, and a page whose zoom changed then looks
    # like "no neighbour at all": live `-152830` answered party (1091,252) and candidates 0
    # on four MAP frames, while the same reader gave four candidates on the previous run's
    # zoom.  Recording the measurement is what turns that from a mystery into a number.
    measured = map_vision.pitch_of(look.party, [box for box in (look.rest or walkable)])
    look.record['map_lattice'] = {'pitch': None if measured is None else [int(v) for v in measured],
                             'step_fallback': measured is None,
                             'boxes': len(look.rest or walkable)}
    # The page draws the step it will accept, so when that reading lands the list is cut to
    # the one box it names (D313).  Measured on `-152516`: the party's own tile centre is
    # (1247,264), and the loop spent 14 clicks on (863,264) -- two steps out -- and
    # (1458,264) -- adjacent but with no edge drawn to it, every one `rejected`.  A reading
    # that is empty keeps the old behaviour; nothing is lost when the page says nothing.
    look.record['map_filter_funnel']['before_pick'] = len(look.rest or walkable)


def _pick_steps(look):
    """Cut the list to the steps the page will accept."""
    picked = look.rest
    if look.edge is not None:
        near = [box for box in look.rest
                if abs((box[0] + box[2] / 2) - (look.edge[0] + look.edge[2] / 2)) <= look.edge[2] / 2
                and abs((box[1] + box[3] / 2) - (look.edge[1] + look.edge[3] / 2)) <= look.edge[3] / 2]
        if near:
            # The kept box may be the small glyph the edge is drawn from (a 40x40 ring or
            # badge) rather than the 190px tile it points at.  A glyph's kind sits in
            # `CLICK_KINDS_WITHOUT_EVIDENCE`, so `order_candidates` drops it and the frame
            # ends with zero candidates while the page named the step -- measured offline on
            # `-154855`: edge [1063,227,40,40], kept 1, offered 0 (D321).  The tile holding
            # the edge's centre is the step the page means.
            cx = look.edge[0] + look.edge[2] / 2
            cy = look.edge[1] + look.edge[3] / 2
            holders = [box for box in look.rest
                       if box[0] <= cx <= box[0] + box[2] and box[1] <= cy <= box[1] + box[3]
                       and box[2] >= look.edge[2]]
            promoted = 0
            if holders:
                # A drawn edge is one reading, not a verdict on the whole page: it may move a
                # tile to the front but it may not delete the others (D336).  Measured on
                # `-163056`: this line cut 12 candidates to 1, the kept tile was refused three
                # times, and the loop had nothing else to try.
                best = min(holders, key=lambda box: box[2] * box[3])
                near = [best] + [box for box in look.rest if box != best]
                promoted = 1
            look.record['map_edge_only'] = {'edge': [int(v) for v in look.edge[:4]],
                                       'kept': len(near), 'promoted': promoted,
                                       'dropped': len(look.rest) - len(near)}
            picked = near
    near = adjacent_to(look.party, picked)
    if look.edge is not None and picked and not near:
        # The page drew this step and the step filter disagrees (D317).  Measured on
        # `-153919`: 12 candidates, `map_edge_only {kept: 1, dropped: 11}`, and then
        # `adjacency {before: 1, after: 0}` on all three MAP frames -- the one box the page
        # pointed at was the one box the distance rule refused.  A drawn edge is the game's
        # own statement about reachability; the distance rule is our inference, so the
        # page wins and the disagreement is recorded rather than swallowed.
        look.record['map_edge_overrules_adjacency'] = {
            'edge': [int(v) for v in look.edge[:4]], 'kept': len(picked)}
        near = picked
    # How many candidates the *adjacency* step removed, next to how many the page offered
    # (D316).  `-153050` answered `pitch: None, step_fallback: true` and then `candidates: 0`
    # on three MAP frames without saying whether the page had nothing to give or the step
    # filter ate everything; the two numbers answer that in one line.
    look.record['map_lattice']['adjacency'] = {'before': len(picked), 'after': len(near),
                                          'dropped': len(picked) - len(near)}
    # The page draws the step it will accept; that arrow is the only statement of reachability
    # the screen makes (D328).  It is tried before distance, which measured 0.00 lit pixels on
    # the box it had chosen.
    _arrow = map_vision.arrow_target(look.image, look.party, near) if (look.party is not None and near) else None
    if _arrow is not None:
        look.record['map_arrow_target'] = {'guess': _arrow['guess'], 'gap': _arrow['gap'],
                                      'direction': _arrow['arrow']['direction'],
                                      'target': _arrow['target']}
    look.ordered = order_candidates(near, look.kinds) + look.bosses
    if not look.ordered and near:
        # No rest box holds the edge's centre, so the edge itself is the only reading the
        # page gave for that step, and its kind has no history in
        # `CLICK_KINDS_WITHOUT_EVIDENCE`.  A kind with no history may not veto a step the
        # page drew: the list is kept as read and the window decides (D321, `-154855`).
        look.record['map_edge_without_history'] = {'kept': len(near)}
        # The edge sits on the tile the party is standing on (`-155344`: ring centre
        # (1083,247) against the party's own (1091,252) -- 9 px apart while one step is
        # 192), so clicking it clicks the party's own tile and the game refuses.  The step
        # the edge is about to take is the neighbour one pitch away along its row (D322).
        if look.party is not None:
            one_step = [box for box in look.rest if box[2] >= 100
                        and 150 <= max(abs(box[0] + box[2] / 2 - look.party[0]),
                                       abs(box[1] + box[3] / 2 - look.party[1])) <= 240]
            if one_step:
                # A candidate with no drawn line to the party cannot be walked to: measured on
                # `-160619/frame-0005`, the nearest box scored 0.00 while the other two scored
                # 0.07 and 0.13, and both clicks on the nearest came back `rejected` (D325).
                _lit = [(box, map_vision.line_lit(look.image, look.party,
                                                  (box[0] + box[2] / 2, box[1] + box[3] / 2)))
                        for box in one_step]
                _lined = [box for box, score in _lit if score > 0.03]
                look.record['map_step_line'] = {'scores': [[int(v) for v in box[:4]], score]
                                           for box, score in _lit[:4]}
                if _lined:
                    one_step = _lined
                nearest = min(one_step, key=lambda box:
                              (box[0] + box[2] / 2 - look.party[0]) ** 2
                              + (box[1] + box[3] / 2 - look.party[1]) ** 2)
                look.record['map_edge_step'] = {'from_edge': [int(v) for v in near[0]],
                                           'step': [int(v) for v in nearest]}
                look.ordered = [nearest]
        # D322 set `ordered` to the neighbouring tile; an unconditional `ordered = list(near)`
        # right after it put the party's own ring back, which is why the step was computed
        # and then thrown away (offline: `map_edge_step` right, `offered` wrong).
        if not look.ordered:
            look.ordered = list(near)


def _place_marked_nodes(look):
    """The boss, the hard fight and the marked step, which stand outside the plain grid."""
    if look.edge is not None:
        front = [int(v) for v in look.edge[:4]]
        look.ordered = [box for box in look.ordered if [int(v) for v in box[:4]] == front] +                   [box for box in look.ordered if [int(v) for v in box[:4]] != front]
    # The floor's last node is a red room far outside one pitch, so the band above
    # cannot keep it: measured 2026-10-25 on
    # `evidence/runtime/packaged-mirror-20261025-040555/frame-0004.png`, party (482,347),
    # boss (1026,306,324,248) at 710.9 px while the band keeps 245-406 px.  It is
    # appended after the walk's own steps and never replaces one (D244).
    for box in look.boss_boxes:
        if box not in look.ordered:
            look.ordered.append(box)
    # corrected D205 on 2026-10-25 ("这种高亮框一般代表困难的集中战斗关卡，对应的奖励也会高")
    # -- it marks a hard focused battle whose reward sits a tier or two higher.  So it is
    # recorded as evidence about the destination and never used to reorder the list: the
    # ordering answers "which step can I take", and this answers "what is that step".
    bracket = map_vision.selection_bracket(look.image)
    look.record['map_hard_node'] = None
    if bracket is not None:
        for box in look.ordered:
            if overlaps(bracket, box):
                look.record['map_hard_node'] = [int(v) for v in box]
                break
    # The step the game is offering is often a plain cyan outline that the badge template
    # never matches, so it was absent from the list and no ordering could pick it
    # (D240/D241).  Read after the adjacency filter, because that filter would drop the
    # arc again, and put it first: it is the only box the game itself marks as reachable.
    party_read = party_point(look.image)
    if party_read is not None:
        try:
            steps = [list(box) for box in cyan_step_boxes(look.image, party_read)]
        except (ValueError, TypeError):
            steps = []
        if steps:
            look.kinds = look.record.setdefault('map_candidate_kinds', {})
            for step in steps:
                look.kinds[box_key(step)] = 'cyan_step'
            look.ordered = [[int(v) for v in step] for step in steps] + list(look.ordered)
    # The 190px node box wraps the badge above the tile and the arrow base below it, so its
    # centre sits ~34px below the hexagon the game accepts (`-155917` frame-0005: box centre
    # (1247,264), tile centre about (1236,230)).  Shifting the returned box's centre onto the
    # tile is a click-point correction, not a re-identification: the kind and size stay (D323).
    # A uniform shift was a local observation dressed as a rule: the top row needed -34px and
    # the bottom row needed 0 on the same frame (D326).  Each full-size box now reports the
    # lit-edge centroid inside itself, and the click point follows that measurement.
    # 只能走一格：实测 `-141847` 的 party (861,562) 与目标 (671,230) 相距 368 px ≈ 1.9 格，
    # 点它当然不动。格距取本帧节点框边长（190），没有大框时退到 0.10*width。
    # The reach is a property of the frame, not of a successful party reading: a step whose
    # party was missed still knows how big a node is here, and the click door needs that
    # number on every map step (measured `-143247`: 3 refusals, and every debug row without
    # `step_reach` because this line sat inside the party branch).
    _sizes_any = [int(box[2]) for box in look.ordered if int(box[2]) >= 96]
    _step_any = _sizes_any[0] if _sizes_any else int(round(0.10 * look.image.shape[1]))
    look.record['map_step_reach'] = {'step': _step_any, 'reach': int(round(1.25 * _step_any)),
                                'before': len(look.ordered), 'after': len(look.ordered)}
    if look.party is not None and look.ordered:
        _sizes = [int(box[2]) for box in look.ordered if int(box[2]) >= 96]
        _step = _sizes[0] if _sizes else int(round(0.10 * look.image.shape[1]))
        _reach = int(round(1.25 * _step))
        # 同一格上的候选不是“下一步”：实跑 `-155429` 点的 (671,264) 距我方 (575,335) 只有
        # 119 px（一格 190），也就是脚下那格的徽章，点下去不动；手动成功那一下在右下一格。
        # 先把不足 0.8 格的候选剔掉，再谈相邻与可达（D373）。
        _stand = int(round(0.8 * _step))
        _off_my_tile = [b for b in look.ordered
                        if max(abs(int(b[0] + b[2] // 2) - int(look.party[0])),
                               abs(int(b[1] + b[3] // 2) - int(look.party[1]))) >= _stand]
        if _off_my_tile:
            look.ordered = _off_my_tile
        _near = []
        for _box in look.ordered:
            _cx = int(_box[0] + _box[2] // 2)
            _cy = int(_box[1] + _box[3] // 2) - int(round(0.18 * _box[3]))
            if abs(_cx - int(look.party[0])) <= _reach and abs(_cy - int(look.party[1])) <= _reach:
                _near.append(_box)
        look.record['map_step_reach'] = {'step': _step, 'reach': _reach,
                                    'before': len(look.ordered), 'after': len(_near)}
        if _near:
            look.ordered = _near


def _lead_step(look):
    """The next stop the game itself draws goes first."""
    # 框中心本来就是六边形中心：在 `-154323/frame-0001` 上并排看了两个点——框中心
    # (671,264) 落在六边形里，而 D345 的 `node_point` (671,230) 落在上方的徽章上。
    # 所以这里**不再平移框**；落点是 `map_clicks` 给的 `point`，框只负责几何（D372）。
    _centred = [[int(v) for v in _box[:4]] for _box in look.ordered]
    look.ordered = _centred
    # 车头图标 + 2(A-P)：游戏自己画出来的“下一站”，比任何推断出来的 kind 都硬（D377）。
    # 一格约等于 0.10 帧宽（实测 190/1920），用它合成一个框放到候选最前面。
    if look.party is not None and look.ordered:
        _previous_party = look.previous_party
        look._side = None
        if look.record.get('map_candidates'):
            try:
                look._side = min(int(box[2]) for box in look.record['map_candidates'] if len(box) >= 4)
            except (TypeError, ValueError):
                look._side = None
        _next = map_vision.train_next_point(look.image, look.party, previous=_previous_party,
                                            side=look._side)
        if _next is None:
            # The head marker is drawn small and is sometimes occluded for a frame or two
            # while the board is still the same board; dropping the extrapolation for those
            # frames lets `edge_target` win alternately, which is what made one step
            # alternate between two different tiles (live `-171940`, D402).
            _carried = look.record.get('map_train_carried')
            if _carried and _same_board(look.record, _carried.get('board')):
                _next = tuple(_carried['point'])
        if _next is not None:
            look._side = int(round(0.10 * look.image.shape[1]))
            _low, _high = train_distance_bounds(look._side)
            if not train_distance_ok(_next, look.party, look._side, low=0.8, high=1.6):
                look.record['map_train_rejected'] = {
                    'point': [int(_next[0]), int(_next[1])],
                    'party': [int(look.party[0]), int(look.party[1])],
                    'distance': int(abs(_next[0] - look.party[0]) + abs(_next[1] - look.party[1])),
                    'step': look._side}
                _next = None
        if _next is not None:
            _train_box = [int(_next[0] - look._side // 2), int(_next[1] - look._side // 2), look._side, look._side]
            look.record['map_train_next'] = {'point': [int(_next[0]), int(_next[1])],
                                        'party': [int(look.party[0]), int(look.party[1])],
                                        'box': _train_box}
            look.ordered = [_train_box] + [box for box in look.ordered if box != _train_box]
            look.record.setdefault('map_candidate_kinds', {})[box_key(_train_box)] = 'train_next'
            look.record['map_train_carried'] = {'point': [int(_next[0]), int(_next[1])],
                                           'board': _board_key(look.clicks)}
    # 空候选也要能返回：`ordered[0]` 在没有候选时是 IndexError，实跑 `-153805` 就是
    # 这么整条 run 崩掉的（D370）。没有候选是正常状态，不是异常。
    look.ordered = _promote_lead(look.ordered, look.record)
    look.record['map_click_centre'] = ({'box': [int(v) for v in look.ordered[0][:4]],
                                   'centre': list(map_vision.tile_centre(look.image, look.ordered[0][:4]))}
                                  if look.ordered else None)


def _note_boxes(look):
    """Say which of the boxes stand on the lit path and on which side of the party."""
    # The plain path: no extrapolation, no commitment, no next_untried.  Read the
    # tiles the page draws and keep the ones one step from the party (D429).
    _party = look.record.get('map_party') or look.fallback_party
    # `record['map_candidates']` is written by the guided path only; reading it here
    # meant the plain path always saw zero boxes (`-201850`: party read, boxes 0 while
    # the same frame gives ten offline).  The plain path reads the tiles itself (D432).
    _boxes = [list(item['box'][:4]) if isinstance(item, dict) else list(item)[:4]
              for item in (look.clicks or ()) if len(item.get('box') if isinstance(item, dict) else item) >= 4]
    _sides = sorted(int(box[2]) for box in _boxes if int(box[2]) > 100)
    look._side = _sides[len(_sides) // 2] if _sides else None
    # A silent branch is indistinguishable from a branch that never ran: print the
    # inputs once per box-mode step so the next run can say which (D432).
    look.record['map_box_path'] = {'party': bool(_party), 'side': look._side, 'boxes': len(_boxes)}
    if _party and look._side:
        def _near(box):
            cx, cy = box[0] + box[2] / 2.0, box[1] + box[3] / 2.0
            dist = ((cx - _party[0]) ** 2 + (cy - _party[1]) ** 2) ** 0.5
            return 0.55 * look._side <= dist <= 1.75 * look._side
        _kept = [box for box in look.boxes if _near(box)]
        if not _kept:
            # Every box the page drew sits too far from where the party reads: on
            # `-200234` that was two boxes with the party at (1236,256), and the run
            # stopped with "no destination" while the page clearly offered nodes.  The
            # nearest box is still the best guess the plain path has; a wrong nearest
            # box at least produces a verdict (D430).
            def _dist(box):
                cx, cy = box[0] + box[2] / 2.0, box[1] + box[3] / 2.0
                return ((cx - _party[0]) ** 2 + (cy - _party[1]) ** 2) ** 0.5
            _pool = look.boxes or _boxes
            _kept = [min(_pool, key=_dist)] if _pool else []
            look.record['map_candidates_farthest_fallback'] = {
                'kept': [list(v) for v in _kept]}
        # A contrast ray alone can point at board decoration. Only the
        # reader that binds this arrow to an independently detected box
        # may eliminate other one-step options.
        _arrow = map_vision.arrow_target(look.image, _party, _kept)
        _axis = _arrow['arrow']['direction'] if _arrow and _arrow['target'] is not None else None
        if _axis and _kept:
            _on = [box for box in _kept if _on_axis(box, _party, _axis)]
            if _on and len(_on) != len(_kept):
                look.record['map_candidates_off_axis'] = {
                    'dropped': len(_kept) - len(_on), 'left': len(_on),
                    'axis': [round(_axis[0], 2), round(_axis[1], 2)]}
                _kept = _on
        if len(_kept) != len(look.boxes):
            look.boxes = _kept
    # Box mode avoids extrapolated targets, but must keep the explicit kind
    # policy: raw detector order puts distant badges before the lit step.
    look.ordered = order_candidates(look.boxes,look.kinds) or look.boxes


def candidates_of(directory, record, *, header_only=False, fallback_party=None,
                  previous_party=None, mode='box'):
    """Ordered click boxes for a MAP page, the step the game marks first.

    Which nodes the run may step to depends on the paths drawn under the dots, and
    that connectivity is not readable from a frame, so the list is ordered and only the
    page's own chrome is dropped: the window tries the rest in turn and stops at the
    first that really opens the panel, and a click on an unreachable node is a harmless
    no-op. The order comes from map_vision.map_clicks: the desaturated-bright glyph the
    game uses to mark the step it will accept, then the crescent-badge nodes away from
    the player.
    """
    look = SimpleNamespace(record=record, fallback_party=fallback_party, previous_party=previous_party)
    if look.record['scene'] != 'MAP' and not header_only:
        return None, None
    # The frame this record describes, not the newest one on disk (D307).  `latest_frame`
    # answers the last image written, and by the time a replay or a late verdict asks for
    # the candidates the directory may already hold a later page: measured 2026-10-25 on
    # `-144303`, whose `frame-0001.json` says `scene: GIFT_PICK` while `latest_frame`
    # returned `frame-0059.png` -- so every offline reading of "the candidates of that
    # record" was taken from a different picture, which is why the pool looked like ten
    # boxes online and six offline.
    look.image, look.name = frame_for(directory, look.record)
    if look.image is None:
        return None, None
    # The train sprite and a coloured outgoing segment measure their own pitch.
    # A clickable box is not a ruler: the actual post-shop frame has190px boxes
    # but384px between node centres. Keep this independent measurement out of
    # the legacy badge/chevron fallback filters that assume the two are equal.
    from maalimbus.mirror_map.map_node_geometry import connected_nodes, gold_path_support
    texts = [Text(item['text'], tuple(item['box']), item['score']) for item in look.record.get('ocr') or ()]
    header = map_header(texts, (look.image.shape[1], look.image.shape[0]))
    if header is not None and header.floor is not None:
        look.record['map_board'] = (header.floor, header.pack.casefold())
    look.alternatives = connected_nodes(look.image,template=node_badge_template())
    decided = _connected_candidates(look)
    if decided is not None:
        return decided
    _read_party(look)
    _read_nodes(look)
    _drop_decorations(look)
    _keep_reachable(look)
    decided = _without_party(look)
    if decided is not None:
        return decided
    _measure_steps(look)
    _pick_steps(look)
    _place_marked_nodes(look)
    _lead_step(look)
    if mode == 'box':
        _note_boxes(look)
    rail = gold_path_support(look.image, look.record.get('map_party'), look.ordered) if (
        look.record.get('map_board') and look.record.get('map_party_source') in ('locomotive', 'read')) else {}
    if rail:
        look.ordered = sorted(look.ordered, key=lambda box: tuple(box) not in rail)
        look.record['map_gold_path_supported'] = [list(box) for box in look.ordered if tuple(box) in rail]
    look.record['map_candidate_scores']=[dict(box=list(box),kind=look.kinds.get(box_key(box)),
        kind_priority_score=len(CLICK_KIND_ORDER)-_kind_rank(look.kinds.get(box_key(box))),
        gold_path_support=rail.get(tuple(box)),
        final_rank=index+1) for index,box in enumerate(look.ordered)]
    return look.name, look.ordered
