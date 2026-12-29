"""The layout a reader may rely on (docs/specs/readable-repository.md, L1-L4)."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'src' / 'maalimbus'
LONGEST = 100
#: Functions still over LONGEST lines, with the length they had when last cut. A number may
#: only go down, and a function that got short enough leaves the list.
OVERLONG = {
    'src/maalimbus/mirror/runner.py:step': 4064,
    'src/maalimbus/mirror/window.py:_plan_step': 890,
    'src/maalimbus/mirror/runner.py:candidates_of': 596,
    'src/maalimbus/screen/vision.py:classify': 490,
    'agent/recognition.py:observe': 428,
    'agent/recognition.py:_run': 392,
    'src/maalimbus/mirror_map/map_vision.py:map_clicks': 366,
    'src/maalimbus/evidence/hud_evidence.py:diagnostic_index': 249,
    'src/maalimbus/daily/lux_run.py:run': 233,
    'src/maalimbus/mirror/runner.py:_walk': 219,
    'src/maalimbus/mirror/runner.py:shop_state': 166,
    'agent/recognition.py:run': 160,
    'src/maalimbus/mirror/runner.py:_normalise_view_once': 153,
    'src/maalimbus/team/deployment_evidence.py:diagnostic_index': 147,
    'src/maalimbus/evidence/capture_retention.py:_run_rows': 146,
    'src/maalimbus/report/run_metrics.py:metrics': 142,
    'src/maalimbus/shop/shop_transaction.py:reconcile_purchase': 136,
    'src/maalimbus/reward/reward_task.py:execute': 136,
    'src/maalimbus/reward/paid_reward_action.py:prepare': 134,
    'src/maalimbus/learning/shop_value_training.py:load_reviewed_episodes': 133,
    'src/maalimbus/mirror/window.py:dispatch_facts': 132,
    'src/maalimbus/shop/shop_outcomes.py:sync': 120,
    'src/maalimbus/gifts/fusion_vision.py:next_input': 119,
    'src/maalimbus/gifts/floor_gifts.py:observe_three_free': 119,
    'src/maalimbus/mirror/runner.py:run_flow': 115,
    'src/maalimbus/reward/reward_receipt_audit.py:verify': 114,
    'src/maalimbus/release/own_capture.py:offer': 113,
    'src/maalimbus/evidence/evidence_capacity.py:admit': 112,
    'src/maalimbus/shop/shop_skill_vision.py:read_subpage': 111,
    'agent/main.py:main': 110,
    'src/maalimbus/evidence/capture_retention.py:_source_references': 109,
    'src/maalimbus/shop/shop_settings.py:resolve_shop_settings': 107,
    'src/maalimbus/battle/battle_vision.py:battle_hud': 104,
    'src/maalimbus/mirror_map/map_vision.py:party_point': 103,
}


def _sources():
    return sorted([*PACKAGE.rglob('*.py'), *(ROOT / 'agent').rglob('*.py')])


def _functions():
    for path in _sources():
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8-sig'))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = '%s:%s' % (path.relative_to(ROOT).as_posix(), node.name)
                yield name, node.end_lineno - node.lineno + 1


def test_every_module_lives_in_a_named_package():
    assert [p.name for p in PACKAGE.glob('*.py')] == ['__init__.py']


def test_every_package_says_what_it_is_for():
    for path in PACKAGE.glob('*/__init__.py'):
        assert ast.get_docstring(ast.parse(path.read_text(encoding='utf-8'))), path.parent.name


def test_common_depends_on_no_other_package():
    for path in (PACKAGE / 'common').glob('*.py'):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8-sig'))):
            if isinstance(node, ast.ImportFrom):
                assert node.level < 2 and not (node.level == 0 and (node.module or '').startswith('maalimbus.')
                                               and not node.module.startswith('maalimbus.common')), (path.name, node.lineno)


def test_no_function_grows_past_the_limit():
    longest = {}
    for name, lines in _functions():
        longest[name] = max(lines, longest.get(name, 0))
    too_long = {name: lines for name, lines in longest.items() if lines > OVERLONG.get(name, LONGEST)}
    assert not too_long, 'split these, or make them shorter than before: %s' % too_long
    done = [name for name in OVERLONG if longest.get(name, 0) <= LONGEST]
    assert not done, 'short enough now, take them off OVERLONG: %s' % done
