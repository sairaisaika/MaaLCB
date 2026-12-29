"""Build a new, local Windows development package; never install or publish it."""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import sys
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
sys.path.insert(0, str(ROOT/'tools'))
from frozen_notices import collect as collect_frozen_notices
from native_dependency_notices import collect as collect_native_notices
from make_local_app import add_input_helpers, agent_binaries, packaged_pretasks
from maalimbus.release.archives import extract_checked
from maalimbus.release.release_package import export_assets
from maalimbus.release.mxu_distribution import validate_artifact
from maalimbus.release.public_privacy import TEXT,public_file,public_member,reject_findings,require_public,text_findings
ARCHIVES = {
    'mxu': ('825A62AF7A344A7A47ADCA09D1414128E6F53A222A11CDF456F08D2E83D31724',
            'https://github.com/MistEO/MXU/releases/download/v2.7.1/MXU-win-x86_64-v2.7.1.zip'),
    'maa': ('55DCEE2306F95656949165237E781322F6858A1675A3B271BC045A50F43C41B7',
            'https://github.com/MaaXYZ/MaaFramework/releases/download/v5.12.2/MAA-win-x86_64-v5.12.2.zip'),
    'mxu_source': ('B350877C03598922B14D1804923E331361ACF64534494945274B80B5D28CEC35',
                   'https://github.com/MistEO/MXU/tree/9fa8cc51e8ff8cd89d99f3ea55fe3a7a82e6ede3'),
    'maa_source': ('0013BAAA2F30B14EA6B102A5F1A1438D7CC97A60AAAA5040F755DA711B0A4ACF',
                   'https://github.com/MaaXYZ/MaaFramework/tree/f625a60edeccd4549f9a71c0f74628d827ade8fb'),
}

SOURCE_LICENSES = {
    'mxu': ('LICENSE','MXU-2.7.1/LICENSE','MXU-AGPL-3.0.txt'),
    'maa': ('LICENSE.md','MaaFramework-f625a60edeccd4549f9a71c0f74628d827ade8fb/LICENSE.md',
            'MaaFramework-LGPL-3.0.md'),
}


def verify_corresponding_licenses(inputs):
    """Bind pinned runtime and source notice bytes before extraction/freezing."""
    results={}
    for key,(runtime_member,source_member,notice) in SOURCE_LICENSES.items():
        members=[]
        for path,member in [(inputs[key],runtime_member),(inputs[key+'_source'],source_member)]:
            with zipfile.ZipFile(path) as archive:
                if archive.namelist().count(member)!=1:
                    raise ValueError('Missing or duplicate corresponding license: '+member)
                members.append(archive.read(member))
        retained=(ROOT/'THIRD_PARTY_NOTICES'/notice).read_bytes()
        if not members[0] or members[0]!=members[1] or members[0]!=retained:
            raise ValueError('Runtime/source/notice bytes differ: '+key)
        results[key]=dict(runtime_member=runtime_member,source_member=source_member,
            notice=notice,sha256=hashlib.sha256(retained).hexdigest(),exact_bytes_match=True)
    return results


def digest(path):
    with Path(path).open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def verify(path, expected):
    if digest(path).upper() != expected:
        raise ValueError(f'Unreviewed archive: {path}')


def copy_public_sources(output):
    """Scan and export the same Git object bytes, including with an ignored local tree."""
    roots = ('src','agent','tools','tests','docs','assets','desktop','THIRD_PARTY_NOTICES',
             'README.md','README_en.md','LICENSE','pyproject.toml','.gitignore')
    revision = subprocess.check_output(['git','rev-parse','HEAD'], cwd=ROOT, text=True).strip()
    tree = subprocess.check_output(['git','ls-tree','--name-only','-z',revision],cwd=ROOT)
    selected = [root for root in roots if root.encode() in tree.split(b'\0')]
    if not selected:
        raise ValueError('Committed public source roots are missing')
    payload = subprocess.check_output(['git','-c','core.autocrlf=false','-c','core.eol=lf',
        'archive','--format=zip',revision,'--',*selected], cwd=ROOT)
    with zipfile.ZipFile(io.BytesIO(payload)) as committed:
        members, issues = [], []
        for entry in committed.infolist():
            path = PurePosixPath(entry.filename)
            if (entry.is_dir() or not public_member(path)
                    or path.parts[:2] in (('tools','local'),('tests','local'))):
                continue
            if stat.S_ISLNK(entry.external_attr >> 16):
                raise ValueError('Public source archive contains a linked file: '+path.name)
            if path.suffix.lower() in TEXT:
                issues.extend(text_findings(entry.filename,committed.read(entry)))
            members.append(entry)
        reject_findings(issues)
        with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as archive:
            for entry in members:
                with committed.open(entry) as source, archive.open(entry,'w') as destination:
                    shutil.copyfileobj(source,destination)


