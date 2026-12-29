"""What one page says, as plain values: the team, the shop, a reward, an event check."""
from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

from ..common.runtime_paths import ROOT
from ..reward.reward_vision import GIFT_COUNTER_BAND, counter_state, select_ready
from ..screen.anchors import evaluate
from ..screen.overlay_vision import carousel_dots, page_turn_arrows
from ..screen.vision import Text
from ..shop.shop_vision import (
    SHELF_PRICE_FAINT_FLOOR, currency as shop_currency, offers as shop_offers, shelf_tokens, wanted_offers)
from ..team.team_vision import (
    CARD_COUNT, assignment_numbers, card_states, participants, saved_team_header, selected_saved_team)
from .event_vision import best_check_choice, check_box, check_stage, odds_scores
from .frames import frame_for, latest_frame
from .window import resolve_overlay

def unfit_shop(record):
    """What a shop that buys nothing more offers the planner: its dialog's Cancel, or None.

    None leaves the planner with Leave, which spends nothing.
    """
    from ..shop.shop_vision import native_purchase_dialog
    dialog = native_purchase_dialog([Text(t['text'], tuple(t['box']), t['score'])
                                     for t in record.get('ocr', [])], record.get('size') or (1920, 1080))
    if dialog is None:
        return None
    return {'cancel': list(dialog['cancel'].box),
            'cancel_reason': 'a_shop_reading_that_did_not_fit_buys_nothing_more'}


def _gift_score_policy():
    """The gift score table (gift_score), read from the installed assets."""
    from ..gifts import gift_score
    return gift_score.load(ROOT / 'assets/resource/base')


def check_of(directory, record, *, page=None):
    """The identity slot a skill check should be rolled by, or ``None``.

    The check page prints an odds caption over every identity card, and OCR merges the
    whole row into one token, so the captions are matched as templates instead (see
    maalimbus.mirror.event_vision). The best trusted slot's card box is what the plan clicks.

    ``page`` is the scene the run loop resolved, and it is what gates this reading: a
    check whose question the recogniser has not learned yet is still named EVENT_CHECK
    by resolve_scene's Commence fallback while its raw scene stays UNKNOWN.
    """
    if (page or record['scene']) != 'EVENT_CHECK':
        return None
    stage = check_stage(record.get('ocr') or ())
    if stage:
        return {'stage': stage}
    image, name = frame_for(directory, record)
    if image is None:
        return None
    scores = odds_scores(image)
    slot = best_check_choice(scores)
    if not slot:
        return None
    height, width = image.shape[:2]
    chosen = next((item for item in scores if item['index'] == slot), {})
    return {'slot': slot, 'tier': chosen.get('tier'),
            'box': check_box(slot, (width, height)), 'frame': name,
            'odds': scores}


def overlay_hit(registry, directory, record):
    """True when the guide book is on screen.

    Only identities that exist *without* the book count here: the book's carousel
    dots and the template of its own continue control. The page-turn triangle is
    deliberately not an identity -- it shares its right-hand band with other UI, and
    in live run window-20261006-034009 that turned twelve team page observations
    into "tutorial" clicks on the Details button.
    """
    image, name = frame_for(directory, record)
    if image is None:
        return None
    size = tuple(record.get('size') or ())
    if len(size) == 2 and record.get('ocr'):
        records = [Text(item['text'], tuple(item['box']), item['score'])
                   for item in record['ocr']]
        if carousel_dots(records, size):
            return True
    arrows = page_turn_arrows(image)
    if not arrows.get('previous') and not arrows.get('next'):
        return False
    height, width = image.shape[:2]
    observation = {'size': [width, height],
                   'image_sha256': record.get('image_sha256')}
    report = evaluate(registry, observation, page='tutorial',
                      image_path=str(directory / name),
                      template_root=ROOT / 'assets/resource/base')
    for page in report['pages']:
        for anchor in list(page.get('identity') or []) + list(page.get('controls') or []):
            if anchor.get('id') == 'tutorial.next_glyph':
                return anchor.get('hit')
    return None


def arrows_of(directory):
    """The guide overlay's live page-turn triangles, or ``None`` without a frame."""
    image, _name = latest_frame(directory)
    if image is None:
        return None
    return page_turn_arrows(image)


