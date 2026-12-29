"""Six classes, not 189 names.

Every reason-like string in this repository is a human sentence about *what was
observed*.  The recovery engine only needs to know *what kind of thing went wrong*,
because that (and nothing else) selects the action.  This module is the single place
where one becomes the other.

Rules are ordered: the first matching pattern wins.  They are deliberately coarse and
explain why a name belongs to a class in one clause.  Anything that matches nothing
stays `None` on purpose -- an unmatched name is a name nobody has classified, and the
ratchet in `tests/test_stop_kinds.py` keeps that number falling.

Measured 2026-10-23 before this module existed: 189 reason-like literals, 2 mapped.
"""
import re

# (pattern, kind, why)
RULES = (
    (r'never_answered|did_not_answer|no_answer', 'unreadable_text',
     'the page was asked and never replied; re-reading is the only safe response'),
    (r'unreadable|reread|re-?read|new_pixels|ocr|could_not_read|unread', 'unreadable_text',
     'the reading itself is in doubt, so the text is what must be redone'),
    (r'resumed|resume|stale|dead|saved|restore|another_rotation|overwrite_', 'bad_saved_state',
     'our own remembered state is out of date, not the page'),
    (r'unvisited|no_candidate|candidates|nothing_left|no_node|not_observed|no_page', 'no_candidate',
     'there is no target to act on yet; the view must be moved to find one'),
    (r'not_full|cannot_start|incomplete|need_|requires?_|before_|must_|missing|no_control', 'missing_control',
     'a control the step needs is not present or not usable yet'),
    (r'exhaust|attempts?|retries|tries|budget|deadline|rounds?', 'attempts_exhausted',
     'the budget for this action is spent, so escalation rather than repetition'),
    (r'forfeit|give_?up|not_authorized|unauthori[sz]ed|refus|policy|banned|protected', 'refused_by_policy',
     'the action is not permitted, so no gesture or retry can make it legal'),
)

