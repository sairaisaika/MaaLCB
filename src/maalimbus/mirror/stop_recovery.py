"""Which Mirror stops the task may get out of by itself, and how.

A Mirror loop that returned a stop ended the task, and with "after a task fails: stop" the
rest of the list too. Of the 27 stored stops this table names (2026-11-23 to 12-11) the next
start went on with the same game run in 23, a median of 23 minutes later and only because
somebody pressed Start; 13 of those got as far as another fight. The table lets the task
make that next start itself.

The table is an allow-list and everything else is final. It holds reasons that say the
program could not read or leave a page. A reason about money, a reward, the run's scope,
the server, the client or an input whose outcome is unknown never belongs here, and neither
does `the_page_read_did_not_come_back_inside_its_window`: a pressed Stop produces it too.

`rebuild` builds the loop again and looks at the same page afresh. `restart_game` also
closes and starts the game; the game keeps the Mirror run on its server, Drive offers it
again, and `session_resume` settles what was open. A rebuild that brought no progress is
followed by a restart. `decide` is pure; nothing here sends input.
"""
from .session_resume import SHOP_NO_SPEND
from ..common.storage import read_json

FINAL, REBUILD, RESTART = 'final', 'rebuild', 'restart_game'

#: Recoveries without a newly cleared node or floor before the stop is final.
LIMIT = 2
#: Task time a recovery needs to be worth starting: the title screen, the way back through
#: Drive and at least one fight.
SECONDS_NEEDED = 900.0

#: Refusals of `floor_gifts` that say the page could not be read. The two `*_trial_or_cost_present`
#: refusals are not among them: they read the page, and it shows a price.
GIFT_READINGS = ('floor_gift_counter_or_cards_not_proven', 'floor_gift_counter_out_of_range',
                 'floor_gift_title_not_unique', 'floor_gift_enemy_trial_not_unique',
                 'floor_gift_duplicate_identity', 'single_free_gift_geometry_unknown',
                 'single_free_gift_identity_or_controls_missing', 'single_free_gift_select_geometry_unknown',
                 'single_free_gift_selection_ambiguous', 'three_free_gift_controls_missing',
                 'three_free_gift_geometry_unknown', 'three_free_gift_select_geometry_unknown',
                 'three_free_gift_title_not_unique', 'three_free_gift_outline_ambiguous',
                 'three_free_gift_selection_ambiguous')

TABLE = {
    # The page is known and one look at it failed.
    **dict.fromkeys(GIFT_READINGS, REBUILD),
    'theme_candidates_profile_or_floor_not_proven': REBUILD,
    # The Hard switch may land after the look: the next loop goes on when the page shows Hard.
    'unverified_hard_switch': REBUILD,
    # A recognition callback raised; its latch ends with the loop it happened in.
    'native_observation_callback_failed': REBUILD,
    # The screen itself cannot be read or left.
    'page_unreadable_after_waiting': RESTART,
    'the_loop_waited_without_a_new_page': RESTART,
    'the_screen_never_changed_and_no_input_was_sent': RESTART,
    'the_same_plan_repeated': RESTART,
    'the_exempt_input_repeated_without_progress': RESTART,
    'no_candidate_node_observed': RESTART,
    'map_resume_did_not_restore_navigation': RESTART,
    # A fight can be entered again after a restart: the stored runs of 2026-11-26 to 11-28
    # and both same-run starts after this stop on 2026-12-10 went on with 16 and 29 turns.
    'the_battle_stayed_unreadable': RESTART,
    # Not here until one is seen live: the_battle_animation_never_returned_to_the_board and
    # the_emulator_stopped_producing_new_frames.
}


def named(reason):
    """What the table says about a stop reason; a reason may carry numbers after a colon."""
    return TABLE.get(str(reason).split(':', 1)[0], FINAL)


def decide(reason, *, tries, seconds_left, stop_pressed, observe_only, battle_scope, android, ledger,
           payment=None, notice=None):
    """`(action, kept_by)` for one stop; `kept_by` names the rule that kept a listed stop final.

    `tries` counts the recoveries since the last cleared node or floor, `battle_scope` is a
    fight the EXP or Thread task owns, `payment` and `notice` are what `unanswered_payment`
    and the service notice reader found.
    """
    action = named(reason)
    if action == FINAL:
        return FINAL, None
    for rule, holds in (('stop_pressed', stop_pressed), ('observe_only', observe_only),
                        ('battle_scope', battle_scope), ('not_the_android_controller', not android),
                        ('no_run_ledger', not ledger), ('unanswered_payment', payment),
                        ('service_notice', notice), ('too_little_time', seconds_left < SECONDS_NEEDED),
                        ('no_progress', tries >= LIMIT)):
        if holds:
            return FINAL, rule
    return (RESTART if tries else action), None


def unanswered_payment(loop):
    """A press of this run that may be paying and that the game has not answered, or None."""
    pending = ((getattr(loop.shop_transaction, 'data', None) or {}).get('pending')) or {}
    if pending and (pending.get('kind'), pending.get('stage')) not in SHOP_NO_SPEND:
        return 'shop'
    grace = getattr(getattr(loop, 'grace_transaction', None), 'data', None) or {}
    if grace.get('scope') == loop.run_id and grace.get('pending'):
        return 'grace'
    path = loop.store.path.parent / 'user-reward-claim-transaction.json'
    try:
        claim = read_json(path) if path.exists() else {}
    except (ValueError, OSError):
        return 'reward_claim'
    if claim.get('scope') == loop.run_id and (claim.get('pending') or not claim.get('completed')):
        return 'reward_claim'
    return None


def floors_done(store):
    """The ledger's progress: grows with every cleared floor and every finished run."""
    data = store.data or {}
    return int(data.get('completed_runs') or 0), len((data.get('active') or {}).get('floors') or ())


def cleared_nodes(steps):
    """How many nodes this loop entered from the map and came back to the map from."""
    cleared, inside = 0, None
    for step in steps:
        page = str(step.get('page_before') or '')
        if page == 'MAP':
            cleared += inside is True
            inside = False
        elif inside is False and (page.startswith(('BATTLE_', 'EVENT_')) or page in ('SHOP', 'REWARD_CARD')):
            inside = True
    return cleared