def resolve_scene(registry, directory, record):
    """Page identity, with the tutorial overlay taking precedence while it is up."""
    scene = record['scene']
    # The skill check prints its question several ways, and a wording the locale has
    # not learned yet would leave the rolled page UNKNOWN while the run waited out its
    # clock (build/window-run84.json). Its Commence button exists nowhere else, so the
    # button names the page whatever the question says.
    if scene == 'UNKNOWN' and check_stage(record.get('ocr') or ()) == 'commence':
        scene = 'EVENT_CHECK'
    return resolve_overlay(scene,
                           overlay_hit=bool(overlay_hit(registry, directory, record)))


def team_state(record, controls):
    """The pre-battle page's per-card participation badges, or ``None``.

    The page opens with 0/12 picked and a dark Battle! button, so the driver has to
    hand the planner what is already in the team rather than clicking blind.
    """
    size = tuple(record.get('size') or ())
    if len(size) != 2 or not record.get('ocr'):
        return None
    records = [Text(item['text'], tuple(item['box']), item['score'])
               for item in record['ocr']]
    boxes = [controls.get('pre_battle.card_%02d' % index)
             for index in range(1, CARD_COUNT + 1)]
    if not any(boxes):
        return None
    local=record.get('local_ocr',[])
    # Legacy frames can contain stringified provider objects. They establish no
    # availability proof; retain the original bytes and use only typed records.
    availability=next((p for p in (local if isinstance(local,list) else [])
                       if isinstance(p,dict) and p.get('purpose')=='deployment_availability'
                       and p.get('accepted') is True),None)
    return {'availability':availability,'unavailable':list((availability or {}).get('unavailable',[])),
            'states': card_states(records, boxes, size),
            'participants': participants(records, size),
            'numbers': assignment_numbers(records, boxes, size),
            # The header says which saved team the game put on this page. Without it
            # the plan's keywords come from the rotation's slot alone, and a run that
            # resumed someone else's exploration would shop for the wrong team
            # (2026-10-24: gifts planned for slot 2's Charge/Tremor while the game had
            # slot 1's Bleed in play).
            'saved_team': selected_saved_team(records, size),
            'saved_team_word': (saved_team_header(records, size) or {}).get('word'),
            'saved_team_box': (saved_team_header(records, size) or {}).get('box')}


def team_verdict(seen, wanted):
    """Does the saved team the screen shows match the slot this run planned for?

    ``seen`` is the page's own ``TEAMS # N`` header; ``wanted`` is the slot the
    rotation (or ``--team``) picked. Unknown on either side is not a verdict: a
    page that could not be read must not be turned into a mismatch.
    """
    if seen is None or wanted is None:
        return {'kind': None, 'seen': seen, 'wanted': wanted}
    kind = 'verified' if int(seen) == int(wanted) else 'mismatch'
    return {'kind': kind, 'seen': int(seen), 'wanted': int(wanted)}