def copy_committed(names, destination, *, root=None):
    """Write the committed bytes of ``names`` under ``destination``; ignore the working tree.

    Members the public rules exclude (logs, local JSON, keys, JSONL) are skipped the way
    the source archive skips them. Returns the number of files written.
    """
    root = ROOT if root is None else Path(root)
    payload = subprocess.check_output(['git','-c','core.autocrlf=false','-c','core.eol=lf',
        'archive','--format=zip','HEAD','--',*names], cwd=root)
    written = 0
    with zipfile.ZipFile(io.BytesIO(payload)) as committed:
        for entry in committed.infolist():
            path = PurePosixPath(entry.filename)
            if entry.is_dir() or not public_member(path):
                continue
            if stat.S_ISLNK(entry.external_attr >> 16):
                raise ValueError('Committed resource is a linked file: '+path.name)
            target = Path(destination)/Path(*path.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with committed.open(entry) as source, target.open('wb') as output:
                shutil.copyfileobj(source, output)
            written += 1
    return written


PACKAGE_PATHS = ('application_root', 'runner_root', 'private_state_directory')


def portable_self_test(self_test, app):
    """The Agent's self-test as it is published: paths relative to the package, never absolute.

    The frozen Agent reports where it found itself on the build machine. build-info.json
    travels with the package, so a build folder under a user profile would publish that
    user's name; the privacy gate refused exactly that on the first full build from a clone.
    A path outside the package is a defect and stops the build.
    """
    base = Path(app).resolve()
    record = dict(self_test)
    for key in PACKAGE_PATHS:
        if key in record:
            relative = Path(record[key]).resolve().relative_to(base).as_posix()
            record[key] = relative if relative != '.' else '.'
    return record


def freeze(entry, name, work):
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir',
                    '--name', name, '--paths', str(ROOT/'src'), '--paths', str(ROOT/'agent'),
                    '--distpath', str(work/'dist'), '--workpath', str(work/'work'),
                    '--specpath', str(work/'spec'), str(entry)], check=True, timeout=600)
    from frozen_image_bundle import trim_image_bundle
    bundle=work/'dist'/name
    trim_image_bundle(bundle,name,ROOT)
    return bundle


