"""Software startup update check; no game controller or game input."""
import json
import re
from datetime import datetime
from pathlib import Path

from ..common import versions
from .releases import ReleaseClient
from ..common.storage import write_json
from .update_install import metadata
from .update_stage import stage_release, StageError


def cache_path(app, channel):
    """One cache per channel, so switching channels never reuses the other's answer."""
    return app/('config/user-update-state.json' if channel == 'stable'
                else 'config/user-update-state-%s.json' % channel)


def _client(client_factory, app, channel):
    if channel == 'stable':
        return client_factory(cache_path(app, channel))
    return client_factory(cache_path(app, channel), channel=channel)


def check_project_update(app, *, client_factory=ReleaseClient, channel=None):
    """Explicit software-settings check: cache/limits, never stage or install."""
    current=metadata(app)['version']
    channel=update_channel(app) if channel is None else channel
    check=_client(client_factory,app,channel).check()
    release=check.get('release') or {};tag=release.get('tag_name','')
    valid=versions.valid(tag)
    newer=versions.newer(tag,current)
    status=check['status']
    if status in ('available','cached'):
        status='update_available' if newer else 'current' if valid else 'unsupported_release_tag'
    retry_at=check.get('retry_at')
    if isinstance(retry_at,str):retry_at=datetime.fromisoformat(retry_at).timestamp()
    result=dict(current_version=current,available_version=tag or None,status=status,channel=channel,
        retry_at=retry_at,requested=check['requested'],newer_available=newer,
        installed=False,downloaded=False,game_input_sent=False)
    write_json(app/'config/user-update-check-result.json',result)
    return result


def _gui_choice(app, key):
    path = app/'config/mxu-MaaLimbus.json'
    if not path.exists():
        return None
    if path.stat().st_size > 2*1024*1024:
        raise StageError('Invalid GUI settings')
    data = json.loads(path.read_text(encoding='utf-8'))
    choice = data.get('globalOptionValues', {}).get(key)
    if choice is None:
        return None
    if not isinstance(choice, dict) or choice.get('type') != 'select':
        raise StageError('Invalid software update preference')
    return choice.get('caseName')


def update_channel(app):
    """`stable` (default) or `beta`, as chosen under Settings -> Software update."""
    choice = _gui_choice(app, 'software_update_channel')
    if choice is None:
        return 'stable'
    if choice not in versions.CHANNELS:
        raise StageError('Invalid software update channel')
    return choice


def update_enabled(app):
    path = app/'config/mxu-MaaLimbus.json'
    if not path.exists():
        return True
    if path.stat().st_size > 2*1024*1024:
        raise StageError('Invalid GUI settings')
    data = json.loads(path.read_text(encoding='utf-8'))
    choice = data.get('globalOptionValues', {}).get('software_auto_update')
    if choice is None:
        return True
    if not isinstance(choice, dict) or choice.get('type') != 'select' or choice.get('caseName') not in ('enabled', 'disabled'):
        raise StageError('Invalid software update preference')
    return choice['caseName'] == 'enabled'


def startup_update(app, work, *, client_factory=ReleaseClient, stage=stage_release, install,
                   channel=None):
    """Network failure leaves the verified local app usable; ambiguous install does not."""
    app, work = Path(app), Path(work)
    original_metadata=metadata(app)
    current = original_metadata['version']
    result = dict(status='disabled', installed=False, game_input_sent=False,
                  version_before=current, version_after=current)
    if update_enabled(app):
        channel = update_channel(app) if channel is None else channel
        result['channel'] = channel
        check = _client(client_factory, app, channel).check()
        result.update(status=check['status'], requested=check['requested'], retry_at=check['retry_at'])
        release = check.get('release')
        tag = release.get('tag_name', '') if isinstance(release, dict) else ''
        if check['status'] in ('available', 'cached') and versions.newer(tag, current):
            try:
                extra = {} if channel == 'stable' else dict(channel=channel)
                staged = stage(release, work/'stages', timeout=60,
                               cache=cache_path(app, channel), **extra)
                if not isinstance(staged,dict):raise StageError('Invalid update stage result')
                if staged.get('status')=='staged' and not isinstance(staged.get('stage'),str):
                    raise StageError('Validated update stage path missing')
            except Exception:
                # Staging owns a new directory and has not called the installer.
                # A bad/missing download must not prevent the untouched local app
                # from opening. Preserve ambiguity once installation is attempted.
                if metadata(app)!=original_metadata:
                    raise StageError('Local application identity changed before installation')
                staged=None
                result.update(status='update_unavailable',reason='download_or_package_validation_failed',
                              local_app_preserved=True,install_attempted=False)
            if staged is not None:
                if staged.get('status') != 'staged':
                    result.update(status='download_deferred')
                else:
                    try:
                        proof = install(Path(staged['stage']), app)
                        result.update(status=proof['status'], installed=proof['installed'],
                                      install_proof=proof)
                        if (proof['status']=='aborted_before_replace' and
                                proof.get('local_app_preserved') is True and
                                proof.get('replacement_started') is False and
                                metadata(app)==original_metadata):
                            result.update(status='update_unavailable',local_app_preserved=True,
                                          reason='update_capacity_or_preparation_failed')
                        elif proof['status'] not in ('installed', 'rolled_back'):
                            raise StageError('Update requires inspection before launch')
                        result['version_after'] = metadata(app)['version']
                    except Exception:
                        result.update(status='blocked', reason='update_validation_or_install_failed')
                        write_json(app/'build/startup-update-result.json', result)
                        raise
        elif check['status'] in ('available', 'cached'):
            result['status'] = 'current' if versions.valid(tag) else 'unsupported_release_tag'
    write_json(app/'build/startup-update-result.json', result)
    return result
