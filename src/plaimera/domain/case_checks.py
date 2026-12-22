"""What the core asks a case about itself.

The core knows how to pin inputs, plan steps, retrieve evidence, apply patches,
build, compare traces and keep records. It knows no protocol, vendor stack or
board. A case supplies those in the package or module named by `checks` in
case.yaml, as a class `Checks` derived from CaseChecks. The files are case
files, so every run manifest pins their digests.

Each method below states the default, which asks for nothing. A method that
finds missing evidence calls require(); it never returns a pass for it.
"""
from __future__ import annotations

import importlib.util
import pathlib
import sys
from typing import Any, Mapping

from .models import require


class CaseChecks:
    # Which verification stages show a failure of a concept (A13).
    concept_stages: Mapping = {}
    # Functions whose behavior depends on the SDK integration edits (A13).
    integration_symbols: tuple = ()
    # Timing samples: {spec id: function(episodes) -> list} and the scenario they come from (A11).
    timing_extractors: Mapping = {}
    timing_scenario = "stream"
    # Scenarios the host model can run.
    scenarios: frozenset = frozenset()

    def __init__(self, spec: Mapping):
        self.spec = spec

    def binding(self, platform: str) -> str:
        side = "legacy" if platform == self.spec["legacy"]["platform"] else "target"
        return self.spec[side]["binding"]

    # ---- Prepare ---------------------------------------------------------------
    def pin(self, spec: Mapping, vendor: pathlib.Path) -> tuple:
        """More manifest entries and problems, for inputs only this case has."""
        return [], []

    def protocol_problems(self, protocol: Mapping) -> list:
        """Reasons this protocol cannot run on this case yet."""
        return []

    def readiness_rows(self, protocol: Mapping) -> list:
        return []

    def reference_traces(self, case: Any, verifier: Any) -> list:
        """Independent recordings of the target stack for the replay model (A8)."""
        return []

    def build_replay(self, traces: list, case: Any) -> Any:
        return None

    # ---- adapters; None selects the core implementation --------------------------
    def make_toolchain(self, cache: Any, sanitize: bool) -> Any:
        return None

    def make_programs(self, cache: Any) -> Any:
        return None

    def make_physical_rig(self, config: dict, toolchain: Any) -> Any:
        return None

    def make_behavior(self, contract: dict) -> Any:
        return None

    def harness_binding(self, platform: str) -> str:
        """Host image that stands for a platform when the rig runs a scenario."""
        return self.binding(platform)

    def harness_args(self, snapshot: Any, platform: str) -> list:
        """Extra host-harness arguments for a candidate."""
        return []

    # ---- Migrate: verification ----------------------------------------------------
    def variants(self, scoped: bool) -> list:
        return ["fixture"]

    def host_programs(self, platform: str, variants: list) -> list:
        return []

    def image_checks(self, case: Any, rules: Mapping, board: Any, target: bool) -> tuple:
        """(diagnostics, evidence, names of the checks that ran) for the linked images."""
        return [], {}, []

    def static_first(self, view: Any) -> tuple:
        """(diagnostics, names) before the obligation checks. `view` holds the parsed target sources."""
        return [], []

    def static_rules(self, view: Any) -> tuple:
        """(diagnostics, names) after the realization checks."""
        return [], []

    def host_tests(self, verifier: Any, code: Any, case: Any, groups: list, full: bool,
                   out: pathlib.Path) -> tuple:
        """(diagnostics, blocked reasons, evidence, names of the tests that ran)."""
        return [], ["the case defines no host tests"], {}, []

    def conformance(self, case: Any, episodes: list) -> tuple:
        """(diagnostics, evidence, names) for the interface the peer can discover."""
        return [], {}, []

    def robustness(self, episodes: list) -> tuple:
        """(diagnostics, evidence) beyond the pass or fail of each robustness scenario."""
        return [], {}

    # ---- Evaluate -------------------------------------------------------------------
    def final_check(self, system: Any, snapshot: Any, out: pathlib.Path) -> dict:
        """A scenario the repair loop never saw, run on the final candidate."""
        return {"status": "BLOCKED", "reason": "the case defines no held-out check"}


def load_checks(case_dir: pathlib.Path, spec: Mapping) -> CaseChecks:
    """Import the checks of a case from its own folder."""
    name = spec.get("checks")
    if not name:
        return CaseChecks(spec)
    case_dir = pathlib.Path(case_dir).resolve()
    path = (case_dir / name).resolve()
    require(path.is_relative_to(case_dir), "case checks must lie inside the case folder")
    package = path.is_dir()
    entry = path / "__init__.py" if package else path
    require(entry.is_file(), f"case checks {name} not found")
    module_name = f"plaimera_case_{case_dir.name}"
    loaded = sys.modules.get(module_name)
    if loaded is None or pathlib.Path(loaded.__file__) != entry:
        for stale in [m for m in sys.modules if m == module_name or m.startswith(module_name + ".")]:
            del sys.modules[stale]
        found = importlib.util.spec_from_file_location(
            module_name, entry, submodule_search_locations=[str(path)] if package else None)
        loaded = importlib.util.module_from_spec(found)
        sys.modules[module_name] = loaded
        try:
            found.loader.exec_module(loaded)
        except BaseException:
            del sys.modules[module_name]
            raise
    require(issubclass(getattr(loaded, "Checks", object), CaseChecks), f"{name} defines no Checks class")
    return loaded.Checks(spec)
