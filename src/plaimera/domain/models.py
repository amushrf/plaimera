"""Records exchanged by the algorithms, and the shared conventions of rev 4.

Changes from the rev 4 class figures follow the redesign list of the
architecture v2 document:
  * Case exposes read-only operations (strategy_for, budget, criteria_for, ...)
    instead of fifteen writable fields.
  * Feedback derives scope_passed, all_required_checks_passed and blocked from
    the results recorded in it, so no caller can set a flag that disagrees
    with them.
  * Task and Context are immutable values.
  * TimingSpec owns its decision rule (decide).
"""
from __future__ import annotations

import collections
import dataclasses
import enum
import hashlib
import json
import math
import pathlib
import types
from typing import TYPE_CHECKING, Any, Mapping, Optional, Sequence

if TYPE_CHECKING:
    from .manifest import Manifest


class CheckStatus(str, enum.Enum):
    PASS = "PASS"          # completed and satisfied
    FAIL = "FAIL"          # completed and violated
    BLOCKED = "BLOCKED"    # unavailable, incomplete or unmodeled


class RunOutcome(str, enum.Enum):
    VERIFIED = "VERIFIED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class Stage(str, enum.Enum):
    BUILD = "BUILD"
    STATIC = "STATIC"
    HOST_TESTS = "HOST_TESTS"
    BEHAVIOR = "BEHAVIOR"
    TIMING = "TIMING"
    CONFORMANCE = "CONFORMANCE"
    ROBUSTNESS = "ROBUSTNESS"


SCOPED_STAGES = (Stage.BUILD, Stage.STATIC, Stage.HOST_TESTS)
HARDWARE_STAGES = (Stage.BEHAVIOR, Stage.TIMING, Stage.CONFORMANCE, Stage.ROBUSTNESS)