# Names that match a rule by accident and are known to belong elsewhere.
EXCEPTIONS = {
    # Shop receipts (shop_transaction.reconcile_purchase, 2026-12-10). Not stops: the exact
    # coin delta settled the purchase and the shelf's disagreement is written on the
    # receipt. The player: a wrong price is recorded, it does not stop the run.
    'the_bought_card_did_not_corroborate_the_exact_currency_delta': 'unreadable_text',
    'the_successor_shelf_could_not_corroborate_the_exact_currency_delta': 'unreadable_text',
    # "Prepare recognition pictures" (asset_fetch.py): some file could not be fetched or
    # was not the recorded file. Nothing unverified was written.
    'lix_bitmaps_incomplete': 'missing_control',
    # Mirror payout (reward_task.py, 2026-12-03): the game refused the Claim because the
    # modules on hand do not cover the offer. Nothing was charged; the rewards wait.
    'not_enough_enkephalin_modules_for_the_payout': 'refused_by_policy',
    # Stamina watch (stamina_watch.py, 2026-12-03): the client's local interface did not
    # answer, so the watch's schedule time could not be moved. Nothing was pressed.
    'client_not_reachable': 'missing_control',
    # Luxcavation daily (lux_run.py, 2026-12-01): the stage costs more modules than the
    # status bar shows, so Enter is not pressed.
    'not_enough_enkephalin_modules_for_the_stage': 'refused_by_policy',
    # Keyword fusion (fusion_grid / fusion_vision._keyword_fusion, 2026-11-29). Each one
    # closes the panel through Close and spends nothing.
    # The shop's manual weight box (shop_weights.parse, 2026-12-10): a pair that was not
    # used, printed back to the player; nothing is pressed for it.
    'not_name_equals_weight': 'bad_saved_state',
    'not_a_catalog_gift': 'bad_saved_state',
    'weight_outside_0_100': 'bad_saved_state',
    'named_twice': 'bad_saved_state',
    'no_gifts_of_other_keywords_make_an_upgrade': 'no_candidate',
    # The confirmed reward page fading out after it handed over (wiki 9.3.18).
    'no_new_reward_page_after_its_confirm': 'unreadable_text',
    'a_gift_tapped_for_the_keyword_fusion_did_not_load': 'attempts_exhausted',
    'the_ring_holds_more_gifts_than_the_plan': 'bad_saved_state',
    # A plan step, not a failure: the word "loading" reads as a loader state.
    'loading_a_gift_of_another_keyword_into_the_fusion': 'refused_by_policy',
    # FloorGiftTransaction.prepare observed a nonzero selection without either
    # matching scoped picks or an independent Owned baseline. Reconcile its
    # attribution; this is not permission to select again or invent a receipt.
    'floor_gift_selected_without_scoped_evidence': 'bad_saved_state',
    # its subject is a *catalogue*, not a page reading
    'Source revision coverage requires live catalogue reconciliation': 'missing_control',
    'ambiguous_catalogue_alias': 'bad_saved_state',
    # The payout executor read a page that was neither a reward page nor HOME. Live
    # packaged-mirror-20261120-205012 ended on it with every paid input already sent:
    # the page was the loader before HOME, and a later input-free read found HOME and
    # booked the run. The reading is what has to be redone; no input may be repeated.
    'Reward page or successor not proven': 'unreadable_text',
    # nothing on the shelf satisfies the plan *yet*: waiting for a refresh, not a failure
    'no_offer_matches_the_gift_plan_yet': 'no_candidate',
    # the successor of a skill replacement was never confirmed; same class as unverified_*
    'skill_successor_unproven': 'bad_saved_state',
    # Device tasks (2026-11-26). The record a task needs was never saved: run the detect
    # task; nothing on the page can supply it.
    'emulator_not_remembered': 'bad_saved_state',
    # The remembered emulator is one this project cannot start or close (no manager).
    'emulator_has_no_remembered_way_to_close': 'missing_control',
    'no_emulator_manager_beside_the_adb_in_use': 'missing_control',
    # The stop was sent and the bounded wait for its effect ran out.
    'game_still_in_front_after_stop': 'attempts_exhausted',
    'emulator_still_answers_after_shutdown': 'attempts_exhausted',
    # The port answers but Android did not finish booting inside the pretask's wait.
    'emulator_android_not_booted': 'attempts_exhausted',
    # The order-reading task (team_order_task.py): the page the player left open does not
    # show what the task reads, or a row of the team list was pressed and the page did
    # not follow.
    'team_order_cards_not_visible': 'missing_control',
    'team_order_numbers_unread': 'unreadable_text',
    'team_order_team_number_unread': 'unreadable_text',
    'team_order_row_press_did_not_select': 'attempts_exhausted',
    # The orders were read and the client's settings could not be written: its web
    # service is off or did not answer. The result carries the lines to paste.
    'team_orders_read_but_not_written': 'missing_control',
    # The Graces page: the owned stock was to be used and was not read; a card's price
    # is no multiple of its base cost; a level button was pressed twice without effect.
    'starlight_owned_balance_not_proven': 'unreadable_text',
    'grace_cost_is_not_a_known_level': 'bad_saved_state',
    'grace_level_not_set_after_two_presses': 'attempts_exhausted',
    # Why the client's settings could not be written (mxu_settings.py).
    'mxu_web_service_is_off': 'missing_control',
    'mxu_web_service_did_not_answer': 'missing_control',
    'mxu_configuration_not_recognised': 'bad_saved_state',
    'mxu_refused_the_configuration': 'refused_by_policy',
    'nothing_to_write': 'no_candidate',
}

_COMPILED = tuple((re.compile(pattern), kind, why) for pattern, kind, why in RULES)


def kind_for(name):
    """The class of one reason-like name, or None when nobody has classified it."""
    if not isinstance(name, str) or not name:
        return None
    if name in EXCEPTIONS:
        return EXCEPTIONS[name]
    for pattern, kind, _why in _COMPILED:
        if pattern.search(name):
            return kind
    return None


def why_for(kind):
    for _pattern, candidate, why in _COMPILED:
        if candidate == kind:
            return why
    return ''


# --- role first, class second ------------------------------------------------
# A third of the 189 names are not failures at all: they are *plan intents*
# ("battle_button_submits_the_team", "a_full_party_leaves_by_its_own_button").  Feeding
# those into the failure table asks "which recovery does this failure need?" about a
# sentence that describes a deliberate action, which is why the ratio looked hopeless.
# Classifying the role first is the architectural correction; the classes only apply to
# names that actually report a failure.
INTENT_RULES = (
    r'_(is|are|submits|leaves|opens|spends|keeps|moves|counts|draws|waits|pays|costs|becomes|starts|ends|names|records|reads|writes)_',
    r'^(a|the|an)_.*_(must|should|can|cannot|will)_',
)

