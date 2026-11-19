import ast, glob, os, unittest

LIB = os.path.join(os.path.dirname(__file__), "..", "..", "lib", "xerm_ui")


class Imports(unittest.TestCase):
    def test_no_alias_is_bound_to_two_different_modules(self):
        """`import a as x` then `import b as x` silently shadows the first: every call on x then fails."""
        for path in glob.glob(os.path.join(LIB, "*.py")):
            seen = {}
            for node in ast.parse(open(path).read()).body:
                names = []
                if isinstance(node, ast.ImportFrom):
                    names = [(a.asname or a.name, "%s.%s" % (node.module or "." * node.level, a.name)) for a in node.names]
                elif isinstance(node, ast.Import):
                    names = [(a.asname or a.name, a.name) for a in node.names]
                for alias, target in names:
                    self.assertNotIn(alias, seen, "%s: %r is imported twice (%s and %s)" % (os.path.basename(path), alias, seen.get(alias), target))
                    seen[alias] = target

    def test_every_logic_call_in_app_exists(self):
        """Every `al.x` / `acl.x` the window calls must exist in the module it points at."""
        import sys
        sys.path.insert(0, os.path.join(LIB, ".."))
        import importlib
        tree = ast.parse(open(os.path.join(LIB, "app.py")).read())
        alias = {}
        for n in tree.body:
            if isinstance(n, ast.ImportFrom) and n.level == 1:
                for a in n.names:
                    alias[a.asname or a.name] = a.name
        for n in ast.walk(tree):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and alias.get(n.value.id, "").endswith("_logic"):
                mod = importlib.import_module("xerm_ui." + alias[n.value.id])
                self.assertTrue(hasattr(mod, n.attr), "%s.%s does not exist in %s" % (n.value.id, n.attr, alias[n.value.id]))


if __name__ == "__main__":
    unittest.main()