def pre_battle_identity_evidence(directory, record, saved_order=(), order_badges=()):
    """The twelve grid slots' identity reading for one real pre-battle frame.

    Presence is measured from the frame's own pixels, so a grid slot whose card
    border was not found is reported missing rather than assumed occupied. The
    reading comes from the caption and emblem teachers only: no detector is read
    here, and nothing here sends input. Returns ``None`` when this frame is not
    the pinned 1920x1080 team screen, because the card grid is only proven there.

    ``saved_order`` is the rotation's own position order and ``order_badges`` the
    per-slot printed deployment numbers; the order verdict is only reported when
    the caller really measured those badges, since the grid position alone does
    not say which deployment position a card occupies.
    """
    from ..team import pre_battle_identity as teacher
    from ..learning.neural_shadow import measured_card_border
    from ..common.storage import read_json
    if record.get('scene') != 'PRE_BATTLE_TEAM' or list(record.get('size') or []) != [1920, 1080]:
        return None
    image, name = frame_for(directory, record)
    if image is None or list(image.shape[:2]) != [1080, 1920]:
        return None
    # The reading must be about the frame in hand, not about whatever the newest
    # stored pixels happen to be: a frame the observer has already moved past would
    # otherwise be reported under this record's evidence.
    if hashlib.sha256((Path(directory)/name).read_bytes()).hexdigest() != record.get('image_sha256'):
        return None
    present = [slot for slot in range(teacher.SLOTS)
               if measured_card_border(image, teacher.card_box(slot)) is not None]
    index = read_json(ROOT / 'assets/resource/base/identity-index.json')
    report = teacher.identity_report(record.get('ocr') or [], present_slots=present,
                                     pixels=image, aliases=teacher.alias_index(index))
    fields = dict(frame=name, schema_version=report['schema_version'],
                  teacher=report['teacher'], detector_read=report['detector_read'],
                  slot_count=report['slot_count'], slot_states=report['slot_states'],
                  measured_slots=report['measured_slots'],
                  missing_slots=report['missing_slots'],
                  resolved=[dict(grid_slot=row['grid_slot'], caption=row['caption'],
                                 identity_id=row['resolution'].get('identity_id'),
                                 sinner=row['resolution'].get('sinner'),
                                 sinner_index=row['resolution'].get('sinner_index'),
                                 method=row['resolution'].get('method'))
                            for row in report['slots']
                            if row['resolution'].get('resolved') is True],
                  unresolved=[dict(grid_slot=row['grid_slot'], caption=row['caption'],
                                   reason=row['resolution'].get('reason'),
                                   slot_state=row['slot_state'],
                                   badge_reason=row.get('badge_reason'))
                              for row in report['slots']
                              if row['resolution'].get('resolved') is not True],
                  unresolved_reasons=report['unresolved_reasons'], input_sent=False)
    order = [value for value in saved_order if type(value) is int]
    if len(order) == teacher.SLOTS:
        fields['saved_order'] = order
        team_verdict = teacher.agrees_with_saved_team(report, order)
        fields['verified_against_saved_team'] = team_verdict['verified']
        fields['saved_but_not_read'] = team_verdict['saved_but_not_read']
        fields['read_but_not_saved'] = team_verdict['read_but_not_saved']
        badges = list(order_badges) if len(list(order_badges)) == teacher.SLOTS else []
        if badges:
            order_verdict = teacher.agrees_with_saved_order(report, order, badges)
            fields['order_badges'] = badges
            fields['verified_against_saved_order'] = order_verdict['verified']
            fields['mismatched'] = order_verdict['mismatched']
            fields['unaligned_slots'] = order_verdict['unaligned_slots']
    return fields


