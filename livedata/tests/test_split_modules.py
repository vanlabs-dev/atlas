"""The modules split out of atlas_live.py (change: split-large-modules;
audit 2026-12-07, item M2-4): the old names still work, the layers do not
loop, and the read-site scan covers the files the code moved to."""

import ast
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_COMPONENT = os.path.dirname(_HERE)
sys.path.insert(0, _COMPONENT)

import atlas_live as al  # noqa: E402
import atlas_live_base  # noqa: E402
import atlas_live_codec  # noqa: E402
import atlas_live_gate  # noqa: E402
import atlas_live_postprocess  # noqa: E402
import atlas_live_screener  # noqa: E402

# Lowest layer first. A module may import only the modules before it.
LAYERS = (atlas_live_base, atlas_live_postprocess, atlas_live_codec,
          atlas_live_gate, atlas_live_screener)
# Rebound inside atlas_live_base on first use; a copy in atlas_live would
# go stale, so it is not imported back.
NOT_REEXPORTED = {"_AHV"}
KEY_BUILDERS = {"storage_prefix", "storage_key_identity_u16",
                "storage_key_blake2_concat_u16", "storage_key"}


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
    def test_every_moved_name_is_still_on_atlas_live(self):
        for module in LAYERS:
            names = own_names(module) - NOT_REEXPORTED
            self.assertTrue(names, module.__name__)
            for name in sorted(names):
                self.assertIs(getattr(al, name, None), getattr(module, name),
                              "%s.%s" % (module.__name__, name))

    def test_a_split_module_imports_only_lower_layers(self):
        # atlas_live.py runs as a script: a module that imported it back
        # would load a second copy of it.
        local = {module.__name__ for module in LAYERS} | {"atlas_live"}
        for position, module in enumerate(LAYERS):
            allowed = {lower.__name__ for lower in LAYERS[:position]}
            self.assertEqual(
                sorted((imported_modules(module) & local) - allowed), [],
                module.__name__)

    def test_literal_read_sites_in_the_split_modules_are_declared(self):
        # test_chain_reads scans atlas_live.py only. The key builders moved
        # to atlas_live_codec, so their own calls are scanned here.
        declared = {read.item for read in al.CHAIN_READS}
        calls = 0
        for module in LAYERS:
            for node in ast.walk(parsed(module)):
                if not (isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Name)
                        and node.func.id in KEY_BUILDERS
                        and len(node.args) >= 2):
                    continue
                calls += 1
                item = node.args[1]
                if isinstance(item, ast.Constant):
                    self.assertIn(item.value, declared, module.__name__)
        self.assertTrue(calls, "found no key-builder call; the scan is broken")


if __name__ == "__main__":
    unittest.main()
