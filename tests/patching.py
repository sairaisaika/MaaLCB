"""Replace a name of the Mirror loop for one test, in every file of the loop that uses it.

The loop is spread over ``mirror/runner.py``, its parts and ``mirror/steps/``, and each file
imports the names it needs. A replacement made only on ``runner`` would leave the others as
they are, so the test would drive the real function without saying so.
"""
import importlib

from maalimbus.mirror.whole_source import LOOP_MODULES


def patch_loop(monkeypatch, name, value):
    """Set ``name`` to ``value`` wherever the loop holds what ``runner`` calls ``name``."""
    modules = [importlib.import_module('maalimbus.mirror.' + module) for module in LOOP_MODULES]
    held = [module for module in modules if name in vars(module)]
    assert held, 'the loop has no %s' % name
    original = vars(modules[-1]).get(name, vars(held[0])[name])
    for module in held:
        if vars(module)[name] is original:
            monkeypatch.setattr(module, name, value)