OUTCOME_RULES = (
    r'^the_click_opened_the_next_page$',
    r'^the_party_moved_after_the_click$',
    r'^the_page_stayed_on_the_map_after_the_click$',
    r'^the_party_did_not_move_after_the_click$',
    r'^a_new_target_replaced_this_one_before_the_page_settled$',
    # What a device task ended with when it did what it was asked (device_tasks.py):
    # the emulator or the game is closed, or the emulator is remembered. Not failures.
    r'^(emulator|game)_(closed|remembered|already_closed)$',
    r'^emulator_address_remembered_without_a_way_to_start_it$',
    # The order-reading task read the teams it was asked for, or some of them, and put
    # them into the settings.
    r'^team_orders_(written_to_settings|partly_read)$',
    r'^mxu_settings_written$',
    # A Luxcavation daily ended as asked: the stage was cleared, or the day already
    # held its clear and nothing was pressed (lux_run.py).
    r'^lux_(stage_cleared|done_today)$',
    # The small dailies ended as asked (daily_tasks.py): something was claimed or
    # assembled, or there was nothing to do.
    r'^(pass_rewards_claimed|nothing_to_claim_on_the_pass|mail_claimed|no_mail_in_storage|modules_assembled)$',
    r'^not_enough_enkephalin_to_assemble$',
    # A daily found the game inside an unfinished Mirror run and left it alone.
    r'^left_for_the_mirror_run_in_progress$',
    # The stamina watch found the emulator in someone else's use (another list running,
    # another app in front) and came back later: nothing pressed, nothing failed.
    r'^stamina_watch_(left_for_the_(list_that_is_running|app_in_front)|could_not_tell_what_is_in_front)$',
    # The watch's schedule policy was moved to its next time.
    r'^watch_time_moved$',
    # "Prepare recognition pictures" put every Lix-origin bitmap in place.
    r'^lix_bitmaps_in_place$',
)

_INTENT = tuple(re.compile(pattern) for pattern in INTENT_RULES)
_OUTCOME = tuple(re.compile(pattern) for pattern in OUTCOME_RULES)


def role_of(name):
    """'outcome', 'intent', 'failure', or None when unclassified."""
    if not isinstance(name, str) or not name:
        return None
    for pattern in _OUTCOME:
        if pattern.search(name):
            return 'outcome'
    for pattern in _INTENT:
        if pattern.search(name):
            return 'intent'
    return 'failure'

# Imperative action names ("close_known_overlay_with_its_own_header_arrow",
# "win_rate_auto_assign") describe what the loop will *do*; they are intents that never
# had a verb in the middle of the sentence, which the pattern above required.
ACTION_VERBS = frozenset("""
close confirm claim pick open leave enter select assign return use buy sell fuse enhance
heal equip resume advance dismiss tap click press start submit finish take give refuse
cancel accept acknowledge skip scan read write victory settle collect
""".split())

FAILURE_MARKERS = (
    'not_', '_not', 'never', 'no_', 'cannot', 'missing', 'unknown', 'unread',
    'too_', 'exhaust', 'failed', 'invalid', 'unresolved', 'absent', 'incomplete',
    'refus', 'blocked', 'unproven', 'unavailable', 'unsupported', 'stale', 'dead',
    'require', 'must', 'need', 'short', 'budget', 'without', 'before_', 'after_',
)


def _looks_like_failure(name):
    lowered = name.lower()
    return any(marker in lowered for marker in FAILURE_MARKERS)


def role_of(name):
    """'outcome', 'intent', 'failure', or None when unclassified (later definition wins)."""
    if not isinstance(name, str) or not name:
        return None
    for pattern in _OUTCOME:
        if pattern.search(name):
            return 'outcome'
    for pattern in _INTENT:
        if pattern.search(name):
            return 'intent'
    if name.split('_', 1)[0].lower() in ACTION_VERBS and not _looks_like_failure(name):
        return 'intent'
    return 'failure'