def pending_items(*, verified_dungeon_clear):
    """What the package still does not claim, in one place.

    The five-floor loop only leaves the list when the caller passes
    --verified-dungeon-clear, which also hashes the acceptance record into
    build-info.json: an unproven claim about the live game is worse than a listed
    gap.
    """
    pending = ['MXU UI validation', 'live input postcondition',
               'game assets are not included: each user supplies them locally (docs/local-assets.md)',
               'complete native dependency source/notices release audit']
    if not verified_dungeon_clear:
        pending.insert(0, 'full five-floor loop')
    return pending


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ARCHIVES:
        parser.add_argument('--'+key.replace('_', '-'), type=Path, required=True)
    parser.add_argument('--mxu-client',type=Path,help='project-owned MXU artifact directory')
    parser.add_argument('--maadeps-runtime',type=Path,
                        default=ROOT/'build/MaaDeps-v2.12.2-x64-windows-runtime.tar.xz')
    parser.add_argument('--maadeps-devel',type=Path,
                        default=ROOT/'build/MaaDeps-v2.12.2-x64-windows-devel.tar.xz')
    parser.add_argument('--verified-dungeon-clear', action='store_true',
                        help='the live acceptance run cleared five floors, claimed the '
                             'rewards and re-entered; only pass it with that evidence')
    parser.add_argument('--clear-evidence', type=Path, default=ROOT/'docs/acceptance.md',
                        help='the acceptance record hashed into build-info when the clear '
                             'is claimed')
    args = parser.parse_args()
    if subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT, text=True).strip():
        raise ValueError('Commit the source before building a release candidate')
    if args.clear_evidence is not None and not args.clear_evidence.is_file():
        raise ValueError(f'Missing acceptance record: {args.clear_evidence}')
    inputs = {key: getattr(args, key).resolve() for key in ARCHIVES}
    for key, path in inputs.items():
        verify(path, ARCHIVES[key][0])
    source_licenses=verify_corresponding_licenses(inputs)
    custom_source,custom_proof=(validate_artifact(args.mxu_client/'mxu.exe',args.mxu_client/'build-proof.json',ROOT)
                                if args.mxu_client else (None,None))
    stage = ROOT/'build'/('windows-package-'+uuid.uuid4().hex)
    stage.mkdir(parents=True)
    for key in ('mxu', 'maa'):
        extract_checked(inputs[key], stage/key)
    for original, notice in [('maa/LICENSE.md', 'MaaFramework-LGPL-3.0.md'),
                              ('mxu/LICENSE', 'MXU-AGPL-3.0.txt')]:
        if (stage/original).read_text(encoding='utf-8') != (ROOT/'THIRD_PARTY_NOTICES'/notice).read_text(encoding='utf-8'):
            raise ValueError(f'Runtime license differs from retained notice: {notice}')
    app = stage/'MaaLimbus-win-x64'
    app.mkdir()
    shutil.copyfile(args.mxu_client/'mxu.exe' if custom_proof else stage/'mxu/mxu.exe', app/'MaaLimbus.exe')
    shutil.copytree(stage/'maa/bin', app/'maafw')
    # The framework's own archive carries the helpers beside `bin`, under the same pinned hash.
    add_input_helpers(app, agent_binaries(stage/'maa/share/MaaAgentBinary'))
    # A release is built from committed, reviewed files only. The working tree may hold
    # game bitmaps a user imported locally, untracked notes or local state; none of that
    # is a release input, so resources are read from the commit, not from the folder.
    copy_committed(('assets', 'docs', 'THIRD_PARTY_NOTICES', 'README.md', 'README_en.md', 'LICENSE'), app)
    frozen_notices = collect_frozen_notices(app/'THIRD_PARTY_NOTICES/Python-runtime')
    native_notices = collect_native_notices(args.maadeps_runtime,args.maadeps_devel,
        app/'maafw',app/'THIRD_PARTY_NOTICES/MaaDeps-v2.12.2')
    shutil.copyfile(stage/'mxu/LICENSE', app/'THIRD_PARTY_NOTICES/MXU-AGPL-3.0.txt')
    for entry, name, target in [('agent/main.py', 'MaaLimbusAgent', 'agent'),
                                ('tools/run_native.py', 'MaaLimbusRunner', 'runner'),
                                ('tools/launch_app.py', 'MaaLimbusLauncher', 'launcher')]:
        shutil.copytree(freeze(ROOT/entry, name, stage/name), app/target)
    interface = json.loads((ROOT/'assets/interface.json').read_text(encoding='utf-8'))
    interface['agent'] = {'child_exec': './agent/MaaLimbusAgent.exe', 'child_args': []}
    packaged_pretasks(interface)
    interface['license'] = './LICENSE'
    interface['icon'] = 'assets/' + interface['icon']
    interface['welcome'] = './README.md'
    interface['languages'] = {k:'assets/'+v for k,v in interface['languages'].items()}
    for resource in interface['resource']:
        resource['path'] = [p.replace('./resource/', './assets/resource/') for p in resource['path']]
    (app/'interface.json').write_text(json.dumps(interface, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    (app/'sources').mkdir()
    shutil.copyfile(inputs['mxu_source'], app/'sources/MXU-v2.7.1-source.zip')
    if custom_source:
        shutil.copyfile(custom_source,app/'sources/MXU-MaaLimbus-source.zip')
        shutil.copyfile(args.mxu_client/'build-proof.json',app/'sources/MXU-build-proof.json')
    shutil.copyfile(inputs['maa_source'], app/'sources/MaaFramework-v5.12.2-source.zip')
    copy_public_sources(app/'sources/MaaLimbus-source.zip')
    result = subprocess.run([str(app/'agent/MaaLimbusAgent.exe'), '--self-test'],
                            cwd=stage, capture_output=True, text=True, timeout=45)
    if result.returncode:
        raise RuntimeError('Packaged Agent self-test failed: '+result.stderr)
    self_test = json.loads(result.stdout.strip())
    if Path(self_test['application_root']) != app or not self_test['passed']:
        raise RuntimeError('Packaged Agent resolved the wrong resource directory')
    subprocess.run([str(app/'runner/MaaLimbusRunner.exe'), '--help'], cwd=stage,
                   capture_output=True, check=True, timeout=30)
    pending = pending_items(verified_dungeon_clear=args.verified_dungeon_clear)
    info = {'project':'MaaLimbus', 'development_only':True,
            'verified_dungeon_clear':bool(args.verified_dungeon_clear),
            'source_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
            'source_dirty':bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True)),
            'built_at':datetime.now(timezone.utc).isoformat(),
            'self_test':portable_self_test(self_test, app),
            'inputs':{k:{'sha256':digest(path),'source':ARCHIVES[k][1]} for k,path in inputs.items()},
            'mxu_modified':custom_proof is not None, 'maa_modified':False,
            'mxu_source_sha256':custom_proof['source_sha256'] if custom_proof else None,
            'corresponding_source_licenses':source_licenses,
            'python_distribution_notices':frozen_notices,
            'native_dependency_notices':native_notices,
            'pending':pending}
    if args.verified_dungeon_clear:
        # The claim is only as good as the record it points at, so hash that record.
        info['clear_evidence'] = {'path':args.clear_evidence.resolve().relative_to(ROOT.resolve()).as_posix(),
                                  'sha256':digest(args.clear_evidence)}
    (app/'build-info.json').write_text(json.dumps(info,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    manifest = {p.relative_to(app).as_posix():digest(p) for p in sorted(app.rglob('*'))
                if p.is_file() and 'evidence' not in p.relative_to(app).parts}
    (app/'package-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    # Verification can create empty evidence dirs. No private runtime data enters the zip.
    require_public(p for p in app.rglob('*') if public_file(p))
    record = dict(app=str(app), self_test=self_test,
                  **export_assets(app, stage/'release-assets'))
    (ROOT/'build/windows-package-latest.json').write_text(json.dumps(record,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(record,indent=2))


if __name__ == '__main__':
    main()
