import hashlib
import json
from pathlib import Path

import pytest

from maalimbus.common.storage import INTERFACE_LIMIT, read_json, write_json
from maalimbus.release.update_install import metadata, validate_install
from maalimbus.release.update_stage import StageError


def setup(tmp_path):
    old = tmp_path/'app'
    old.mkdir()
    identity = {'name': 'MaaLimbus', 'interface_version': 2,
                'github': 'https://github.com/sairaisaika/MaaLCB', 'version': 'v0.1.0'}
    write_json(old/'interface.json', identity)
    (old/'MaaLimbus.exe').write_bytes(b'old')
    for name in ('config', 'logs', 'evidence', 'build'):
        (old/name/'nested').mkdir(parents=True)
        (old/name/'nested/private.json').write_bytes(b'private sentinel')
    stage = tmp_path/'stage'
    package = stage/'package'
    package.mkdir(parents=True)
    identity['version'] = 'v0.2.0'
    write_json(package/'interface.json', identity)
    for name in ('MaaLimbus.exe', 'LICENSE', 'build-info.json',
                 'agent/MaaLimbusAgent.exe', 'runner/MaaLimbusRunner.exe',
                 'launcher/MaaLimbusLauncher.exe', 'maafw/MaaAgentBinary/maatouch/universal/maatouch'):
        file = package/name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b'new public fixture')
    write_json(package/'package-manifest.json', {
        file.relative_to(package).as_posix(): hashlib.sha256(file.read_bytes()).hexdigest()
        for file in package.rglob('*') if file.is_file()})
    write_json(stage/'stage-result.json', {'status': 'staged', 'installed': False,
                                         'version': 'v0.2.0', 'package': str(package)})
    return stage, old, tmp_path/'controller.lock'


@pytest.mark.parametrize('fault', ['hash', 'identity', 'version', 'source_checkout', 'lock_inside', 'downgrade'])
def test_invalid_stage_or_install_never_replaces_old_files(tmp_path, fault):
    stage, old, lock = setup(tmp_path)
    if fault == 'hash':
        (stage/'package/MaaLimbus.exe').write_bytes(b'tampered')
    if fault == 'identity':
        write_json(old/'interface.json', {'name': 'AnotherApp'})
    if fault == 'version':
        record = json.loads((stage/'stage-result.json').read_text())
        record['version'] = 'v9.0.0'
        write_json(stage/'stage-result.json', record)
    if fault == 'source_checkout':
        (old/'.git').mkdir()
    if fault == 'lock_inside':
        lock = old/'build/controller.lock'
    if fault == 'downgrade':
        info = json.loads((old/'interface.json').read_text())
        info['version'] = 'v3.0.0'
        write_json(old/'interface.json', info)
    with pytest.raises(StageError):
        validate_install(stage, old, lock)
    assert (old/'MaaLimbus.exe').read_bytes() == b'old'


def test_linked_private_directory_is_rejected(tmp_path):
    paths = setup(tmp_path)
    outside = tmp_path/'outside'
    outside.mkdir()
    try:
        (paths[1]/'config/linked').symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip('Host lacks symlink permission')
    with pytest.raises(StageError):
        validate_install(*paths)
    assert (paths[1]/'MaaLimbus.exe').read_bytes() == b'old'


def test_the_project_interface_is_read_with_its_own_limit(tmp_path):
    # The ProjectInterface carries an option table for every identity (708 options,
    # 3.7 MB on 2026-10-12), so the private-state limit must not be applied to it --
    # that guard rejected the packaged app on its own install.
    interface = tmp_path / 'interface.json'
    interface.write_text(json.dumps({'name': 'MaaLimbus', 'interface_version': 2,
                                     'version': 'v0.1.0', 'label': 'MaaLimbus',
                                     'github': 'https://github.com/sairaisaika/MaaLCB',
                                     'padding': 'x' * (3 * 1024 * 1024)}), encoding='utf-8')
    assert interface.stat().st_size > 2 * 1024 * 1024
    with pytest.raises(ValueError):
        read_json(interface)
    assert read_json(interface, limit=INTERFACE_LIMIT)['name'] == 'MaaLimbus'
    assert metadata(tmp_path)['version'] == 'v0.1.0'
    # The identity checks themselves still fail closed.
    broken = json.loads(interface.read_text(encoding='utf-8'))
    broken['github'] = 'https://github.com/someone/else'
    interface.write_text(json.dumps(broken), encoding='utf-8')
    with pytest.raises(StageError):
        metadata(tmp_path)
