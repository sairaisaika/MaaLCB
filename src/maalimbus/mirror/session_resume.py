"""Once per session: settle what the previous session of the same run left open.

Every transaction record survives a restart, and until 2026-11-29 each one was settled
only when its own page came back. A game closed in the middle of something (a stop that
closed it, the app quit, a crash) therefore resumed into records that no page would
answer, and each module found that out on its own and stopped the run. Six of sixteen
stops from 2026-11-26 to 11-29 were of that kind: a battle still owed (three times), a
team page the game had emptied, a skill purchase whose question was never answered, and
a native step that failed while the game was still loading.

`arm` runs once per runner before the first step; `reconcile` runs on every named page
until the first page inside the dungeon, and applies one table:

========================================  ============  =====================================
record and stage                          could spend?  after a restart
========================================  ============  =====================================
shop: card picked, chooser opened,        no            retired on any decisive page that is
chooser's Confirm                                       not a shop page
shop: purchase or refresh Confirm,        maybe         outside the dungeon: held (no stop);
gift notice, skill question's Confirm                   inside it on a non-shop page: booked
                                                        as "outcome unknown" (a bought item
                                                        leaves the shelf, so nothing is
                                                        bought twice); on the shop: settled
                                                        as before from the coin change
team picks not submitted                  no            reset on any page but the team page
starlight purchase                        maybe         inside the dungeon, not on the
                                                        starlight page: "outcome unknown"
initial gift pick                         no            inside the dungeon, not on its page
theme pack choice                         no            retired when the pack page is back
previous session ended in a battle        --            the first map offers the party's own
                                                        node once (the battle is owed)
========================================  ============  =====================================

Floor gifts, the run's entry record and the reward claim already wait for their own
pages without stopping, and are left as they are. Nothing here sends input.
"""
import json
from pathlib import Path

#: Pages before the run is re-entered: nothing about the dungeon is decided yet.
OUTSIDE_RUN = frozenset(('HOME', 'DRIVE', 'MIRROR_ENTRY', 'RESUME_DIALOG', 'TITLE'))
#: Stable pages inside the dungeon: the first one ends the reconciliation.
IN_RUN = frozenset(('MAP', 'NODE_PANEL', 'PRE_BATTLE_TEAM', 'BATTLE_HUD', 'BATTLE_PLANNING',
                    'THEME_PACKS', 'STAR_GRACES', 'INITIAL_GIFTS', 'SHOP', 'GIFT_PICK',
                    'REWARD_CARD', 'EVENT_CHOICE', 'DUNGEON_TEAM'))
#: Where a shop record can still be answered.
SHOP_PAGES = frozenset(('SHOP', 'SHOP_PURCHASE', 'UNKNOWN_DIALOG', 'GIFT_GET'))
#: Shop stages before anything could be paid.
SHOP_NO_SPEND = frozenset((('purchase', 'card_intent'), ('skill_service', 'skill_open_intent'),
                           ('skill_replacement', 'skill_confirm_intent')))
#: Where the team picks are answered.
TEAM_PAGES = frozenset(('PRE_BATTLE_TEAM', 'DEPLOYMENT', 'DEPLOYMENT_RESET'))
#: A previous session that last saw one of these ended in (or right before) a battle.
BATTLE_PAGES = frozenset(('BATTLE_HUD', 'BATTLE_PLANNING', 'BATTLE_RESULT', 'BATTLE_TIP',
                          'BATTLE_DEFEAT', 'BATTLE_VICTORY', 'PRE_BATTLE_TEAM', 'DEFEAT'))


