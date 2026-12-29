"""Stable and beta update channels, and the check that now actually runs.

Asked for on 2026-11-29, after MaaEnd: a choice between the stable and the beta channel.
Tags follow MaaEnd (`vX.Y.Z`, `vX.Y.Z-beta.N`, `vX.Y.Z-rc.N`). The updater existed but
ran only from a launcher nobody starts, so the installed Agent now checks once per task
list and arms the launcher to install after the app closes.
"""
import json
import sys
from pathlib import Path

import pytest

from maalimbus.release import releases, software_update, startup_update
from maalimbus.common import versions
from maalimbus.release.update_stage import StageError, select_assets

ROOT = Path(__file__).resolve().parents[1]


def release(tag, prerelease=False, draft=False):
    return dict(tag_name=tag, prerelease=prerelease, draft=draft, assets=[])


def test_versions_order_like_semver():
    tags = ['v0.1.3', 'v0.2.0-beta.1', 'v0.2.0-beta.2', 'v0.2.0-rc.1', 'v0.2.0', 'v0.10.0']
    assert sorted(tags, key=versions.key) == tags
    assert versions.newer('v0.2.0', 'v0.2.0-rc.1') and not versions.newer('v0.2.0-beta.1', 'v0.2.0')
    for bad in ('v0.1', 'v0.2.0-alpha.1', 'v0.2.0-ci.20261129', '', None):
        assert not versions.valid(bad) and not versions.newer(bad, 'v0.1.0')


def test_each_channel_takes_only_its_releases():
    listed = [release('v0.2.0-beta.3', True), release('v0.1.9'), release('v0.3.0-beta.1', True, draft=True),
              release('v0.2.0-beta.4', False),           # a beta tag published as a full release
              release('v0.1.10', True)]                   # a full tag marked pre-release
    assert versions.best(listed, 'stable')['tag_name'] == 'v0.1.9'
    assert versions.best(listed, 'beta')['tag_name'] == 'v0.2.0-beta.3'
    assert versions.best([release('v0.2.0-rc.1', True), release('v0.2.0')], 'beta')['tag_name'] == 'v0.2.0'
    with pytest.raises(ValueError):
        versions.eligible(listed[0], 'alpha')


def test_staging_refuses_a_prerelease_on_the_stable_channel():
    with pytest.raises(StageError, match='update channel'):
        select_assets(release('v0.2.0-beta.1', True), 'sairaisaika/MaaLCB')
    # On the beta channel the release passes the channel gate and reaches the asset checks.
    with pytest.raises(StageError, match='Windows package'):
        select_assets(release('v0.2.0-beta.1', True), 'sairaisaika/MaaLCB', 'beta')


def test_the_beta_channel_reads_the_release_list(tmp_path):
    asked = []

    def transport(url, headers, proxy):
        asked.append(url)
        return 200, {'ETag': 'x'}, [release('v0.1.9'), release('v0.2.0-beta.2', True)]
    client = releases.ReleaseClient(tmp_path / 'state.json', transport=transport, channel='beta')
    result = client.check(now=0)
    assert asked == ['https://api.github.com/repos/sairaisaika/MaaLCB/releases?per_page=30']
    assert result['release']['tag_name'] == 'v0.2.0-beta.2'
    stable = releases.ReleaseClient(tmp_path / 'stable.json', channel='stable',
                                    transport=lambda url, h, p: (asked.append(url), (404, {}, None))[1])
    stable.check(now=0)
    assert asked[-1].endswith('/releases/latest')


def gui(tmp_path, **choices):
    (tmp_path / 'config').mkdir(exist_ok=True)
    (tmp_path / 'config/mxu-MaaLimbus.json').write_text(json.dumps({'globalOptionValues': {
        key: {'type': 'select', 'caseName': value} for key, value in choices.items()}}), encoding='utf-8')


def test_the_channel_comes_from_the_settings(tmp_path):
    assert startup_update.update_channel(tmp_path) == 'stable'
    gui(tmp_path, software_update_channel='beta')
    assert startup_update.update_channel(tmp_path) == 'beta'
    gui(tmp_path, software_update_channel='nightly')
    with pytest.raises(StageError):
        startup_update.update_channel(tmp_path)


def armed(tmp_path, newer=True, packaged=None):
    info = {} if packaged is None else {'packaged_app': packaged}
    (tmp_path / 'build-info.json').write_text(json.dumps(info), encoding='utf-8')
    started = []
    check = lambda app, channel: dict(newer_available=newer, available_version='v0.2.0-beta.1')
    record, line = software_update.check_and_arm(
        tmp_path, check=check, start=lambda app: started.append(app) or 'install_after_exit_armed')
    return record, line, started


def test_a_new_version_arms_the_install_after_exit(tmp_path):
    gui(tmp_path, software_update_channel='beta')
    record, line, started = armed(tmp_path)
    assert started == [tmp_path] and record['install'] == 'install_after_exit_armed'
    assert 'v0.2.0-beta.1（公测版）' in line and '关闭后' in line


def test_a_development_build_is_only_told(tmp_path):
    record, line, started = armed(tmp_path, packaged=False)
    assert not started and record['install'] == 'development_build_not_replaced' and '开发版' in line


def test_nothing_newer_or_switched_off_says_nothing(tmp_path):
    assert armed(tmp_path, newer=False)[1:] == (None, [])
    gui(tmp_path, software_auto_update='disabled')
    assert software_update.check_and_arm(tmp_path, check=None, start=None) == (dict(status='disabled'), None)


def test_only_the_installed_agent_checks_and_only_once(tmp_path, monkeypatch):
    monkeypatch.setitem(software_update._LIST, 'checked', False)
    assert software_update.once_per_list(tmp_path, thread=False) is False     # source run
    monkeypatch.setattr(software_update, 'check_and_arm', lambda app: (dict(status='current'), None))
    assert software_update.once_per_list(tmp_path, thread=False, installed=True) is True
    assert software_update.once_per_list(tmp_path, thread=False, installed=True) is False
    assert json.loads((tmp_path / 'build/software-update-check.json').read_text(encoding='utf-8')) == {
        'status': 'current'}


def test_the_launcher_waits_until_the_app_is_closed():
    sys.path.insert(0, str(ROOT / 'tools'))
    import launch_app
    answers = iter([StageError('Application is still running')] * 3 + [None])
    def check(app):
        answer = next(answers)
        if answer:
            raise answer
    slept = []
    assert launch_app.wait_until_closed(Path('app'), check=check, sleep=slept.append, interval=10) == 30
    assert slept == [10, 10, 10]
    with pytest.raises(StageError):
        launch_app.wait_until_closed(Path('app'), check=lambda app: (_ for _ in ()).throw(
            StageError('Application is still running')), sleep=lambda s: None, limit=20, interval=10)


def test_the_settings_offer_both_switches():
    pi = json.loads((ROOT / 'assets/interface.json').read_text(encoding='utf-8'))
    assert [c['name'] for c in pi['option']['software_update_channel']['cases']] == ['stable', 'beta']
    assert pi['option']['software_update_channel']['default_case'] == 'stable'
    assert pi['option']['software_auto_update']['default_case'] == 'enabled'
