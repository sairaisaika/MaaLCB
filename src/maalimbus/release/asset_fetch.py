"""Fetch the Lix-origin recognition bitmaps onto the player's own machine, one by one, verified.

The repository and the release package carry no game picture. 341 of the 360 bitmaps
the Mirror Dungeon needs (gift icons, theme-pack icons, battle icons) are unmodified
files of another open-source project, LixAssistantLimbusCompany, at one pinned commit;
the manifest (`local-assets.json`) records each file's path there, its SHA-256 and its
pixel size. Until 2026-12-03 a player had to clone that project and run a Python tool
from a source checkout, which the release package does not even contain: someone who
only downloaded the package had no way to get the Mirror Dungeon running.

This does that step inside the program, on the player's word (a task they tick, or a
command-line switch): each file is requested from that project's repository at the
pinned commit, on the player's machine, and is written only when its bytes hash to the
recorded value and its size is the recorded size. A file already in place and correct
is not requested again. Nothing is uploaded and nothing but those files is requested.
This project still distributes none of them; whether they may be used and kept is for
the player to judge by that project's licence and the game's terms (docs/setup/local-assets.md).

The other 19 bitmaps are cut from the player's own screenshots and are not fetched here.
"""
import hashlib
import http.client
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import local_assets

RAW_HOST = 'https://raw.githubusercontent.com'
#: A plain client name: the request says nothing about the installation or its user.
AGENT = 'local-asset-import/1.0'
#: No bitmap in the manifest is anywhere near this size.
MAX_BYTES = 2 * 1024 * 1024
TIMEOUT = 20
#: The whole fetch ends after this long; what is missing then is fetched by the next run.
SECONDS = 900.0


#: This many files in a row without any answer end the pass.
GIVE_UP = 5


def lix_rows(manifest):
    return [row for row in manifest['files'] if row.get('origin') == 'lix']


def address(manifest, row):
    """Where one Lix-origin file lives at the pinned commit: ``raw.githubusercontent.com/<owner>/<repo>/<commit>/<path>``."""
    repository = str(manifest['lix']['repository']).rstrip('/')
    prefix = 'https://github.com/'
    if not repository.startswith(prefix) or repository.count('/') != 4:
        raise ValueError('The manifest names a repository this cannot fetch from')
    commit = str(manifest['lix']['commit'])
    if len(commit) != 40 or any(c not in '0123456789abcdef' for c in commit):
        raise ValueError('The manifest does not pin a full commit')
    source = str(row['source'])
    if source.startswith('/') or '..' in source.split('/') or '\\' in source or '?' in source or '#' in source:
        raise ValueError('Unexpected path in the manifest: %s' % source)
    # File names there hold spaces ("Fragment of Decay.png"): the path is percent-encoded.
    return '%s/%s/%s/%s' % (RAW_HOST, repository[len(prefix):], commit, urllib.parse.quote(source, safe='/'))


def _correct(data, row):
    return hashlib.sha256(data).hexdigest() == row['sha256'] and local_assets.png_size(data) == row['size']


def fetch(root, *, opener=urllib.request.urlopen, stop=None, progress=None, seconds=SECONDS, clock=time.monotonic):
    """Put every Lix-origin bitmap in place; returns a summary.

    ``summary['written']`` files were fetched and verified, ``already`` were in place,
    ``refused`` (path, reason) were fetched but are not the recorded file and were not
    written, ``failed`` (path, reason) could not be fetched. `stop` answers true once the
    user pressed Stop; `progress(done, total)` is called after every file.
    """
    root = Path(root)
    manifest = local_assets.load(root)
    base = root / manifest['root']
    rows = lix_rows(manifest)
    summary = dict(total=len(rows), written=0, already=0, refused=[], failed=[], interrupted=False,
                   repository=manifest['lix']['repository'], commit=manifest['lix']['commit'])
    started, unanswered = clock(), 0
    for index, row in enumerate(rows):
        # Without a connection every file would wait for its own time limit, 15 minutes in all.
        if (stop is not None and stop()) or clock() - started > seconds or unanswered >= GIVE_UP:
            summary['interrupted'] = True
            break
        target = base / row['path']
        try:
            if target.is_file() and _correct(target.read_bytes(), row):
                summary['already'] += 1
                continue
            request = urllib.request.Request(address(manifest, row), headers={'User-Agent': AGENT})
            with opener(request, timeout=TIMEOUT) as response:
                data = response.read(MAX_BYTES + 1)
            unanswered = 0
        except (OSError, ValueError, urllib.error.URLError, http.client.HTTPException) as error:
            summary['failed'].append((row['path'], str(error)[:120]))
            unanswered = 0 if isinstance(error, urllib.error.HTTPError) else unanswered + 1
            continue
        finally:
            if progress is not None:
                progress(index + 1, len(rows))
        if len(data) > MAX_BYTES or not _correct(data, row):
            # Not the file the manifest records: another revision, an error page, a
            # truncated answer. It is not written, whatever it is.
            summary['refused'].append((row['path'], 'the bytes received are not the recorded file'))
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + '.part')
        temporary.write_bytes(data)
        os.replace(temporary, target)
        summary['written'] += 1
    summary['complete'] = (not summary['interrupted'] and not summary['refused'] and not summary['failed']
                           and summary['written'] + summary['already'] == summary['total'])
    return summary


