"""Architecture boundary tests (refactor-prep/TARGET_ARCHITECTURE.md §6).

Walks the ``ast`` import graph of ``src/rapidfoam`` and fails when a bounded
context imports a context it must not. This keeps the Phase 1–6 boundaries from
eroding. Two pre-existing inversions are listed in ``KNOWN_DEBT`` with the phase
that removes them; a new violation is a hard failure.
"""

from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "src" / "rapidfoam"
sys.path.insert(0, str(SRC.parent))

# source context -> contexts it must not import. Every name here must be a real
# package or module under src/rapidfoam (checked by test_rules_name_real_contexts);
# a misspelt name silently disables the rule it appears in.
FORBIDDEN = {
    "core": {"geometry", "meshing", "postproc", "casegen", "runtime", "web", "cli"},
    "config": {"geometry", "postproc", "casegen", "runtime", "web", "cli"},
    "geometry": {"meshing", "postproc", "casegen", "web", "cli"},
    "meshing": {"postproc", "casegen", "web", "cli"},
    "postproc": {"meshing", "casegen", "web", "cli"},
    "casegen": {"postproc", "web", "cli"},
    # Copied to the cluster and run standalone on Python 3.6: stdlib only.
    "runtime": {"core", "config", "geometry", "meshing", "postproc", "casegen", "web", "cli"},
    "web": {"cli"},
}

# (source module, imported module) pairs that are known debt.
KNOWN_DEBT: set[tuple[str, str]] = set()

# (source context, imported context) pairs allowed during migration.
CONTEXT_DEBT: set[tuple[str, str]] = set()

CONTEXTS = set(FORBIDDEN) | {"cli"}

# Pure data modules config.py may import from meshing (see
# test_config_reaches_meshing_only_through_leaf_tables).
LEAF_TABLES = ("meshing/quality.py", "meshing/presets.py")


def _module_name(path: Path) -> str:
    rel = path.relative_to(SRC.parent).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _imported_modules(tree: ast.AST, package: str) -> list[str]:
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                if node.module:
                    modules.append(node.module)
                continue
            # Resolve relative imports against the importing module's package.
            base = package.split(".")
            if node.level > 1:
                base = base[: len(base) - (node.level - 1)]
            if node.module:
                modules.append(".".join(base + [node.module]))
            else:
                modules.extend(".".join(base + [alias.name]) for alias in node.names)
    return modules


def _context(module: str) -> str | None:
    parts = module.split(".")
    if len(parts) >= 2 and parts[0] == "rapidfoam" and parts[1] in CONTEXTS:
        return parts[1]
    return None


class ArchitectureBoundaryTest(unittest.TestCase):
    def test_no_forbidden_context_imports(self):
        violations: list[str] = []
        for path in sorted(SRC.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            source_module = _module_name(path)
            source_context = _context(source_module)
            if source_context is None or source_context not in FORBIDDEN:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            package = source_module if path.name == "__init__.py" else source_module.rpartition(".")[0]
            for imported in _imported_modules(tree, package):
                imported_context = _context(imported)
                if imported_context is None:
                    continue
                if imported_context not in FORBIDDEN[source_context]:
                    continue
                if (source_context, imported_context) in CONTEXT_DEBT:
                    continue
                if (source_module, imported) in KNOWN_DEBT:
                    continue
                violations.append(f"{source_module} -> {imported}")
        self.assertEqual([], sorted(set(violations)),
                         "forbidden cross-context imports found")

    def test_rules_name_real_contexts(self):
        # Regression: the rules once named a phantom "writers" context, so no
        # module was ever stopped from importing casegen.
        for name in CONTEXTS | set().union(*FORBIDDEN.values()):
            self.assertTrue((SRC / name).is_dir() or (SRC / f"{name}.py").is_file(),
                            f"architecture rule names unknown context {name!r}")

    def test_config_reaches_meshing_only_through_leaf_tables(self):
        # config.py deliberately imports the limit/preset tables from meshing
        # (their single source of truth), so meshing is not forbidden for it.
        # That is only safe while those modules -- and meshing/__init__.py, which
        # every such import runs -- stay import-free data: an internal import
        # there would drag meshing logic into every config/core/postproc user
        # and can create an import cycle through config.
        for rel in ("meshing/__init__.py", *LEAF_TABLES):
            path = SRC / rel
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            package = _module_name(path) if path.name == "__init__.py" else _module_name(path).rpartition(".")[0]
            internal = [m for m in _imported_modules(tree, package) if m.split(".")[0] == "rapidfoam"]
            self.assertEqual([], internal, f"{rel} must not import rapidfoam modules")

        config = SRC / "config.py"
        tree = ast.parse(config.read_text(encoding="utf-8"), filename=str(config))
        allowed = {_module_name(SRC / rel) for rel in LEAF_TABLES}
        reached = {m for m in _imported_modules(tree, "rapidfoam") if _context(m) == "meshing"}
        self.assertLessEqual(reached, allowed,
                             "config.py may import from meshing only the leaf data tables")

    def test_relative_imports_are_resolved(self):
        tree = ast.parse("from ..postproc import forces\nfrom . import axes\n")
        self.assertEqual(["rapidfoam.postproc", "rapidfoam.core.axes"],
                         _imported_modules(tree, "rapidfoam.core"))


if __name__ == "__main__":
    unittest.main()