def previous_page(directory, run_id, *, limit=12):
    """The last page the previous session of `run_id` saw, or None.

    Read from the newest earlier run folder of the same runtime that belongs to this run:
    its `agent-result.json` (`last_page_observation`), or, for a session that was killed
    before it could write one, the last observed scene in its journal.
    """
    current = Path(directory)
    runtime = current.parent
    try:
        folders = sorted((p for p in runtime.iterdir() if p.is_dir() and p.name < current.name),
                         reverse=True)[:limit]
    except OSError:
        return None
    for folder in folders:
        result = folder / 'agent-result.json'
        try:
            data = json.loads(result.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            data = None
        if isinstance(data, dict) and (data.get('run_ledger') or {}).get('run') == run_id:
            return (data.get('last_page_observation') or {}).get('page')
        scope, scene = None, None
        try:
            lines = (folder / 'events.jsonl').read_text(encoding='utf-8', errors='replace').splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get('event') == 'mirror_loop_start':
                scope = row.get('run_scope')
            elif row.get('event') == 'map_observed' and row.get('scene'):
                scene = row['scene']
        if scope == run_id:
            return scene
    return None


def carry(loop):
    """What a loop that ended inside this task leaves open for the one built after it.

    `previous_page` reads the folders of earlier tasks, so a loop rebuilt in the same task
    was told where the previous task had stopped, not where the broken loop had been.
    """
    state = getattr(loop, 'state', None) or {}
    page, unsettled = state.get('last_named_page'), state.get('session_resume') or {}
    if page is None or page in OUTSIDE_RUN:
        # It never got back into the dungeon: what it was armed with is still open.
        page = unsettled.get('previous_page') or page
    return dict(previous_page=page,
                battle_may_be_owed=page in BATTLE_PAGES or bool(state.get('battle_may_be_owed')))


def arm(loop):
    """What this session has to settle, or None when no run of this scope is open."""
    store = getattr(loop, 'store', None)
    active = ((store.data or {}).get('active') if store is not None else None) or {}
    if not active or active.get('id') != getattr(loop, 'run_id', None):
        return None
    if getattr(loop, 'carried', None) is not None:
        return dict(loop.carried, hold=False)
    directory = getattr(loop, 'directory', None)
    page = previous_page(directory, loop.run_id) if directory is not None else None
    return dict(previous_page=page, battle_may_be_owed=page in BATTLE_PAGES, hold=False)


def _own(tx, scope):
    data = getattr(tx, 'data', None) or {}
    return data if data.get('scope') == scope else None


def reconcile(loop, page, frame_path):
    """Apply the table to `page`; returns the actions taken, each a dict for the journal."""
    resume = loop.state.get('session_resume')
    if not resume or (page not in OUTSIDE_RUN and page not in IN_RUN):
        return []
    scope = loop.run_id
    actions, hold = [], False

    shop = getattr(loop, 'shop_transaction', None)
    data = _own(shop, scope)
    pending = (data or {}).get('pending')
    if pending and page not in SHOP_PAGES:
        stage = (pending.get('kind'), pending.get('stage'))
        if stage in SHOP_NO_SPEND:
            shop.retire_after_restart(scope, pending['visit'], frame_path, spent=False)
            actions.append(dict(record='shop', stage='%s/%s' % stage, outcome='not_bought', page=page))
        elif page in IN_RUN:
            shop.retire_after_restart(scope, pending['visit'], frame_path, spent=None)
            actions.append(dict(record='shop', stage='%s/%s' % stage, outcome='unknown', page=page))
        else:
            hold = True

    team = getattr(loop, 'deployment_transaction', None)
    data = _own(team, scope)
    if (data and not data.get('submitted') and page not in TEAM_PAGES
            and (data.get('pending') or data.get('submit_pending') or data.get('sequence'))):
        team.retire_after_restart(scope, page)
        actions.append(dict(record='deployment', stage='picks', outcome='reset', page=page))

    grace = getattr(loop, 'grace_transaction', None)
    data = _own(grace, scope)
    if data and data.get('pending') and page in IN_RUN and page != 'STAR_GRACES':
        grace.retire_after_restart(scope, page)
        actions.append(dict(record='grace', stage='purchase', outcome='unknown', page=page))

    initial = getattr(loop, 'initial_transaction', None)
    data = _own(initial, scope)
    if data and data.get('pending') and page in IN_RUN and page != 'INITIAL_GIFTS':
        initial.retire_after_restart(scope, page)
        actions.append(dict(record='initial_gift', stage='pick', outcome='retired', page=page))

    theme = getattr(loop, 'theme_transaction', None)
    data = _own(theme, scope)
    if data and data.get('pending') and page == 'THEME_PACKS':
        theme.retire_after_restart(scope, page)
        actions.append(dict(record='theme_pack', stage='choice', outcome='retired', page=page))

    resume['hold'] = hold
    if page in IN_RUN:
        # The first page inside the dungeon settles the session; an owed battle is
        # answered by the map (`battle_may_be_owed`), once.
        if resume.get('battle_may_be_owed'):
            loop.state['battle_may_be_owed'] = True
        loop.state['session_resume'] = None
    return actions