def _spend(shelf):
    """What this visit may spend its coins on: a wished gift, a refresh, or the coins it may not carry."""
    from ..shop.shop_vision import refreshes as shop_refreshes
    affordable = [offer for offer in shelf.wanted_offers_now
                  if offer.price is not None and offer.price <= shelf.cash-shelf.reserve_coins]
    if shelf.policy=='learned':
        from ..learning.shop_learning import rank_offers
        affordable,shelf.policy_trace=rank_offers(affordable,shelf.learning or [],dict(shelf.value_context or {},
            coins=shelf.cash,reserve_coins=shelf.reserve_coins,refreshes_used=shelf.refreshes_used,
            refresh_limit=shelf.refresh_limit,wanted=list(shelf.wanted)))
    if affordable:
        offer = affordable[0]
        shelf.buy = {'box': list(offer.click), 'name': offer.name, 'price': offer.price,
               'index': offer.index, 'why': 'gift_plan'}
        shelf.reason = 'the_gift_plan_asked_for_this_offer_and_the_shop_covers_it'
    elif shelf.wanted_offers_now:
        shelf.reason = 'every_offer_the_plan_asked_for_costs_more_than_the_shop_holds'
    elif not wanted_offers(shelf.gift_offers, shelf.wanted):
        shelf.reason = 'no_offer_matches_the_gift_plan'
    else:
        shelf.reason = 'every_offer_the_gift_plan_asked_for_was_already_bought'
    buttons = shop_refreshes(shelf.records, shelf.size)
    plain = buttons.get('regular')
    worth_it = (not affordable
                and bool(list(shelf.wanted))
                and shelf.refreshes_used < shelf.refresh_limit
                and plain is not None and plain.box is not None
                and plain.cost is not None and shelf.cash is not None
                and shelf.cash >= 2 * plain.cost and shelf.cash-plain.cost>=shelf.reserve_coins
                # "Only free refreshes": the button must print a cost of zero. A cost
                # that was not read is not zero.
                and (not shelf.free_refresh_only or plain.cost == 0))
    if worth_it and shelf.policy=='learned':
        from ..learning.shop_learning import refresh_decision
        worth_it,shelf.policy_trace=refresh_decision(shelf.learning or [],shelf.policy_trace)
    if worth_it:
        shelf.refresh = {'box': list(plain.box), 'cost': plain.cost,
                   'reason': 'no_offer_matches_the_gift_plan_yet'}
    # Last, and only when the visit has nothing better: the coins it would carry out
    # of the shop above its cap are spent on the cheapest offer the shelf itself
    # prints.  Every guard is the shelf's own reading -- a printed price inside the
    # budget, a printed box to click -- never a coordinate or a guess, and the same
    # printed price the purchase then has to prove itself against.  The shelf also
    # sells skill services. The retained Super Shop shelf prints `??`; full
    # OCR can read it as `77` even though the actual quote is inside the chooser.
    # The gift catalog names no such offer (its
    # closest ratio is .48), so when the catalog's own names are supplied the cap
    # only spends on an offer the catalog names, and a shelf of services is left.
    if (shelf.buy is None and shelf.refresh is None and shelf.carry_cap_coins is not None
            and shelf.cash > shelf.carry_cap_coins):
        forbidden = {name.strip().casefold() for name in shelf.blocked if isinstance(name, str)}
        forbidden.update(name.strip().casefold() for name in shelf.bought
                         if isinstance(name, str))
        named = {name.strip().casefold() for name in shelf.gift_names if isinstance(name, str)}
        cheap = [offer for offer in shelf.gift_offers
                 if offer.click and offer.price is not None
                 and offer.price <= shelf.cash-shelf.reserve_coins
                 and offer.name.strip().casefold() not in forbidden
                 and (not named or offer.name.strip().casefold() in named)]
        if cheap:
            offer = min(cheap, key=lambda item: (item.price, item.index))
            shelf.buy = {'box': list(offer.click), 'name': offer.name, 'price': offer.price,
                   'index': offer.index, 'why': 'carry_cap'}
            shelf.reason = ('the_visit_would_carry_out_more_coins_than_its_cap_holds_so_'
                      'the_shelf_is_spent_on')
        else:
            # The cap could not be honoured and the trace has to say so.  The live
            # window-20261012-221631 spent three cards down to 2400 and then printed
            # ``no_offer_matches_the_gift_plan`` for a shelf whose only unbought offer
            # was the service "Replace Don Qubote's Sil" at 77 -- true of the plan,
            # silent about the 900 coins the cap still wanted to spend.
            shelf.reason = ('the_visit_would_carry_out_more_coins_than_its_cap_holds_but_no_'
                      'affordable_unbought_offer_the_shelf_prints_is_the_catalogs')


