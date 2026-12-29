"""Assemble the local development app folder from pieces already verified once.

This is the local sibling of tools/build_windows_package.py: it never downloads,
never zips and never publishes. It reuses the MXU executable and the MaaFramework
runtime that a previous, hash-verified package build already extracted, takes the
current assets/ from this working tree, freezes the agent with PyInstaller and
writes the packaged interface.json next to the result.

The point is a folder the user can double-click: MaaLimbus.exe is MXU, the
ProjectInterface V2 GUI, and it must find maafw/ + interface.json + assets/ in its
own directory.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from maalimbus.release.update_install import plain_path,plain_tree,closed_app,self_test,private_hashes,PRIVATE,metadata
from maalimbus.common.controller_lease import ControllerLease
from maalimbus.release.mxu_distribution import validate_artifact
from maalimbus.device import input_helpers

# The MXU release this app is assembled from; a renamed copy must match. MXU
# v2.5.1 was pinned first, but it never raised its window on this machine (the
# process stayed alive with no top-level window and no WebView2 children, even
# with the upstream sample project and even outside the harness process tree);
# v2.7.1 loads MaaFramework v5.12.2, shows its window and writes its debug log.
MXU_SHA256 = '1B5487AA2442062A489E20134A82F946F76F57E733A8D8D284C3C76AAF8053E5'
PREPARED = ROOT/'build/windows-package-28e4293e95e847dcb6f335d2b824cc7a/MaaLimbus-win-x64'


def digest(path):
    with Path(path).open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def agent_binaries(explicit=None, *, prepared=PREPARED):
    """Locate the MaaAgentBinary tree the framework's ADB input units push to a device.

    Candidates, in order: an explicit path, the MaaFw wheel this interpreter imports
    (its `MaaAgentBinary` sits beside the `maa` package, whose `__file__` is None
    because it is a namespace package), and the MaaFramework release the prepared
    runtime came from. A directory without the maatouch helper is never accepted:
    `Maatouch` is the unit MuMu 12 needs, and without it MaaFramework falls back to
    `adb shell input tap`, which this game ignores.
    """
    candidates = []
    if explicit is not None:
        # An explicitly named directory is authoritative: silently substituting a
        # different one would hide a packaging mistake behind a working build.
        named = Path(explicit)
        return named if (named/'maatouch/universal/maatouch').is_file() else None
    spec = importlib.util.find_spec('maa')
    if spec is not None:
        for location in spec.submodule_search_locations or ():
            candidates.append(Path(location).parent/'MaaAgentBinary')
    candidates.append(Path(prepared).parent/'maa/share/MaaAgentBinary')
    for candidate in candidates:
        if (candidate/'maatouch/universal/maatouch').is_file():
            return candidate
    return None


def add_input_helpers(app, source):
    """Put the touch helpers beside the framework; refuse to go on without them.

    MaaFramework's ADB input units push a helper binary to the device, and the
    application points `agent_path` at `maafw/MaaAgentBinary`. Shipping the DLLs
    without that directory makes every unit except AdbShell fail to initialize, and
    MaaFramework then falls back to `adb shell input tap` silently: the controller
    reports the click as succeeded while the game ignores it, so the run stops on the
    first page that does not move. Live 2026-10-12: the packaged app's own maafw.log
    shows `AdbShellInput::click [x=125] [y=527]` + `Controller.Action.Succeeded` for a
    DUNGEON_TEAM slot that never changed, while a source run of the same plan used
    `MaatouchInput`.

    Both assemblers call this one. Until 2026-12-20 only the local one did, and the
    published v0.2.0 and v0.3.0 packages went out without the helpers (GitHub issue 1).
    """
    if source is None:
        raise ValueError(
            'Missing MaaAgentBinary (maatouch/minitouch): the packaged application would '
            'fall back to `adb shell input tap`, which the game ignores. Pass '
            '--agent-binaries or install the MaaFw wheel that ships them.')
    shutil.copytree(source, Path(app)/'maafw'/'MaaAgentBinary')
    state = input_helpers.report(app)
    if not (state['packaged'] and state['maatouch'] and state['minitouch']):
        raise ValueError('The package would not carry its touch helpers: '+input_helpers.line(state))


def packaged_pretasks(interface):
    """Point every pretask at the frozen Agent: the package has no Python and no agent/main.py."""
    for pretask in interface.get('pretask', []):
        if pretask.get('exec') != 'python' or pretask.get('args', [None])[0] != '../agent/main.py':
            raise ValueError('Unknown pretask program: only the Agent entry is packaged')
        pretask['exec'] = './agent/MaaLimbusAgent.exe'
        pretask['args'] = pretask['args'][1:]
    return interface


def packaged_interface(root=ROOT):
    """The repository interface.json, rewritten for the flat app layout."""
    interface = json.loads((root/'assets/interface.json').read_text(encoding='utf-8'))
    interface['agent'] = {'child_exec': './agent/MaaLimbusAgent.exe', 'child_args': []}
    packaged_pretasks(interface)
    interface['license'] = './LICENSE'
    interface['icon'] = 'assets/' + interface['icon'].replace('./', '')
    interface['welcome'] = './README.md'
    interface['languages'] = {k: 'assets/' + v.replace('./', '')
                              for k, v in interface['languages'].items()}
    for resource in interface['resource']:
        resource['path'] = [p.replace('./resource/', './assets/resource/') for p in resource['path']]
    return interface


PROGRAM_MANIFEST = ROOT/'tools/program-manifest.xml'


def require_utf8_program(executable):
    """Refuse a frozen program that would run in the code page of the PC it lands on.

    The build PC may itself run with UTF-8, as the one that built v0.3.0 did, so running the
    program here proves nothing about another PC. What counts is what Windows reads from the
    file: the two settings of tools/program-manifest.xml.
    """
    import xml.etree.ElementTree as ElementTree
    from PyInstaller.utils.win32.winmanifest import read_manifest_from_executable
    root = ElementTree.fromstring(read_manifest_from_executable(str(executable)))
    found = {element.tag.rsplit('}', 1)[-1]: (element.text or '').strip() for element in root.iter()}
    if found.get('activeCodePage') != 'UTF-8' or found.get('longPathAware') != 'true':
        raise ValueError('%s lacks the UTF-8 or long-path setting in its manifest' % Path(executable).name)


def freeze(entry, name, work):
    """Freeze one program. Both assemblers and the refreeze tool call this one."""
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir',
                    '--name', name, '--manifest', str(PROGRAM_MANIFEST),
                    '--paths', str(ROOT/'src'), '--paths', str(ROOT/'agent'),
                    '--distpath', str(work/'dist'), '--workpath', str(work/'work'),
                    '--specpath', str(work/'spec'), str(entry)], check=True, timeout=900)
    from frozen_image_bundle import trim_image_bundle
    bundle=work/'dist'/name
    require_utf8_program(bundle/(name+'.exe'))
    trim_image_bundle(bundle,name,ROOT)
    return bundle


def link_or_copy(source,destination):
    """A hard link to the same bytes, or a real copy where the volume cannot link."""
    try:
        os.link(source,destination)
    except OSError:
        shutil.copy2(source,destination)
    return destination


def replace_local_app(staged,out,*,process_check=closed_app,validator=self_test,
                      lease_factory=ControllerLease):
    staged,out=plain_path(staged),plain_path(out)
    if (out==Path(out.anchor) or out==Path.home() or (out/'.git').exists() or
            out==staged or out in staged.parents or staged in out.parents):
        raise ValueError('Unsafe local app destination')
    plain_tree(staged)
    if out.exists():plain_tree(out)
    lease=lease_factory(ROOT/'build/controller.lock')
    backup=out.parent/(out.name+'.backup-'+uuid.uuid4().hex)
    before={};moved=False
    try:
        process_check(out)
        if out.exists():
            if not (out/'MaaLimbus.exe').is_file():raise ValueError('Not a local MaaLimbus app')
            metadata(out)
            before=private_hashes(out)
            for name in PRIVATE:
                if (out/name).exists():
                    # Evidence is write-once and large: ten rebuilds on 2026-11-21..23 left
                    # eleven rollback copies holding 14.8 GB, almost all of it the same
                    # frames again. Link them where the volume allows; config, logs and
                    # build are small and may be edited in place, so they stay real copies.
                    shutil.copytree(out/name,staged/name,dirs_exist_ok=True,
                                    copy_function=link_or_copy if name=='evidence' else shutil.copy2)
            copied=private_hashes(staged)
            if any(copied.get(name)!=sha for name,sha in before.items()):
                raise ValueError('Local app private copy differs')
            process_check(out)
            out.rename(backup);moved=True
        staged.rename(out)
        proof=validator(out)
        copied=private_hashes(out)
        if not proof.get('agent_self_test') or any(copied.get(name)!=sha for name,sha in before.items()):
            raise ValueError('Installed local app validation failed')
        return dict(backup=str(backup) if moved else None,private_files=len(before),verification=proof)
    except Exception:
        if moved:
            if out.exists():out.rename(out.parent/(out.name+'.failed-'+uuid.uuid4().hex))
            backup.rename(out)
        raise
    finally:
        lease.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mxu-exe', type=Path, default=ROOT/'build/mxu-2.7.1/mxu.exe',
                        help='the MXU executable to rename into MaaLimbus.exe')
    parser.add_argument('--maafw', type=Path, default=PREPARED/'maafw',
                        help='the already-verified MaaFramework runtime directory')
    parser.add_argument('--agent-binaries', type=Path, default=None,
                        help='MaaAgentBinary (maatouch/minitouch) to ship as '
                             'maafw/MaaAgentBinary; default: the MaaFw wheel')
    parser.add_argument('--out', type=Path, default=ROOT/'dist/MaaLimbus')
    parser.add_argument('--skip-agent', action='store_true',
                        help='reuse the frozen agent already in --out instead of freezing again')
    parser.add_argument('--skip-self-test', action='store_true')
    parser.add_argument('--mxu-proof',type=Path,help='verified modified MXU build proof with corresponding source')
    args = parser.parse_args()

    mxu_source,mxu_proof=(validate_artifact(args.mxu_exe,args.mxu_proof,ROOT) if args.mxu_proof else (None,None))
    if mxu_proof is None and digest(args.mxu_exe).upper() != MXU_SHA256:
        raise ValueError(f'Unreviewed MXU executable: {args.mxu_exe}')
    if not (args.maafw/'MaaFramework.dll').is_file():
        raise ValueError(f'Missing MaaFramework runtime: {args.maafw}')

    out = plain_path(args.out)
    keep_agent = out/'agent' if args.skip_agent and (out/'agent').is_dir() else None
    # Assemble beside the target and swap at the end: the previous app folder stays
    # usable if the freeze or the self-test fails, and reusing its frozen agent
    # cannot read a directory that was just deleted.
    staged = out.parent/(out.name + '.staging-'+uuid.uuid4().hex)
    staged.mkdir(parents=True)

    shutil.copyfile(args.mxu_exe, staged/'MaaLimbus.exe')
    if mxu_source:
        (staged/'sources').mkdir()
        shutil.copyfile(mxu_source,staged/'sources/MXU-MaaLimbus-source.zip')
        shutil.copyfile(args.mxu_proof,staged/'sources/MXU-build-proof.json')
    shutil.copytree(args.maafw, staged/'maafw')
    add_input_helpers(staged, agent_binaries(args.agent_binaries))
    for name in ('assets', 'docs', 'THIRD_PARTY_NOTICES'):
        shutil.copytree(ROOT/name, staged/name, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for name in ('README.md', 'README_en.md', 'CONTRIBUTING.md', 'LICENSE'):
        shutil.copyfile(ROOT/name, staged/name)
    (staged/'interface.json').write_text(
        json.dumps(packaged_interface(), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    if keep_agent is not None:
        shutil.copytree(keep_agent, staged/'agent')
    else:
        work = ROOT/'build'/('local-app-'+datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S'))
        shutil.copytree(freeze(ROOT/'agent/main.py', 'MaaLimbusAgent', work), staged/'agent')
    launcher_work = ROOT/'build'/('launcher-'+uuid.uuid4().hex)
    shutil.copytree(freeze(ROOT/'tools/launch_app.py', 'MaaLimbusLauncher', launcher_work), staged/'launcher')

    info = {'project': 'MaaLimbus', 'development_only': True, 'packaged_app': False,
            'source_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
            'source_dirty': bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT, text=True)),
            'built_at': datetime.now(timezone.utc).isoformat(),
            'mxu_sha256': digest(staged/'MaaLimbus.exe'),
            'mxu_modified':mxu_proof is not None,
            'mxu_source_sha256':mxu_proof['source_sha256'] if mxu_proof else None,
            'pending': ['MXU UI validation', 'live input postcondition', 'full five-floor loop']}
    if not args.skip_self_test:
        result = subprocess.run([str(staged/'agent/MaaLimbusAgent.exe'), '--self-test'],
                                cwd=staged, capture_output=True, text=True, encoding='utf-8',
                                errors='replace', timeout=60)
        if result.returncode:
            raise RuntimeError('Packaged Agent self-test failed: ' + result.stderr)
        info['self_test'] = json.loads(result.stdout.strip())
        if Path(info['self_test']['application_root']).resolve() != staged or not info['self_test']['passed']:
            raise RuntimeError('Packaged Agent resolved the wrong resource directory')
    (staged/'build-info.json').write_text(json.dumps(info, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    installed=replace_local_app(staged,out)
    work_dirs=[launcher_work]+([work] if keep_agent is None else [])
    tidied=tidy_after_build(out,work_dirs)
    print(json.dumps({'app': str(out), 'exe': str(out/'MaaLimbus.exe'),
                      'self_test': info.get('self_test', {}).get('passed'),
                      'installation':installed,'tidied':tidied}, indent=2))


#: Rollback copies kept beside the app after a successful rebuild (the user's rule,
#: 2026-11-28: keep the two newest, delete the rest without asking). Until 2026-11-29 this
#: and the work folders below were cleaned by hand after every rebuild.
KEEP_BACKUPS=2


def tidy_after_build(out,work_dirs):
    """Delete this build's own work folders, failed swaps and all but the newest backups.

    Only names this tool creates are touched: `<app>.backup-<hex>` beside the app (the
    newest `KEEP_BACKUPS` stay), `<app>.staging-<hex>` and `<app>.failed-<hex>` left by
    an interrupted build, and the freeze work folders of this run.
    """
    import os,re,stat
    def writable(function,path,_error):
        os.chmod(path,stat.S_IWRITE);function(path)
    removed=dict(backups=[],leftovers=[],work=[],moved=[])
    pattern=re.compile(r'^'+re.escape(out.name)+r'\.(backup|staging|failed)-[0-9a-f]{32}$')
    siblings=[p for p in out.parent.iterdir() if p.is_dir() and pattern.match(p.name)]
    # Backups of the project's own app live beside the project, so they do not count
    # against its folder: <project>-rollback, as they were kept by hand before.
    rollback=ROOT.parent/(ROOT.name+'-rollback') if out.parent==ROOT/'dist' else out.parent
    rollback.mkdir(exist_ok=True)
    for path in siblings:
        if '.backup-' in path.name and rollback!=out.parent:
            path.rename(rollback/path.name);removed['moved'].append(path.name)
    siblings=[p for p in siblings if p.exists()]
    backups=sorted((p for p in rollback.iterdir() if p.is_dir() and pattern.match(p.name) and '.backup-' in p.name),
                   key=lambda p:p.stat().st_mtime)
    for path in backups[:-KEEP_BACKUPS] if KEEP_BACKUPS else backups:
        _remove_tree(path);removed['backups'].append(path.name)
    for path in siblings:
        if '.backup-' not in path.name and path.exists():
            _remove_tree(path);removed['leftovers'].append(path.name)
    # This build's freeze folders, and those an earlier build left when it stopped.
    left_behind=[p for p in (ROOT/'build').glob('*') if p.is_dir()
                 and re.fullmatch(r'(local-app-\d{14}|launcher-[0-9a-f]{32})',p.name)]
    for path in dict.fromkeys(list(work_dirs)+left_behind):
        if path.exists() and path.parent==ROOT/'build':
            _remove_tree(path);removed['work'].append(path.name)
    return removed



def _remove_tree(path):
    """shutil.rmtree that clears read-only files, on Python 3.11 (onerror) and 3.12+ (onexc)."""
    import os,shutil,stat,sys
    def writable(function,target,_error):
        os.chmod(target,stat.S_IWRITE);function(target)
    if sys.version_info>=(3,12):
        shutil.rmtree(path,onexc=writable)
    else:
        shutil.rmtree(path,onerror=writable)


if __name__ == '__main__':
    main()

