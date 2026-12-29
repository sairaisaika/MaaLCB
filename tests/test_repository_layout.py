"""The layout a reader may rely on (docs/specs/readable-repository.md, L1-L4)."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'src' / 'maalimbus'
LONGEST = 100
#: Functions still over LONGEST lines, with the length they had when last cut. A number may
#: only go down, and a function that got short enough leaves the list.
OVERLONG = {}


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
