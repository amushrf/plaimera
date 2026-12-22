"""Package layout rules: the A1 to A15 registry, import resolution and layer boundaries.

Standard library only. Imports are read from source with ast, so lazy imports
inside functions are checked too, which the fast tests do not execute.
"""
import ast
import pathlib
import re
import unittest

from plaimera import registry

ROOT = pathlib.Path(__file__).resolve().parents[2]
PKG = ROOT / "src" / "plaimera"

# Lower layers must not import higher ones. Units on the same rank that are
# listed in ISOLATED must not import each other.
LAYERS = [
    ("domain", 0),
    ("artifacts", 1),
    ("prompts", 1),
    ("adapters", 1),
    ("knowledge", 2),
    ("spl", 3),
    ("stages.prepare", 4),
    ("stages.retrieve", 4),
    ("stages.migrate.generate", 4),
    ("stages.migrate.verify", 4),
    ("stages.evaluate", 5),

    ("pipeline", 5),
    ("registry", 6),
    ("system", 6),
    ("studies", 6),
    ("cli", 7),
    ("__main__", 8),
]
ISOLATED = {"stages.prepare", "stages.retrieve", "stages.migrate.generate",
            "stages.migrate.verify", "stages.evaluate", "pipeline"}

def modules():
    out = {}
    for path in sorted(PKG.rglob("*.py")):
        rel = path.relative_to(PKG).with_suffix("")
        parts = list(rel.parts)
        is_pkg = parts[-1] == "__init__"
        if is_pkg:
            parts = parts[:-1]
        out[".".join(parts)] = (path, is_pkg)
    return out


MODULES = modules()


def top_level_names(path):
    names = set()
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                for n in ast.walk(t):
                    if isinstance(n, ast.Name):
                        names.add(n.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for a in node.names:
                names.add((a.asname or a.name).split(".")[0])
    return names


def internal_imports():
    """Yield (importer, imported module, imported name or None, line)."""
    for mod, (path, is_pkg) in MODULES.items():
        package = mod.split(".") if is_pkg else mod.split(".")[:-1]
        package = [p for p in package if p]
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and node.level:
                base = package[: len(package) - (node.level - 1)]
                target = ".".join(base + (node.module.split(".") if node.module else []))
                for a in node.names:
                    yield mod, target, a.name, node.lineno
            elif isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == "plaimera":
                for a in node.names:
                    yield mod, ".".join(node.module.split(".")[1:]), a.name, node.lineno
            elif isinstance(node, ast.Import):
                for a in node.names:
                    if a.name.split(".")[0] == "plaimera":
                        yield mod, ".".join(a.name.split(".")[1:]), None, node.lineno


def unit_of(mod):
    best = None
    for unit, rank in LAYERS:
        if mod == unit or mod.startswith(unit + "."):
            if best is None or len(unit) > len(best[0]):
                best = (unit, rank)
    return best


class RegistryTest(unittest.TestCase):
    def test_ids_are_a1_to_a15_once_each(self):
        self.assertEqual([c.id for c in registry.COMPONENTS], [f"A{n}" for n in range(1, 16)])

    def test_every_entry_point_imports(self):
        for c in registry.COMPONENTS:
            with self.subTest(c.id):
                self.assertTrue(callable(c.load()))

    def test_algorithm_module_paths_exist(self):
        for c in registry.COMPONENTS:
            with self.subTest(c.id):
                self.assertTrue((ROOT / c.path).is_file())

    def test_every_algorithm_file_is_registered(self):
        on_disk = {m for m in MODULES if m.split(".")[-1][:1] == "a" and m.split(".")[-1][1:3].isdigit()}
        self.assertEqual(on_disk | {"pipeline"}, {c.module for c in registry.COMPONENTS})

    def test_stages_are_known(self):
        for c in registry.COMPONENTS:
            self.assertIn(c.stage, registry.STAGES + (registry.ORCHESTRATION,))

    def test_support_paths_exist(self):
        for path, _ in registry.SUPPORT:
            self.assertTrue((ROOT / path).exists(), path)

    def test_stage_map_lists_every_algorithm(self):
        text = registry.stage_map()
        for c in registry.COMPONENTS:
            with self.subTest(c.id):
                self.assertIn(f"| {c.stage} | {c.id} | `{c.entry}` | `{c.path}` |", text)

    def test_stage_map_document_is_current(self):
        self.assertEqual((ROOT / "assets" / "stage-map.md").read_text(), registry.stage_map(),
                         "run: python3 -m plaimera stage-map --write")


class ImportTest(unittest.TestCase):
    def test_every_internal_import_resolves(self):
        for importer, target, name, line in internal_imports():
            with self.subTest(f"{importer}:{line}"):
                if target + "." + str(name) in MODULES:
                    continue                      # "from package import module"
                self.assertIn(target, MODULES, f"{importer}:{line} imports missing module {target}")
                if name not in (None, "*"):
                    self.assertIn(name, top_level_names(MODULES[target][0]),
                                  f"{importer}:{line}: {target} has no name {name}")

    def test_every_module_belongs_to_a_layer(self):
        for mod, (_, is_pkg) in MODULES.items():
            if mod == "" or (is_pkg and mod in ("stages", "stages.migrate")):
                continue
            self.assertIsNotNone(unit_of(mod), f"{mod} is not assigned to a layer")

    def test_layer_boundaries(self):
        crossings = set()
        for importer, target, name, _ in internal_imports():
            if target + "." + str(name) in MODULES:
                target = target + "." + name
            src, dst = unit_of(importer), unit_of(target)
            if src is None or dst is None or src[0] == dst[0]:
                continue
            upward = dst[1] > src[1]
            sideways = dst[1] == src[1] and src[0] in ISOLATED and dst[0] in ISOLATED
            if upward or sideways:
                crossings.add((importer, target))
        self.assertEqual(crossings, set(), "invalid layer crossings")

    def test_domain_imports_nothing_internal(self):
        for importer, target, _, line in internal_imports():
            if importer.startswith("domain") and not target.startswith("domain"):
                self.fail(f"{importer}:{line} imports {target}")

    def test_core_names_no_protocol_or_board(self):
        """Protocol, vendor and board knowledge belongs to cases/<case>/. The CLI keeps one default case."""
        terms = re.compile(r"gatt|cpu2|bluenrg|wb55|f407|ipcc|cccd|modbus|zephyr|freertos|\baci_|\bble\b", re.I)
        for module, (path, _) in MODULES.items():
            if module == "cli":
                continue
            for number, line in enumerate(path.read_text().splitlines(), 1):
                self.assertIsNone(terms.search(line), f"{module}:{number}: {line.strip()}")

    def test_only_cli_imports_instruments(self):
        for module, (path, _) in MODULES.items():
            for node in ast.walk(ast.parse(path.read_text())):
                sources = ([a.name for a in node.names] if isinstance(node, ast.Import)
                           else [node.module] if isinstance(node, ast.ImportFrom) else [])
                for source in sources:
                    if source and source.split(".")[0] == "plaimera_instruments":
                        self.assertEqual(module, "cli", f"{module}:{node.lineno}")

    def test_evaluation_uses_domain_inputs(self):
        for importer, target, _, line in internal_imports():
            if importer.startswith("stages.evaluate"):
                self.assertTrue(target.startswith("domain"), f"{importer}:{line} imports {target}")


if __name__ == "__main__":
    unittest.main()
