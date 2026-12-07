"""The modules split out of atlas_telegram.py (change: split-large-modules;
audit 2026-12-07, item M2-4): the old names still work and the layers do
not loop."""

import ast
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_COMPONENT = os.path.dirname(_HERE)
sys.path.insert(0, _COMPONENT)

import atlas_telegram as tg  # noqa: E402
import atlas_telegram_base  # noqa: E402
import atlas_telegram_messages  # noqa: E402
import atlas_telegram_render  # noqa: E402

# Lowest layer first. A module may import only the modules before it.
LAYERS = (atlas_telegram_base, atlas_telegram_render,
          atlas_telegram_messages)


def parsed(module):
    with open(module.__file__, "r", encoding="utf-8") as handle:
        return ast.parse(handle.read())


def own_names(module):
    """Names a module binds at the top level with a def, a class or an
    assignment to a plain name."""
    names = set()
    for node in parsed(module).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
                elif isinstance(target, ast.Tuple):
                    names.update(element.id for element in target.elts
                                 if isinstance(element, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target,
                                                            ast.Name):
            names.add(node.target.id)
    return names


def imported_modules(module):
    found = set()
    for node in ast.walk(parsed(module)):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


class SplitModulesTest(unittest.TestCase):
    def test_every_moved_name_is_still_on_atlas_telegram(self):
        for module in LAYERS:
            names = own_names(module)
            self.assertTrue(names, module.__name__)
            for name in sorted(names):
                self.assertIs(getattr(tg, name, None), getattr(module, name),
                              "%s.%s" % (module.__name__, name))

    def test_a_split_module_imports_only_lower_layers(self):
        # atlas_telegram.py runs as a script: a module that imported it
        # back would load a second copy of it.
        local = {module.__name__ for module in LAYERS} | {"atlas_telegram"}
        for position, module in enumerate(LAYERS):
            allowed = {lower.__name__ for lower in LAYERS[:position]}
            self.assertEqual(
                sorted((imported_modules(module) & local) - allowed), [],
                module.__name__)

    def test_the_path_helper_reads_the_root_of_atlas_telegram(self):
        # `resolve` stays in atlas_telegram.py: a caller that sets
        # `atlas_telegram._REPO_ROOT` must change where it looks.
        self.assertEqual(tg.resolve.__module__, tg.__name__)
        self.assertIs(tg._REPO_ROOT, atlas_telegram_base._REPO_ROOT)


if __name__ == "__main__":
    unittest.main()
