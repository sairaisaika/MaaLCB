"""A team edit held for the run in progress is applied when the next run of the task begins.

Live 2026-11-29: team 2's written keyword order (烧充震) was held while a run was in
progress ("kept_for_the_run": 2), and the next run inside the same task still played the
old keywords, because settings were only applied when a task started.
"""
from pathlib import Path
from maalimbus.mirror.whole_source import whole_file

ROOT = Path(__file__).resolve().parents[1]


def test_the_runner_calls_the_hook_before_a_new_run_starts():
    source = whole_file(ROOT / 'src/maalimbus/mirror/runner.py')
    at = source.index("hook=getattr(self,'on_new_run',None)")
    assert source.index("if not (self.store.data or {}).get('active'):") < at < source.index(
        'self.run_id=self.store.start()', at)


def test_the_agent_binds_the_full_settings_apply():
    source = whole_file(ROOT / 'agent/recognition.py')
    assert 'loop.on_new_run=_apply_settings_for_the_next_run' in source
    body = source[source.index('def _apply_settings_for_the_next_run'):source.index('loop.on_new_run=')]
    assert 'GlobalSettingsAction(self.recognition).apply(context)' in body