def shop_state(record, wanted=(), bought=(), refreshes_used=0, refresh_limit=2,
               reserve_coins=0, policy='manual', learning=None, value_context=None,
               blocked=(), carry_cap_coins=None, gift_names=(), known_coins=(),
               free_refresh_only=False):
    """What the shop page offers and the one input a shop visit may spend.

    A shop is spent from by reading its own page: every offer prints its name and
    its price, so the target is the card the page printed rather than a coordinate
    somebody guessed.  The answer carries, in the order a plan may use them:

    * ``confirm`` -- the Confirm of the shop's own purchase dialog, when one is up,
    * ``buy`` -- the first offer the gift plan asked for that the shop's currency
      covers, and which this run has not already paid for; its ``why`` says which rule
      chose it,
    * ``refresh`` -- the plain Refresh button, while a shop visit still has refreshes
      left and the currency covers one twice over (a refresh must never be able to
      eat the price of a gift the plan wants),
    * ``reason`` -- why none of the above is offered.

    The visit's carry cap comes last, and only when the visit has nothing better to do
    with its coins: when the gift plan has no affordable offer, no refresh is left worth
    taking, and the visit would still walk out with more than ``carry_cap_coins``, the
    surplus is spent on the cheapest offer the shelf itself prints that the player has
    not blocked and no earlier visit already bought (``why='carry_cap'``).  A run that
    leaves a shop with thousands of coins has bought nothing with them (the operator's
    directive of 2026-10-12: keep 500, at most 1500), and the purchase still has to prove
    itself against the shop's own printed price, exactly like the plan's own offers.
    ``carry_cap_coins=None`` disables that rule, and ``blocked`` names offers the player
    forbade: neither the plan nor the cap may buy one.  ``gift_names`` is the gift
    catalog's own vocabulary, and when it is supplied the cap only spends on an offer it
    names: the shelf also sells skill-replacement services, and buying one opens a
    chooser the shop's own purchase question never appears in.
    """
    shelf = SimpleNamespace(wanted=wanted, bought=bought, refreshes_used=refreshes_used, refresh_limit=refresh_limit, reserve_coins=reserve_coins, policy=policy, learning=learning, value_context=value_context, blocked=blocked, carry_cap_coins=carry_cap_coins, gift_names=gift_names, free_refresh_only=free_refresh_only)
    if record.get('scene') not in ('SHOP', 'SHOP_PURCHASE') or not record.get('ocr'):
        return None
    from ..shop.shop_vision import purchase_confirm_target
    from ..shop.shop_skill_vision import is_skill_service
    shelf.size = record.get('size') or (1920, 1080)
    shelf.records = [Text(item['text'], tuple(item['box']), item['score'])
               for item in record['ocr'] if item['score']>=.9]
    # The shelf's own price badge is read below the currency's floor, so a six-slot
    # shelf whose badge OCRs at .835 is still six offers instead of four -- an
    # unchanged shelf must never pass for a refreshed one.  A badge can read fainter
    # still (frame-0149 of window-20261012-203743 printed a real badge at .763), so the
    # shelf keeps every token ``shelf_tokens`` will price; that reader is the one place
    # that decides a faint number is a badge.  A faint title is still not a title, and
    # the currency and refresh costs keep the stricter records, so a low-confidence
    # number can never price a refresh.
    shelf_read = [Text(item['text'], tuple(item['box']), item['score'])
                  for item in record['ocr'] if item['score']>=SHELF_PRICE_FAINT_FLOOR]
    question = record.get('scene') == 'SHOP_PURCHASE'
    found = shop_offers(shelf_tokens(shelf_read), shelf.size)
    shelf.cash = shop_currency(shelf.records, shelf.size)
    if shelf.cash is None and known_coins:
        # A counter read just under the floor, printing the number the shop record
        # already expects (shop_transaction.faint_counter): the visit goes on with it.
        from ..shop.shop_transaction import faint_counter
        shelf.cash = faint_counter(shelf_read, shelf.size, known_coins)
    shelf.gift_offers = [offer for offer in found if not is_skill_service(offer.name)]
    shelf.wanted_offers_now = wanted_offers(shelf.gift_offers, shelf.wanted, shelf.bought)
    shelf.buy = None
    shelf.refresh = None
    # On the shop's own purchase question the only readable input is its own Confirm:
    # buying, refreshing or leaving behind it would spend or cancel a purchase nobody
    # asked for, so no other answer is offered there.  The modal's own Purchase button
    # is a *scene* anchor and never an authorization: on this page the runner's
    # SHOP_PURCHASE branch may only hand a confirm over when the account proves it
    # (a reserved gift at its price on the currency the intent was written against).
    # The live 21:24:38 run died here -- a resumed 159-coin reservation met a dialog
    # whose own badge asked 390, the scene's button was planned anyway, and the
    # transaction layer refused it, ending the whole run.
    readable = purchase_confirm_target(shelf.records, shelf.size, require_offers=not question)
    confirm = None if question else readable
    if question:
        shelf.reason = ('the_shop_asked_about_a_purchase_and_its_confirm_is_the_only_input'
                  if readable else
                  'the_shop_asked_about_a_purchase_and_its_confirm_was_not_read')
        return {'currency': shelf.cash, 'buy': None, 'refresh': None, 'confirm': confirm,
                'reason': shelf.reason, 'wanted': list(shelf.wanted),
                'offers': [{'index': offer.index, 'name': offer.name,
                            'price': offer.price,
                            'click': list(offer.click) if offer.click else None}
                           for offer in found]}
    shelf.policy_trace = None
    if not found:
        shelf.reason = 'shop_offers_not_read'
    elif shelf.cash is None:
        shelf.reason = 'shop_currency_not_read'
    else:
        _spend(shelf)
    return {'currency': shelf.cash, 'buy': shelf.buy, 'refresh': shelf.refresh,
            'policy_trace': shelf.policy_trace,
            'confirm': purchase_confirm_target(shelf.records, shelf.size), 'reason': shelf.reason,
            'wanted': list(shelf.wanted),
            'offers': [{'index': offer.index, 'name': offer.name, 'price': offer.price,
                        'click': list(offer.click) if offer.click else None}
                       for offer in found]}