class Blocked(Exception):
    """A require() failed: the operation stops with a recorded reason."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class UnmodeledTransition(Blocked):
    """A8: the replay model has no recorded transition for this stimulus."""


class AcquisitionError(Exception):
    """A9: the rig or a recorder failed; partial traces are kept."""


def require(condition: Any, reason: str) -> None:
    """Rev 4 require(): stop the current operation with a recorded reason."""
    if not condition:
        raise Blocked(reason)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with pathlib.Path(path).open("rb") as f:
        while data := f.read(1024 * 1024): h.update(data)
    return h.hexdigest()


def freeze(value: Any) -> Any:
    """Deep read-only copy: dicts become mapping proxies, lists tuples."""
    if isinstance(value, Mapping):
        return types.MappingProxyType({k: freeze(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(freeze(v) for v in value)
    return value


def thaw(value: Any) -> Any:
    """Inverse of freeze, for JSON output."""
    if isinstance(value, Mapping):
        return {k: thaw(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [thaw(v) for v in value]
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, pathlib.Path):
        return str(value)
    return value


def to_json(value: Any) -> str:
    return json.dumps(thaw(value), indent=1, sort_keys=False, default=str)


# ---- code ----------------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class CodeSnapshot:
    """An immutable source tree. revision identifies its content (and the
    manifest it belongs to); build artifacts carry their own hashes."""
    root: pathlib.Path            # the firmware directory of this snapshot
    revision: str
    platform: str                 # platform id from case.yaml
    files: tuple                  # relative paths of the source files hashed
    patch_errors: tuple = ()      # set by A7 when a patch could not be applied
    parent: Optional[str] = None  # revision of the base it was made from

    @staticmethod
    def identity(root: pathlib.Path, manifest_hash: str, platform: str) -> tuple:
        """Revision of a tree: hash of (path, content hash) over its sources."""
        root = pathlib.Path(root)
        files = sorted(
            p.relative_to(root).as_posix() for p in root.rglob("*")
            if p.is_file() and not ({"build", "__pycache__"} & set(p.relative_to(root).parts)))
        h = hashlib.sha256()
        h.update(manifest_hash.encode())
        h.update(platform.encode())
        for rel in files:
            h.update(rel.encode() + b"\0" + sha256_file(root / rel).encode() + b"\n")
        return "r-" + h.hexdigest()[:16], tuple(files)


# ---- plan records ------------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class MigrationStep:
    id: str                       # "OBL:<obligation>" or "MAP:<concept>"
    kind: str                     # "obligation" or "mapping"
    subject: str                  # concept or obligation id
    mapping_type: str             # taxonomy type
    concepts: tuple               # concept ids this step realizes
    observables: tuple
    host_checks: tuple            # harness check groups proving this step
    depends_on: tuple             # step ids
    source_refs: tuple            # legacy binding node ids
    target_refs: tuple            # target binding or obligation node ids
    permitted_files: tuple        # files a patch for this step may edit
    integration_target: Optional[tuple[str, str]] = None  # SDK relative file and marker


@dataclasses.dataclass(frozen=True)
class Task:
    """A plan view for one step (immutable; made by Plan.for_step)."""
    step: MigrationStep
    base_revision: str
    verification_scope: tuple     # accepted step ids + this step
    concepts: tuple
    case: "Case"
    attempt: int                  # attempt number for this step, from 1


@dataclasses.dataclass(frozen=True)
class ContextItem:
    id: str
    kind: str                     # graph node type
    text: str
    provenance: str               # "artifact:location (extractor, rev)"
    required: bool
    score: float
    label: str = "current"        # current | history | repair_evidence
    tokens: int = 0


@dataclasses.dataclass(frozen=True)
class Context:
    items: tuple
    citations: tuple
    tokens: int
    budget: int

    def ids(self) -> set:
        return {i.id for i in self.items}


# ---- verification records ------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class CheckResult:
    stage: Stage
    status: CheckStatus
    revision: str
    scope: Optional[tuple]
    diagnostics: tuple = ()
    evidence: Mapping = dataclasses.field(default_factory=dict)
    tests_run: tuple = ()          # every stage says what actually ran

    def to_dict(self) -> dict:
        return {"stage": self.stage.value, "status": self.status.value, "revision": self.revision,
                "scope": list(self.scope) if self.scope is not None else None,
                "diagnostics": list(self.diagnostics), "tests_run": list(self.tests_run),
                "evidence": thaw(self.evidence)}


@dataclasses.dataclass(frozen=True)
class Episode:
    """A9: one scenario trial on one device for one revision."""
    id: str
    revision: str
    scenario: str
    trial: int
    board: str
    origin: str                   # "host_model" or "hil"
    status: CheckStatus           # PASS: completed as scripted; FAIL; BLOCKED: not acquired
    trace: Optional[pathlib.Path]
    cmdlog: Optional[pathlib.Path]
    result: Mapping
    reason: str = ""
    image: Mapping = dataclasses.field(default_factory=dict)

    def peer_events(self) -> list:
        if self.trace is None or not pathlib.Path(self.trace).exists():
            return []
        out = []
        for line in pathlib.Path(self.trace).read_text().splitlines():
            if line.strip():
                rec = json.loads(line)
                if rec.get("event") != "result":
                    out.append(rec)
        return out

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["status"] = self.status.value
        d["trace"] = str(self.trace) if self.trace else None
        d["cmdlog"] = str(self.cmdlog) if self.cmdlog else None
        d["result"] = thaw(self.result)
        d["image"] = thaw(self.image)
        return d


class Feedback:
    """Revision-specific diagnostics and evidence (A2's output).

    The pass flags are derived from what was recorded:
      scope_passed               every stage required for this call recorded PASS
      all_required_checks_passed scope_passed, full scope, hardware included
      blocked                    a recorded result or attached episode is BLOCKED
    """

    def __init__(self, revision: str, scope: Optional[tuple], hardware: bool,
                 not_applicable: Optional[Mapping] = None):
        self.not_applicable = dict(not_applicable or {})
        require(set(self.not_applicable) <= {s.value for s in HARDWARE_STAGES} and
                all(str(r).strip() for r in self.not_applicable.values()),
                "only hardware stages may be declared not applicable, each with a reason")
        self.revision = revision
        self.scope = scope
        self.hardware = hardware
        self._results: list = []
        self._episodes: list = []

    def record(self, result: CheckResult) -> None:
        require(result.revision == self.revision,
                f"result for {result.revision} recorded on feedback for {self.revision}")
        self._results.append(result)

    def attach(self, episodes: Sequence[Episode]) -> None:
        for e in episodes:
            require(e.revision == self.revision,
                    f"episode {e.id} belongs to {e.revision}, not {self.revision}")
        self._episodes.extend(episodes)

    @property
    def results(self) -> tuple:
        return tuple(self._results)

    @property
    def episodes(self) -> tuple:
        return tuple(self._episodes)

    def result_for(self, stage: Stage) -> Optional[CheckResult]:
        for r in self._results:
            if r.stage == stage:
                return r
        return None

    @property
    def blocked(self) -> bool:
        return (any(r.status == CheckStatus.BLOCKED for r in self._results)
                or any(e.status == CheckStatus.BLOCKED for e in self._episodes))

    def _required(self) -> tuple:
        return SCOPED_STAGES + (tuple(s for s in HARDWARE_STAGES if s.value not in self.not_applicable)
                                if self.hardware else ())

    @property
    def scope_passed(self) -> bool:
        return all(self.result_for(s) is not None and self.result_for(s).status == CheckStatus.PASS
                   for s in self._required())

    @property
    def all_required_checks_passed(self) -> bool:
        return self.scope_passed and self.hardware and self.scope is None

    def first_failure(self) -> Optional[CheckResult]:
        for r in self._results:
            if r.status != CheckStatus.PASS:
                return r
        return None

    def diagnostics_text(self) -> str:
        r = self.first_failure()
        if r is None:
            return ""
        return f"{r.stage.value} {r.status.value}: " + "; ".join(r.diagnostics)

    def to_dict(self) -> dict:
        return {"revision": self.revision,
                "scope": list(self.scope) if self.scope is not None else None,
                "hardware": self.hardware, "scope_passed": self.scope_passed,
                "all_required_checks_passed": self.all_required_checks_passed,
                "blocked": self.blocked,
                **({"not_applicable": self.not_applicable} if self.not_applicable else {}),
                "results": [r.to_dict() for r in self._results],
                "episodes": [e.to_dict() for e in self._episodes]}


@dataclasses.dataclass(frozen=True)
class TimingSpec:
    """A11: a frozen timing claim, with its decision rule."""
    id: str
    observable: str
    kind: str                     # EQUIVALENCE or NON_INFERIORITY
    scale: str                    # log_ratio or difference
    statistic: str                # median or mean
    lower: Optional[float]
    upper: float
    alpha: float
    resamples: int
    min_samples: int
    seed: int
    frozen: bool = True
    unit: str = "ms"

    def decide(self, interval: tuple) -> CheckStatus:
        lo, hi = interval
        if self.kind == "EQUIVALENCE":
            ok = self.lower is not None and self.lower < lo and hi < self.upper
        elif self.kind == "NON_INFERIORITY":
            ok = hi < self.upper
        else:
            raise Blocked(f"unsupported timing design {self.kind}")
        return CheckStatus.PASS if ok else CheckStatus.FAIL

    @staticmethod
    def from_dict(d: Mapping) -> "TimingSpec":
        return TimingSpec(id=d["id"], observable=d["observable"], kind=d["kind"], scale=d["scale"],
                          statistic=d["statistic"], lower=d.get("lower"), upper=float(d["upper"]),
                          alpha=float(d["alpha"]), resamples=int(d["resamples"]),
                          min_samples=int(d["min_samples"]), seed=int(d["seed"]),
                          frozen=bool(d.get("frozen", False)), unit=d.get("unit", "ms"))


# ---- case ----------------------------------------------------------------------------

class Case:
    """Pinned manifest, frozen protocol and everything derived from them.

    Read-only after construction (rev 4 'freeze'). Other classes use the
    operations below instead of reaching into fields."""

    __slots__ = ("_d",)

    def __init__(self, **fields: Any):
        object.__setattr__(self, "_d", types.MappingProxyType(dict(fields)))

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError("Case is frozen")

    def with_fields(self, **changes: Any) -> "Case":
        d = dict(self._d)
        d.update(changes)
        return Case(**d)

    # identity and inputs
    @property
    def id(self) -> str:
        return self._d["id"]

    @property
    def manifest(self) -> Manifest:
        return self._d["manifest"]

    @property
    def spec(self) -> Mapping:
        """Frozen case descriptor."""
        return self._d["spec"]

    @property
    def protocol(self) -> Mapping:
        return self._d["protocol"]

    @property
    def protocol_id(self) -> str:
        return self.protocol["id"]

    def path(self, name: str) -> pathlib.Path:
        return pathlib.Path(self.manifest.paths[name])

    def data(self, name: str) -> Mapping:
        """A frozen data file of the case: knowledge, feature_model, taxonomy, contract, timing."""
        return self._d["data"][name]

    # protocol operations
    def budget(self) -> int:
        return int(self.protocol["max_attempts"])

    def token_budget(self) -> int:
        return int(self.protocol["token_budget"])

    def procedure_limit(self) -> int:
        return int(self.protocol["procedure_limit"])

    def accepts_origin(self, origin: str) -> bool:
        return origin in self.protocol["accepted_evidence_origins"]

    def accepts_taxonomy_status(self, status: str) -> bool:
        return status in self.protocol["accepted_taxonomy_status"]

    def accepts_delta(self, delta: Mapping) -> bool:
        return delta.get("status") in self.protocol["accepted_delta_status"]

    def strategy_for(self, mapping_type: str) -> str:
        t = self.data("taxonomy")["types"].get(mapping_type)
        require(t is not None and t.get("strategy"), f"no strategy for mapping type {mapping_type}")
        return t["strategy"]

    def strategy_text(self, strategy: str) -> str:
        return self.data("taxonomy")["strategies"].get(strategy, "")

    def criteria_for(self, stage: Stage) -> Mapping:
        """Acceptance criteria of one stage under this protocol."""
        p = self.protocol
        contract = self.data("contract")
        if stage == Stage.BEHAVIOR:
            return {"scenarios": p["behavior_scenarios"], "suite": p["suite"],
                    "expected_deltas": [d for d in contract["expected_deltas"]
                                        if d["kind"] == "behavior" and self.accepts_delta(d)],
                    "nuisance_fields": contract["nuisance_fields"],
                    "nondeterminism": contract["nondeterminism"]}
        if stage == Stage.ROBUSTNESS:
            return {"scenarios": p["robustness_scenarios"], "suite": p["suite"]}
        if stage == Stage.CONFORMANCE:
            return {"expected_deltas": [d for d in contract["expected_deltas"]
                                        if d["kind"] == "conformance" and self.accepts_delta(d)]}
        if stage == Stage.TIMING:
            specs = {s["id"]: s for s in self.data("timing")["specs"]}
            return {"specs": [TimingSpec.from_dict(specs[i]) for i in p["timing_specs"]]}
        return {}

    def features(self) -> tuple:
        return tuple(self.spec["features"])

    def permitted_sources(self) -> tuple:
        return tuple(self.spec["permitted_sources"])

    @property
    def checks(self) -> Any:
        """The case's own checks (domain/case_checks.py); defaults when the case has none."""
        found = self._d.get("checks")
        if found is None:
            from .case_checks import CaseChecks
            found = CaseChecks(self._d.get("spec", {}))
        return found

    # derived parts (set by CasePreparer)
    @property
    def baseline(self) -> Any:
        return self._d.get("baseline")

    @property
    def replay_model(self) -> Any:
        return self._d.get("replay_model")

    @property
    def model(self) -> Any:
        return self._d["model"]

    @property
    def target_project(self) -> CodeSnapshot:
        return self._d["target_project"]

    @property
    def legacy_project(self) -> CodeSnapshot:
        return self._d["legacy_project"]

    @property
    def rig(self) -> Any:
        return self._d["rig"]

    @property
    def workdir(self) -> pathlib.Path:
        return pathlib.Path(self._d["workdir"])

    def get(self, name: str, default: Any = None) -> Any:
        return self._d.get(name, default)


@dataclasses.dataclass(frozen=True)
class Outcome:
    status: RunOutcome
    revision: Optional[str]
    archive: Optional[pathlib.Path]
    reason: str
    protocol_id: str
    evidence_origin: str
    attempts_used: int
    summary: Mapping = dataclasses.field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"status": self.status.value, "revision": self.revision,
                "archive": str(self.archive) if self.archive else None, "reason": self.reason,
                "protocol_id": self.protocol_id, "evidence_origin": self.evidence_origin,
                "attempts_used": self.attempts_used, "summary": thaw(self.summary)}