# --- the shop / skill planner and the stillness classifier, mapped by hand ---------
# These are the last names whose class a pattern cannot decide honestly.  Each rule below
# names the reason it applies; anything still unmatched stays None and the ratchet in
# tests/test_reason_provenance.py keeps that number falling.
LATE_RULES = (
    (r'^(skill|shop|gift)_[a-z_]*unknown$', 'unreadable_text',
     'a field of the offer could not be read, so the reading is what must be redone'),
    (r'^(skill|shop|gift)_[a-z_]*(unavailable|no_gain|mismatch|not_bound|same_as)',
     'refused_by_policy',
     'the offer was read but does not satisfy the purchase policy, so no retry helps'),
    (r'^(skill|shop|gift)_[a-z_]*(unaffordable|blocked|duplicate|no_offer)',
     'refused_by_policy',
     'the offer violates a budget or ownership rule the game will not let us override'),
    (r'^unverified_', 'bad_saved_state',
     'an action whose effect was never confirmed leaves our record in doubt; re-derive '
     'it from the page rather than act on it'),
    (r'^the_page_is_(frozen|expected_to_be_static)|^the_wait_was_extended',
     'attempts_exhausted',
     'the peace was measured and the budget for waiting is spent'),
    (r'^the_(screen_is_still_changing|stillness_is_a_wait|run_kept_observing)',
     'unreadable_text',
     'the screen told us nothing stable to read, so observation is what must continue'),
    (r'provider|template|observation has no size|roi smaller|anchor needs',
     'missing_control',
     'a capability or geometry the step needs is absent, not misread'),
    (r'^minimize_enemy_strength$', 'refused_by_policy',
     'a planning preference, not a failure: it declines an offer that weakens the team'),
    (r'^route_kind_unknown$', 'unreadable_text',
     'the path kind was not read, so the reading is what must be redone'),
)

_LATE = tuple((re.compile(pattern), kind, why) for pattern, kind, why in LATE_RULES)


def kind_for(name):
    """The class of one reason-like name, or None when nobody has classified it.

    Later definitions win: this one adds LATE_RULES to the patterns above.
    """
    if not isinstance(name, str) or not name:
        return None
    if name in EXCEPTIONS:
        return EXCEPTIONS[name]
    for pattern, kind, _why in _COMPILED + _LATE:
        if pattern.search(name):
            return kind
    return None


# --- the shapes the earlier patterns missed ----------------------------------------
# `caption_not_read`, `auto_assign_buttons_not_present` and `current_position_not_proven`
# survived every rule above because they say "not X" instead of "unreadable"/"missing".
# The negative form is the most common one in this repository, so it gets its own rules.
NEGATIVE_RULES = (
    (r'_not_(read|identified|registered|recogni[sz]ed|found|visible)$|_(not_)?read_', 'unreadable_text',
     'a reading that did not happen; the text is what must be redone'),
    (r'_not_present$|_not_found$|_absent$', 'missing_control',
     'a control the step needs is not on the page'),
    (r'_not_proven$|_unproven$', 'bad_saved_state',
     'a fact we believed was never confirmed, so it must be re-derived'),
    (r'_too_short$|_too_small$|_no_size$|_has_no_size$', 'unreadable_text',
     'the region was found but is not readable, so the reading is what must be redone'),
    (r'_unknown$', 'unreadable_text',
     'a field could not be read at all'),
)

_NEG = tuple((re.compile(p), k, w) for p, k, w in NEGATIVE_RULES)


def kind_for(name):
    """The class of one reason-like name, or None when nobody has classified it.

    Final definition: EXCEPTIONS, then the specific patterns, then the negative forms.
    """
    if not isinstance(name, str) or not name:
        return None
    if name in EXCEPTIONS:
        return EXCEPTIONS[name]
    for pattern, kind, _why in _COMPILED + _LATE + _NEG:
        if pattern.search(name):
            return kind
    return None


# --- corpus names the patterns still missed, and the two calibrations --------------
# Measured on 124 retained runs (tools/reports/audit_hold_gap.py): 43 of 266 named failures
# still reached `hold`.  Six names accounted for all of them, and they showed two
# distinct shapes:
#   * progress words -- `..._after_wait`, `_stalled`, `_repeated`, `steps_passed`: the
#     engine did act, ran out of budget or repeated itself, so the budget is spent.
#   * prose -- `Grace balance changed outside verified purchases`: not snake_case at all,
#     so no word-root rule could have seen it.
PROGRESS_RULES = (
    (r'_after_wait$|_stalled$|_repeated$|steps_passed|_exhausted$|no_progress',
     'attempts_exhausted',
     'the engine acted and did not progress; the budget, not the reading, is the problem'),
)

