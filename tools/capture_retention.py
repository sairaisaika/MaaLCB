"""Plan or apply pressure-only intermediate capture reclamation, with no device."""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from maalimbus.evidence import capture_retention
from maalimbus.common import workspace
from maalimbus.common.controller_lease import ControllerLease
from maalimbus.common.storage import write_json


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory',type=Path,default=ROOT/'evidence/runtime/capacity-reservation')
    parser.add_argument('--reserve-bytes',type=int,default=64_000_000)
    parser.add_argument('--apply-plan',type=Path)
    parser.add_argument('--report',type=Path,default=ROOT/'build/capture-retention-plan.json')
    parser.add_argument('--settle',action='store_true',
        help='Run the end-of-task reclaim now, offline (the app closed), moving frames to the archive')
    parser.add_argument('--seconds',type=float,default=1800.0,help='Time bound of --settle')
    args=parser.parse_args()
    if not 0<=args.reserve_bytes<=workspace.BUDGET_BYTES:
        parser.error('Reservation must fit the project cap')
    # Reuse the single-controller lease so a live task cannot begin while an
    # offline compaction plan is being applied. This tool creates no controller.
    lease=ControllerLease.acquire(ROOT/'build/controller.lock')
    try:
        if args.settle:
            # The end-of-task reclaim, offline and without its 60 s bound: the folder
            # taken as 'this task' is the newest run folder of the installation.
            runtime=capture_retention.roots(ROOT)[1][-1]
            newest=max((p for p in runtime.iterdir() if p.is_dir()),key=lambda p:p.stat().st_mtime)
            result=dict(capture_retention.settle(ROOT,newest,seconds=args.seconds),kind='capture_settle_offline',
                        directory=str(newest),files=[],sufficient=True,game_inputs=0)
        elif args.apply_plan:
            expected=json.loads(args.apply_plan.read_text(encoding='utf8'))
            if expected.get('kind')!='capture_retention_plan':raise ValueError('Native retention plan required')
            result=capture_retention.apply(ROOT,Path(expected['directory']),expected)
            result={**result,'kind':'capture_retention_result','applied':True,
                    'after_bytes':workspace.size(ROOT),'game_inputs':0}
        else:
            result=capture_retention.plan(ROOT,args.directory,args.reserve_bytes)
        # The report is written even over the line: a reclaim tool that cannot say
        # what it would move because the folder is full is no relief (2026-11-29:
        # 'Workspace budget exceeded' with 8.45 GB used, before anything was planned).
        print(json.dumps({k:v for k,v in result.items() if k!='files'},ensure_ascii=False),flush=True)
        with workspace.live_writes():   # checked against free disk space, as the in-app tidy's record is
            write_json(args.report,result)
        print('selected_files='+str(len(result['files'])))
        return 0 if result['sufficient'] else 1
    finally:lease.close()


if __name__=='__main__':raise SystemExit(main())