def verdict(passed: bool, evidence: Any) -> tuple:
    """Rev 4 verdict(): PASS or FAIL once evidence completeness is established."""
    return (CheckStatus.PASS if passed else CheckStatus.FAIL), evidence


def tokens_of(text: str) -> int:
    """Token estimate used for context budgets: one token per four characters."""
    return max(1, math.ceil(len(text) / 4))


@dataclasses.dataclass
class Device:
    name: str
    platform: str
    binding: str
    image: dict = dataclasses.field(default_factory=dict)
    revision: Optional[str] = None


@dataclasses.dataclass(frozen=True)
class Patch:
    step: str
    attempt: int
    edits: tuple
    rationale: str
    citations: tuple
    raw: str = ""

    @staticmethod
    def from_dict(d: dict, step: str, attempt: int, raw: str = "") -> "Patch":
        require(isinstance(d, dict), "model output is not a JSON object")
        edits = d.get("edits", [])
        require(isinstance(edits, list), "patch edits must be a list")
        return Patch(step=step, attempt=attempt, edits=tuple(edits),
                     rationale=str(d.get("rationale", "")).strip(),
                     citations=tuple(str(c) for c in d.get("citations", [])), raw=raw)

    def to_dict(self) -> dict:
        return {"step": self.step, "attempt": self.attempt, "edits": list(self.edits),
                "rationale": self.rationale, "citations": list(self.citations)}


