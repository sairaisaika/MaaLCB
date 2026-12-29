"""The rotation the player sets reaches the next run of a task that opened on an unpaid run.

Live pi-20261210-080756: the Mirror task opened while the previous run (team 2) still
waited for its payout, so its store held the old queue [2]. After the payout the player's
rotation 1-7 was written to the ledger, and the store's own start wrote [2] back over it:
the next run took team 2 again. The same stale scope logged the steps home and into the
next run as "第 5 层第 n 步".
"""
from pathlib import Path
from types import SimpleNamespace

import pytest

from maalimbus.common.storage import RunStore, read_json, write_json
from maalimbus.mirror.whole_source import whole_file

ROOT = Path(__file__).resolve().parents[1]


def teams(*slots):
    return [SimpleNamespace(slot=s) for s in slots]


def test_a_queue_written_after_the_payout_is_what_the_next_run_takes(tmp_path):
    path = tmp_path / 'user-run-ledger.json'
    write_json(path, dict(version=1, team_slots=[2], rotation=0, completed_runs=1,
                          active=dict(id='paid', team=2, floors=[1, 2, 3, 4, 5]), receipts=[]))
    store = RunStore(path, teams(2))
    # The payout settles the run, and the settings write the new queue, both on the file.
    settled = read_json(path)
    settled.update(active=None, team_slots=[1, 2, 3, 4, 5, 6, 7], rotation=2)
    write_json(path, settled)
    store.data = dict(store.data, active=None)
    store.reload_between_runs()
    run = store.start()
    held = read_json(path)
    assert held['team_slots'] == [1, 2, 3, 4, 5, 6, 7]
    assert held['active']['id'] == run and held['active']['team'] == 3


def test_an_open_run_is_never_reloaded_under(tmp_path):
    path = tmp_path / 'user-run-ledger.json'
    write_json(path, dict(version=1, team_slots=[2], rotation=0, completed_runs=0,
                          active=dict(id='open', team=2), receipts=[]))
    store = RunStore(path, teams(2))
    write_json(path, dict(read_json(path), team_slots=[1, 2], active=None))
    store.reload_between_runs()
    assert store.slots == [2] and store.data['active']['id'] == 'open'


@pytest.mark.parametrize('change', [dict(team_slots=[]), dict(team_slots=[1, 1]),
                                    dict(rotation=3), dict(active=dict(id='other'))])
def test_an_unusable_ledger_between_runs_stops_before_a_start(tmp_path, change):
    path = tmp_path / 'user-run-ledger.json'
    write_json(path, dict(version=1, team_slots=[2], rotation=0, completed_runs=0,
                          active=None, receipts=[]))
    store = RunStore(path, teams(2))
    write_json(path, dict(read_json(path), **change))
    with pytest.raises(ValueError):
        store.reload_between_runs()


def test_the_runner_reloads_after_the_settings_and_before_the_start():
    source = whole_file(ROOT / 'src/maalimbus/mirror/runner.py')
    hook = source.index("hook=getattr(self,'on_new_run',None)")
    reload = source.index('self.store.reload_between_runs()', hook)
    assert hook < reload < source.index('self.run_id=self.store.start()', hook)


def test_the_log_names_a_floor_only_while_its_run_is_open():
    from maalimbus.mirror.runner import MirrorRunner
    runner = MirrorRunner.__new__(MirrorRunner)
    runner.run_id = 'paid'
    runner.store = SimpleNamespace(data=dict(active=None))
    assert runner._run_is_open() is False
    runner.store = SimpleNamespace(data=dict(active=dict(id='paid')))
    assert runner._run_is_open() is True
    runner.store = None
    assert runner._run_is_open() is True
    source = whole_file(ROOT / 'src/maalimbus/mirror/runner.py')
    assert 'if themes is not None and self._run_is_open() else None' in source
