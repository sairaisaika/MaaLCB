"""Read a function that was cut into phases as the one text it means.

The long functions of this project are a list of phases: ``step`` calls
``self._step_read_map(tick)``, which works on the same ``tick``. The checks that compare
the program with its registry (which reasons it gives, which records it settles, in which
order) are about the whole sequence, not about where it was cut. ``whole`` puts every
phase back where it is called and drops the ``tick.`` prefix; the result is for reading
and parsing only, it is never run.
"""
import ast
import inspect
import re
import textwrap
from pathlib import Path

#: The Mirror loop's own files, in reading order: the parts first, the loop that uses them last.
LOOP_MODULES = ('loop_limits', 'loop_settings', 'game_input', 'frames', 'observer', 'page_facts', 'map_nodes',
                'map_view', 'node_flow', 'one_shot', 'run_records', 'steps.page', 'steps.map', 'steps.team',
                'steps.shop', 'steps.gifts', 'steps.entry', 'steps.pages', 'steps.act', 'steps.recover',
                'steps.watch', 'runner')
_CALL = re.compile(r'^(\s*)(return |decided = )?(?:self\.)?(\w+)\((\w+)\)\s*$')


def _records(tree):
    """The name each cut function gives the record its phases share."""
    return {node.targets[0].id for node in ast.walk(tree)
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name) and node.value.func.id == 'SimpleNamespace'}


def _phases(tree, lines, records):
    """``{name: (its record's name, its statements, its first line, its last line)}``."""
    found = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or not node.args.args:
            continue
        names = [arg.arg for arg in node.args.args]
        if names[-1] not in records or names[:-1] not in ([], ['self']):
            continue
        body = node.body[1:] if ast.get_docstring(node) is not None else node.body
        first = node.body[0].end_lineno if body is not node.body else node.lineno
        # Comments above the first statement belong to the phase.
        text = '\n'.join(lines[first:node.end_lineno])
        found[node.name] = (names[-1], textwrap.dedent(text).split('\n'), node.lineno, node.end_lineno)
    return found


def whole(source):
    """``source`` with every phase put back into the function that calls it."""
    source = source.replace('\r\n', '\n')
    tree = ast.parse(source)
    lines = source.split('\n')
    records = _records(tree)
    phases = _phases(tree, lines, records)

    def expand(block):
        out, index = [], 0
        while index < len(block):
            line = block[index]
            index += 1
            call = _CALL.match(line)
            if call is None or call[3] not in phases or phases[call[3]][0] != call[4]:
                out.append(line)
                continue
            out += [call[1] + inner if inner.strip() else inner for inner in expand(phases[call[3]][1])]
            if call[2] == 'decided = ':
                index += 2      # ``if decided is not None:`` and the line under it
        return out

    cut = {number for _, _, first, last in phases.values() for number in range(first, last + 1)}
    text = '\n'.join(expand([line for number, line in enumerate(lines, 1) if number not in cut]))
    for name in records & {record for record, *_ in phases.values()}:
        text = re.sub(r'^\s*%s = SimpleNamespace\(.*\)\n' % name, '', text, flags=re.M)
        text = re.sub(r'(?<![\w.])%s\.' % name, '', text)
    return text


def whole_file(path):
    """The text of ``path`` with its phases put back; for ``runner.py``, the whole Mirror loop."""
    path = Path(path)
    if path.name != 'runner.py':
        return whole(path.read_text(encoding='utf-8'))
    files = [path.parent / (name.replace('.', '/') + '.py') for name in LOOP_MODULES]
    return whole('\n\n'.join(file.read_text(encoding='utf-8') for file in files))


def whole_function(function):
    """The text of one function or class with its phases put back."""
    text = whole_file(inspect.getsourcefile(function))
    lines, name = text.split('\n'), function.__name__
    owner = function.__qualname__.split('.')[0]
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.ClassDef) and node.name == owner and owner != name:
            node = next(item for item in node.body if getattr(item, 'name', None) == name)
        elif not (isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name == name and owner == name):
            continue
        return '\n'.join(lines[node.lineno - 1:node.end_lineno]) + '\n'
    raise LookupError(function.__qualname__)
