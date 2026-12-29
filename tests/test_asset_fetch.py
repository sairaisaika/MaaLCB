"""Fetching the Lix-origin bitmaps: only the recorded file is ever written.

No game picture is used here: the "bitmaps" are tiny PNG headers made in the test, and
the manifest is a stand-in with the real one's shape.
"""
import hashlib
import io
import json
import struct
import urllib.error

import pytest

from maalimbus.release import asset_fetch, local_assets

COMMIT = '431b432e22f0b0da08b95d7c478fa213be20b3e8'


def png(width, height, salt=b''):
    return b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR' + struct.pack('>II', width, height) + b'\x08\x06\x00\x00\x00' + salt


FILES = {'img/gifts/a.png': png(17, 16, b'a'), 'img/gifts/b.png': png(40, 40, b'b'), 'img/battle/c.png': png(8, 8, b'c')}


def installation(tmp_path):
    rows = [dict(path='image/gifts/a.png', source='img/gifts/a.png', origin='lix', group='gifts'),
            dict(path='image/gifts/b.png', source='img/gifts/b.png', origin='lix', group='gifts'),
            dict(path='image/battle/c.png', source='img/battle/c.png', origin='lix', group='battle'),
            dict(path='image/map/node.png', origin='own-capture', group='map', sha256='0' * 64, size=[23, 19])]
    for row in rows[:3]:
        data = FILES[row['source']]
        row.update(sha256=hashlib.sha256(data).hexdigest(), size=list(local_assets.png_size(data)))
    manifest = dict(version=1, root='assets/resource/base', files=rows,
                    lix=dict(repository='https://github.com/HSLix/LixAssistantLimbusCompany', commit=COMMIT,
                             local_checkout='sources/upstream/LixAssistantLimbusCompany'),
                    groups={name: dict(feature=name, import_tool='tool') for name in ('gifts', 'battle', 'map')})
    base = tmp_path / 'assets/resource/base'
    base.mkdir(parents=True)
    (base / 'local-assets.json').write_text(json.dumps(manifest), encoding='utf-8')
    return tmp_path, base


class Server:
    def __init__(self, files=FILES, broken=()):
        self.files, self.broken, self.asked = dict(files), set(broken), []

    def __call__(self, request, timeout=None):
        url = request.full_url
        self.asked.append((url, request.get_header('User-agent')))
        prefix = 'https://raw.githubusercontent.com/HSLix/LixAssistantLimbusCompany/%s/' % COMMIT
        assert url.startswith(prefix)
        name = url[len(prefix):]
        if name in self.broken or name not in self.files:
            raise urllib.error.URLError('not found')
        return io.BytesIO(self.files[name])


def test_every_file_is_asked_for_at_the_pinned_commit_verified_and_written(tmp_path):
    root, base = installation(tmp_path)
    server = Server()
    seen = []
    summary = asset_fetch.fetch(root, opener=server, progress=lambda done, total: seen.append((done, total)))
    assert summary['complete'] and summary['written'] == 3 and summary['total'] == 3 and not summary['refused']
    assert (base / 'image/gifts/a.png').read_bytes() == FILES['img/gifts/a.png']
    assert not (base / 'image/map/node.png').exists()                   # an own-capture file is never fetched
    assert seen[-1] == (3, 3) and not list(base.rglob('*.part'))
    # The request names nothing of the installation or its user.
    assert {agent for _, agent in server.asked} == {asset_fetch.AGENT} and 'Maa' not in asset_fetch.AGENT
    # A second run asks for nothing.
    again = Server()
    summary = asset_fetch.fetch(root, opener=again)
    assert summary['already'] == 3 and summary['written'] == 0 and again.asked == [] and summary['complete']


def test_bytes_that_are_not_the_recorded_file_are_never_written(tmp_path):
    root, base = installation(tmp_path)
    wrong = dict(FILES, **{'img/gifts/a.png': png(17, 16, b'another revision'), 'img/gifts/b.png': b'<html>rate limited</html>'})
    summary = asset_fetch.fetch(root, opener=Server(wrong))
    assert not summary['complete'] and summary['written'] == 1
    assert [path for path, _ in summary['refused']] == ['image/gifts/a.png', 'image/gifts/b.png']
    assert not (base / 'image/gifts/a.png').exists() and not (base / 'image/gifts/b.png').exists()
    assert (base / 'image/battle/c.png').is_file()
    # A local file with the wrong content is replaced by the recorded one, not kept.
    (base / 'image/gifts').mkdir(parents=True, exist_ok=True)
    (base / 'image/gifts/a.png').write_bytes(b'edited')
    summary = asset_fetch.fetch(root, opener=Server())
    assert summary['complete'] and (base / 'image/gifts/a.png').read_bytes() == FILES['img/gifts/a.png']


