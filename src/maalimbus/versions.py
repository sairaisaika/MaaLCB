"""Release versions and update channels.

Tags follow MaaEnd's convention (asked for on 2026-11-29): ``vX.Y.Z`` is a stable release,
``vX.Y.Z-beta.N`` and ``vX.Y.Z-rc.N`` are beta releases (GitHub pre-releases). The order is
semantic-version order: ``v0.2.0-beta.1 < v0.2.0-beta.2 < v0.2.0-rc.1 < v0.2.0``, so a user
on the beta channel moves on to the stable release when it ships. Anything else (``alpha``,
``ci`` builds, bare ``v0.1``) is not a release this updater installs.
"""
import re

TAG = re.compile(r'v?(\d+)\.(\d+)\.(\d+)(?:-(beta|rc)\.(\d+))?')
CHANNELS = ('stable', 'beta')
_RANK = {'beta': 0, 'rc': 1}


def key(tag):
    """A sortable key for a release tag, or None when the tag is not one this updater knows."""
    match = TAG.fullmatch(str(tag or ''))
    if not match:
        return None
    major, minor, patch, kind, number = match.groups()
    base = (int(major), int(minor), int(patch))
    return base + ((1, 0, 0) if kind is None else (0, _RANK[kind], int(number)))


def valid(tag):
    return key(tag) is not None


def is_prerelease(tag):
    match = TAG.fullmatch(str(tag or ''))
    return bool(match and match.group(4))


def newer(tag, current):
    """Whether `tag` is a later release than `current`; False when either is unknown."""
    a, b = key(tag), key(current)
    return a is not None and b is not None and a > b


def eligible(release, channel):
    """Whether a GitHub release object may be offered on `channel`."""
    if channel not in CHANNELS:
        raise ValueError('Unknown update channel')
    if not isinstance(release, dict) or release.get('draft'):
        return False
    tag = release.get('tag_name')
    if not valid(tag):
        return False
    pre = bool(release.get('prerelease')) or is_prerelease(tag)
    if pre and channel != 'beta':
        return False
    # A pre-release tag published as a full release, or the reverse, is a mistake in the
    # publication; neither channel takes it.
    return bool(release.get('prerelease')) == is_prerelease(tag)


def best(releases, channel):
    """The newest release `channel` may install from a GitHub release list, or None."""
    offered = [r for r in releases or () if eligible(r, channel)]
    return max(offered, key=lambda r: key(r['tag_name'])) if offered else None