def reward_state(record):
    """The encounter reward page's pick counter, as ``{'chosen': n, 'required': m}``."""
    return counter_state(record)


def unselected_reward_successor(record):
    """Independent encounter-reward anchors, not a page label alone.

    Every anchor is a substring test, because the pick counter rides one of the
    lines the OCR keeps whole: the reward page prints ``Selectable 0/1``, so an
    exact-match ``'Selectable' in texts`` never fires, and a floor gift receipt
    clearing its notice onto that page has no provable successor.
    """
    texts = [r['text'].strip() for r in record.get('ocr', []) if r['score'] >= .9]
    count = reward_state(record)
    if (count == {'chosen': 0, 'required': 1}
            and any('Select Encounter Reward Card' in t for t in texts)
            and any('Selectable' in t for t in texts)
            and any('Confirm' in t for t in texts)
            and any('Cancel' in t for t in texts)):
        return dict(count=count, title='Select Encounter Reward Card')
    return None


def gift_state(record, *, image=None, select_box=None, picks=0):
    """The floor gift page's pick state, as ``{'chosen': n, 'required': m, 'ready': b}``.

    ``chosen`` falls back to the driver's own count of the cards it has already
    clicked on this page, and ``ready`` comes from the button's pixels, which both
    live variants of the page share.
    """
    state = counter_state(record, band=GIFT_COUNTER_BAND) or {}
    chosen = state.get('chosen')
    return {'chosen': int(picks if chosen is None else chosen),
            'required': state.get('required'),
            'ready': select_ready(image, select_box) if select_box else None}


def _header_was_read(record):
    """Does this frame print the floor header the map identity starts from?"""
    from ..mirror_map import map_vision
    from ..screen.vision import Text
    try:
        return map_vision.floor_label([Text(r.get('text', ''), tuple(r.get('box') or ()),
                                            r.get('score', 0.0))
                                       for r in record.get('ocr') or ()],
                                      tuple(record.get('size') or (1920, 1080))) is not None
    except (TypeError, ValueError):
        return False


def _panel_on_screen(record):
    """Is the node panel (the one screen that also offers destinations) on screen?"""
    from ..mirror_map import map_vision
    from ..screen.vision import Text
    try:
        return map_vision.node_panel([Text(r.get('text', ''), tuple(r.get('box') or ()),
                                           r.get('score', 0.0))
                                      for r in record.get('ocr') or ()],
                                     tuple(record.get('size') or (1920, 1080)))
    except (TypeError, ValueError, AttributeError):
        return None


STEP_PRIORITY = ('train_next', 'edge', 'line', 'adjacent')


def step_preference(record):
    """Who goes first, as one table instead of three `if`s racing (D404).

    `train_next` (the head marker extrapolation), `edge_target` (the arrow the game draws)
    and `line_lit` (the bright line to a neighbour) each used to reorder the list on their
    own, so whichever ran later that frame won and the target alternated between two tiles
    (live `-172640`: 8 superseded, one step never settled).  The priority is now data:
    read every mechanism's answer from the record, keep the first one that is present, and
    let the caller append the rest unchanged.
    """
    answers = {}
    train = record.get('map_train_next') or {}
    if train.get('box'):
        answers['train_next'] = [int(v) for v in train['box']]
    edge = record.get('map_edge_only') or {}
    if edge.get('edge'):
        answers['edge'] = [int(v) for v in edge['edge']]
    step = record.get('map_edge_step') or {}
    if step.get('step'):
        answers['line'] = [int(v) for v in step['step']]
    for name in STEP_PRIORITY:
        if name in answers:
            return name, answers[name]
    return None, None
