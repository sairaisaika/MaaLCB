"""Which build is playing, and what the ledger is told about its runs."""
from __future__ import annotations


from ..common.runtime_paths import ROOT
from .frames import frame_file
from .run_wiring import settle

def record_ledger_event(store, run_id, directory, page, plan, floor_now, journal=None, *,
                        collect_learning=True):
    """Record every ledger event this page settles, each proved by its own frame.

    The rule and the loop live in ``maalimbus.mirror.run_wiring.settle`` so they can be tested
    without a device; this wrapper hands them the frame the event must name and journals
    what was recorded (or refused).
    """
    proof = frame_file(directory)
    if proof is None:
        return []

    def note(event):
        if journal is not None:
            journal.record('run_ledger_event', kind=event.kind, floor=event.floor,
                           evidence=str(proof))

    def refuse(event, error):
        if journal is not None:
            journal.record('run_ledger_refused', kind=event.kind, floor=event.floor,
                           evidence=str(proof), reason=str(error))

    # Capture the settled scope before entry_returned archives it and rotates.
    scope=((store.data or {}).get('active') or {}).get('id')
    events=settle(store, page=page, reason=plan.get('reason'),
                  floor=floor_now if page == 'MAP' else None, proof=proof,
                  on_event=note, on_refusal=refuse)
    if events and collect_learning:
        from ..shop.shop_outcomes import refresh_scope
        refresh_scope(store.path.parent,scope or ((store.data or {}).get('active') or {}).get('id'),
                      trigger='ledger:'+','.join(event.kind for event in events),journal=journal)
    return events


def _completed_runs(store):
    """The ledger's all-time verified-run total, or 0 when it cannot be read."""
    try:
        return int((store.data or {}).get('completed_runs') or 0)
    except (AttributeError, TypeError, ValueError):
        return 0


def _build_id():
    """The commit this app was frozen from, or None when it cannot be read.

    A recovery recorded without it cannot be compared against a fix: the audit read
    196 recoveries with `named: 0` and called the decision table dead, when every one
    of them predated the recorder (`frozen build: 5973462a`).  Recording the build
    beside the decision makes "0 named" mean one thing only.
    """
    import json
    for candidate in (ROOT / 'build-info.json', ROOT / 'dist' / 'MaaLimbus' / 'build-info.json'):
        try:
            return json.loads(candidate.read_text(encoding='utf-8')).get('source_commit')
        except (OSError, ValueError):
            continue
    return None