class Plan:
    """Ordered steps of one migration. Hides its data (architecture v2 check:
    the one run record that satisfies information hiding)."""

    def __init__(self, steps: list, case: Case):
        self._steps = {s.id: s for s in steps}
        self._order = [s.id for s in steps]
        self._done: list = []
        self._attempts = collections.Counter()
        self._case = case

    @property
    def steps(self) -> list:
        return [self._steps[i] for i in self._order]

    def step(self, step_id: str) -> MigrationStep:
        return self._steps[step_id]

    def accepted(self) -> list:
        return [i for i in self._order if i in self._done]

    def next_ready_step(self) -> Optional[MigrationStep]:
        for i in self._order:
            s = self._steps[i]
            if i not in self._done and all(d in self._done for d in s.depends_on):
                return s
        return None

    def for_step(self, step: MigrationStep, base_revision: str) -> Task:
        self._attempts[step.id] += 1
        scope = tuple(self.accepted()) + (step.id,)
        return Task(step=step, base_revision=base_revision, verification_scope=scope,
                    concepts=step.concepts, case=self._case, attempt=self._attempts[step.id])

    def mark_complete(self, step: MigrationStep) -> None:
        if step.id not in self._done:
            self._done.append(step.id)

    def complete(self) -> bool:
        return all(i in self._done for i in self._order)

    def dependents(self, step_id: str) -> list:
        out, frontier = [], [step_id]
        while frontier:
            cur = frontier.pop()
            for s in self.steps:
                if cur in s.depends_on and s.id not in out:
                    out.append(s.id)
                    frontier.append(s.id)
        return out

    def implicated(self, feedback) -> list:
        """Steps whose observables, checks or subject the failing diagnostics name."""
        failure = feedback.first_failure()
        if failure is None:
            return []
        text = (" ".join(failure.diagnostics)).lower()
        hits = []
        for s in self.steps:
            words = [s.subject.lower()] + [c.split(":")[-1].lower() for c in s.host_checks]
            for obs in s.observables:
                words += [w for w in obs.lower().replace(",", " ").split() if len(w) > 3]
            if any(w and w in text for w in words):
                hits.append(s.id)
        return hits

    def reopen_impacted(self, feedback) -> bool:
        """Reopen the implicated steps and their dependents in dependency order.
        Returns False when no supported repair target is found; acceptance
        criteria are never touched."""
        hits = self.implicated(feedback)
        if not hits:
            return False
        reopen = set(hits)
        for h in hits:
            reopen.update(self.dependents(h))
        self._done = [i for i in self._done if i not in reopen]
        return True

    def to_dict(self) -> dict:
        return {"steps": [{"id": s.id, "kind": s.kind, "type": s.mapping_type,
                           "depends_on": list(s.depends_on), "host_checks": list(s.host_checks),
                           "strategy": self._case.strategy_for(s.mapping_type)}
                          for s in self.steps],
                "accepted": self.accepted(), "attempts": dict(self._attempts)}