PROSE_RULES = (
    (r'balance|purchas|scope|ledger|rotat|receipt', 'bad_saved_state',
     'a bookkeeping fact disagrees with the page: our record is what is in doubt'),
    (r'unread|not read|cannot read|unidentif|caption', 'unreadable_text',
     'a sentence about a reading that did not happen'),
)

#: A name that says the *reading* failed is about the reading, even when it also mentions
#: a saved page.  Without this, `bad_saved_state` (which matches `saved|resume|stale`)
#: swallowed 180 of 223 classified failures and made the distribution meaningless.
READ_MARKERS = re.compile(r'read|ocr|caption|visible|identif|unread', re.I)
SAVED_MARKERS = re.compile(r'saved|resume|stale|dead|another_rotation', re.I)

_PROGRESS = tuple((re.compile(p), k, w) for p, k, w in PROGRESS_RULES)
_PROSE = tuple((re.compile(p), k, w) for p, k, w in PROSE_RULES)


def kind_for(name):
    """The class of one reason-like name, or None when nobody has classified it."""
    if not isinstance(name, str) or not name:
        return None
    if name in EXCEPTIONS:
        return EXCEPTIONS[name]
    for pattern, kind, _why in _PROGRESS:
        if pattern.search(name):
            return kind
    if ' ' in name:
        for pattern, kind, _why in _PROSE:
            if pattern.search(name):
                return kind
    # Reading beats bookkeeping when a name mentions both.
    if READ_MARKERS.search(name) and not SAVED_MARKERS.search(name):
        return 'unreadable_text'
    for pattern, kind, _why in _COMPILED + _LATE + _NEG:
        if pattern.search(name):
            return kind
    return None


# The last nine, measured down from 43: three prose sentences about a successor that was
# never proven, three snake_case names the patterns did not reach, and one mode.
LAST_RULES = (
    (r'successor .* (never held|not proven)|never held', 'bad_saved_state',
     'the page we expected to follow never matched what the bookkeeping said'),
    (r'_not_unique$', 'unreadable_text',
     'the reading produced several equally valid answers, so the reading is the problem'),
    (r'mismatch', 'bad_saved_state',
     'two records of the same fact disagree'),
    (r'^observe_only$', 'refused_by_policy',
     'the run was asked not to act, so stopping is the policy being obeyed'),
)

_LAST = tuple((re.compile(p), k, w) for p, k, w in LAST_RULES)


def kind_for(name):
    """The class of one reason-like name, or None when nobody has classified it."""
    if not isinstance(name, str) or not name:
        return None
    if name in EXCEPTIONS:
        return EXCEPTIONS[name]
    for pattern, kind, _why in _LAST:
        if pattern.search(name):
            return kind
    for pattern, kind, _why in _PROGRESS:
        if pattern.search(name):
            return kind
    if ' ' in name:
        for pattern, kind, _why in _PROSE:
            if pattern.search(name):
                return kind
    if READ_MARKERS.search(name) and not SAVED_MARKERS.search(name):
        return 'unreadable_text'
    for pattern, kind, _why in _COMPILED + _LATE + _NEG:
        if pattern.search(name):
            return kind
    return None


MORE_LAST = (
    (r'is not (independently )?proven$', 'bad_saved_state',
     'the page was read but the fact it implies was never confirmed'),
    (r'^stop_page_reached$', 'refused_by_policy',
     'a terminal page is where we deliberately stop, not a failure'),
)

_MORE = tuple((re.compile(p), k, w) for p, k, w in MORE_LAST)


def kind_for(name):
    """The class of one reason-like name, or None when nobody has classified it."""
    if not isinstance(name, str) or not name:
        return None
    if name in EXCEPTIONS:
        return EXCEPTIONS[name]
    for pattern, kind, _why in _MORE + _LAST:
        if pattern.search(name):
            return kind
    for pattern, kind, _why in _PROGRESS:
        if pattern.search(name):
            return kind
    if ' ' in name:
        for pattern, kind, _why in _PROSE:
            if pattern.search(name):
                return kind
    if READ_MARKERS.search(name) and not SAVED_MARKERS.search(name):
        return 'unreadable_text'
    for pattern, kind, _why in _COMPILED + _LATE + _NEG:
        if pattern.search(name):
            return kind
    return None