def _say_english(summary, left, later):
    lines = ['Recognition pictures: %d fetched and checked from %s (commit %s), %d already here, %d in all.' % (
        summary['written'], summary['repository'].rsplit('/', 1)[-1], summary['commit'][:8], summary['already'],
        summary['total'])]
    if summary['refused']:
        lines.append('%d arrived with other content than registered and were not written (for example %s).' % (
            len(summary['refused']), summary['refused'][0][0]))
    if summary['failed']:
        lines.append('%d could not be fetched (for example %s: %s). Check the network and run this again; '
                     'what is here is not fetched twice.' % (
                         len(summary['failed']), summary['failed'][0][0], summary['failed'][0][1]))
    if summary['interrupted']:
        lines.append('It stopped before the end; run it again and it goes on from here.')
    if left:
        lines.append('Still missing: %s. Until then the Mirror cannot run; the tasks for stamina, rewards, mail '
                     'and the stamina watch need no pictures.' % ', '.join(
                         '%s (%d)' % (name, len(group['missing']) + len(group['invalid']))
                         for name, group in sorted(left.items())))
    elif later:
        lines.append('The Mirror can run now. %d small pictures (back arrow, tick box, cost icons) need nothing '
                     'from you: the program cuts them out of your own game the first time it meets the page.' % later)
    else:
        lines.append('All recognition pictures are here; the Mirror can run.')
    return lines


def say(summary, groups, language='zh'):
    """Lines for the task log: what was fetched and what is still missing, group by group."""
    from . import own_capture
    left = local_assets.incomplete(own_capture.blocking(groups))
    later = own_capture.to_cut(groups)
    if language != 'zh':
        return _say_english(summary, left, later)
    lines = ['识别图：从 %s（提交 %s）取到并校验通过 %d 张，原本就在 %d 张，共 %d 张。' % (
        summary['repository'].rsplit('/', 1)[-1], summary['commit'][:8], summary['written'], summary['already'],
        summary['total'])]
    if summary['refused']:
        lines.append('有 %d 张收到的内容和登记的不一样，没有写入（例如 %s）。' % (
            len(summary['refused']), summary['refused'][0][0]))
    if summary['failed']:
        lines.append('有 %d 张没取到（例如 %s：%s）。检查网络后再运行一次，已经取到的不会重取。' % (
            len(summary['failed']), summary['failed'][0][0], summary['failed'][0][1]))
    if summary['interrupted']:
        lines.append('这次没有取完就停了；再运行一次会接着取。')
    if left:
        lines.append('还缺：%s。在那之前镜牢不能运行；体力兑换、领取奖励、领取邮件、体力看守不需要识别图，可以直接用。' % '、'.join(
            '%s（%d 张）' % (name, len(group['missing']) + len(group['invalid'])) for name, group in sorted(left.items())))
    elif later:
        lines.append('镜牢可以运行了。还有 %d 张小图（返回箭头、勾选框、费用图标这类）不用你准备：'
                     '程序第一次遇到对应页面时会从你自己的游戏画面里裁好存下。' % later)
    else:
        lines.append('识别图都齐了，镜牢可以运行。')
    return lines