def test_a_file_that_cannot_be_fetched_is_named_and_the_rest_goes_on(tmp_path):
    root, base = installation(tmp_path)
    summary = asset_fetch.fetch(root, opener=Server(broken=['img/gifts/b.png']))
    assert not summary['complete'] and summary['written'] == 2 and summary['failed'][0][0] == 'image/gifts/b.png'
    lines = asset_fetch.say(summary, local_assets.inventory(root))
    assert '没取到' in ' '.join(lines) and '再运行一次' in ' '.join(lines)
    # Stop is honoured between files, and a time bound ends the pass.
    stopped = asset_fetch.fetch(root, opener=Server(), stop=lambda: True)
    assert stopped['interrupted'] and not stopped['complete']
    clock = iter(range(0, 10000, 600))
    timed = asset_fetch.fetch(root, opener=Server(broken=['img/gifts/b.png']), seconds=500, clock=lambda: next(clock))
    assert timed['interrupted']


def test_the_summary_names_a_picture_that_nobody_will_supply(tmp_path):
    # The stand-in manifest's own-capture row is not one the program cuts by itself
    # (own_capture.AUTOMATIC) or works without, so it is still named as missing.
    root, _ = installation(tmp_path)
    summary = asset_fetch.fetch(root, opener=Server())
    text = ' '.join(asset_fetch.say(summary, local_assets.inventory(root)))
    assert '取到并校验通过 3 张' in text and '还缺：map（1 张）' in text and '镜牢不能运行' in text


def test_only_the_recorded_repository_commit_and_plain_paths_become_an_address():
    manifest = dict(lix=dict(repository='https://github.com/HSLix/LixAssistantLimbusCompany', commit=COMMIT))
    assert asset_fetch.address(manifest, dict(source='a/b.png')) == (
        'https://raw.githubusercontent.com/HSLix/LixAssistantLimbusCompany/%s/a/b.png' % COMMIT)
    for bad in ('../x.png', '/etc/x', 'a\\b.png', 'a.png?x=1', 'a.png#f'):
        with pytest.raises(ValueError):
            asset_fetch.address(manifest, dict(source=bad))
    with pytest.raises(ValueError):
        asset_fetch.address(dict(lix=dict(repository='https://example.org/x/y', commit=COMMIT)), dict(source='a.png'))
    with pytest.raises(ValueError):
        asset_fetch.address(dict(lix=dict(repository='https://github.com/HSLix/LixAssistantLimbusCompany', commit='main')),
                            dict(source='a.png'))


def test_tasks_that_match_no_bitmap_are_named_and_the_mirror_is_not_one_of_them():
    assert set(local_assets.BITMAP_FREE_TASKS) == {'stamina', 'claim', 'mail', 'stamina_watch', 'prepare_assets'}
    assert not {'mirror', 'experience', 'thread', 'rewards'} & set(local_assets.BITMAP_FREE_TASKS)


def test_a_file_name_with_spaces_is_encoded_in_the_address():
    # live 2026-12-03: the first real fetch stopped on "Fragment of Decay.png".
    manifest = dict(lix=dict(repository='https://github.com/HSLix/LixAssistantLimbusCompany', commit=COMMIT))
    assert asset_fetch.address(manifest, dict(source='img/Sinking/Fragment of Decay.png')).endswith(
        '/img/Sinking/Fragment%20of%20Decay.png')


def test_without_a_connection_the_pass_ends_after_a_few_tries(tmp_path, monkeypatch):
    root, _ = installation(tmp_path)
    monkeypatch.setattr(asset_fetch, 'GIVE_UP', 1)
    asked = []

    def nobody(request, timeout=None):
        asked.append(request)
        raise urllib.error.URLError('no connection')
    summary = asset_fetch.fetch(root, opener=nobody)
    assert len(asked) == 1 and summary['interrupted'] and not summary['complete']
