"""A8: stateful replay of the target stack (ReplayModel.build_replay, replay_log).

    build_replay(traces): require(validated_target_traces(traces));
        model.add_ordered_transitions(trace, scope) for each trace; freeze
    replay_record(stimulus, session, model): require(session.scope_matches(model));
        transition = model.match(state, normalize(stimulus), scope)
        require(transition is not None, "UnmodeledTransition")
        return session.schedule_transition(transition)

The case's ReplayRules say what a stimulus is, how dynamic identifiers map to
stable names and which stimuli change the state. State effects apply only when
the recorded response says the command succeeded; a refused request leaves the
state as it was. HOST_TESTS replays every command log of the candidate against
the frozen model: a command, argument set or response the reference never
produced blocks the test instead of passing it.
"""
from __future__ import annotations

import json
import pathlib
from typing import Any, Iterable, Optional

from ....domain.models import UnmodeledTransition, require, sha256_file

class ReplayRules:
    """How a case turns log records into stimuli and state. Supplied by its checks."""
    initial: dict = {}
    effects: dict = {}          # stimulus name -> state change when it succeeded

    def normalize(self, session: "ReplaySession", rec: dict) -> Optional[tuple]:
        """Stimulus key of one log record; None for response records."""
        raise NotImplementedError

    def note_response(self, session: "ReplaySession", rec: dict, last_key: Optional[tuple]) -> None:
        """Learn dynamic identifiers, such as handles, from a response record."""


class ReplaySession:
    def __init__(self, scope: dict, rules: ReplayRules):
        self.scope = dict(scope)
        self.rules = rules
        self.state = dict(rules.initial)
        self.handles: dict = {}       # dynamic identifier -> stable name
        self.steps = 0

    def signature(self) -> tuple:
        return tuple(self.state.values())

    def scope_matches(self, model: "ReplayModel") -> bool:
        return all(model.scope.get(k) == v for k, v in self.scope.items())

    def schedule_transition(self, key: tuple, status: Optional[int]) -> None:
        if status in (None, 0):
            self.state.update(self.rules.effects.get(key[0], {}))
        self.steps += 1


class ReplayModel:
    def __init__(self, scope: dict, rules: ReplayRules):
        self.scope = dict(scope)
        self.rules = rules
        self._t: dict = {}
        self._frozen = False
        self.sources: list = []

    def add_ordered_transitions(self, records: Iterable[dict]) -> None:
        require(not self._frozen, "replay model is frozen")
        s = ReplaySession(self.scope, self.rules)
        last = None
        for rec in records:
            if "response" in rec:
                self.rules.note_response(s, rec, last)
                continue
            key = self.rules.normalize(s, rec)
            status = rec.get("status") if "cmd" in rec else None
            self._t.setdefault((s.signature(), key), set()).add(status)
            s.schedule_transition(key, status)
            last = key

    def freeze(self) -> "ReplayModel":
        self._frozen = True
        self._t = {k: frozenset(v) for k, v in self._t.items()}
        return self

    def match(self, signature: tuple, key: tuple) -> Optional[frozenset]:
        return self._t.get((signature, key))

    def __len__(self) -> int:
        return len(self._t)

    def describe(self) -> dict:
        return {"scope": self.scope, "transitions": len(self._t), "sources": self.sources}

    @staticmethod
    def build_replay(traces: list, rules: ReplayRules, case: Any = None) -> "ReplayModel":
        require(traces, "no target reference traces")
        scope = dict(traces[0]["scope"])
        model = ReplayModel(scope, rules)
        for t in traces:
            path = pathlib.Path(t["path"])
            require(path.is_file() and sha256_file(path) == t["sha256"],
                    f"reference trace {path} missing or changed since it was pinned")
            require(t["scope"] == scope, "reference traces disagree on scope")
            if case is not None:
                require(case.accepts_origin(t["origin"]),
                        f"reference trace origin {t['origin']} not accepted by {case.protocol_id}")
            model.add_ordered_transitions(read_log(path))
            model.sources.append({"path": str(path), "sha256": t["sha256"], "origin": t["origin"]})
        return model.freeze()


def read_log(path: pathlib.Path) -> list:
    out = []
    for line in pathlib.Path(path).read_text().splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def replay_record(rec: dict, session: ReplaySession, model: ReplayModel,
                  last_key: Optional[tuple]) -> Optional[tuple]:
    """Replay one log record. Returns the stimulus key (None for a response).
    Raises UnmodeledTransition for a stimulus or response the model lacks."""
    require(session.scope_matches(model), "session scope differs from the replay model")
    if "response" in rec:
        model.rules.note_response(session, rec, last_key)
        return None
    key = model.rules.normalize(session, rec)
    recorded = model.match(session.signature(), key)
    if recorded is None:
        raise UnmodeledTransition(f"no recorded transition for {key} in state "
                                  + ", ".join(f"{k}={v}" for k, v in session.state.items()))
    status = rec.get("status") if "cmd" in rec else None
    if status not in recorded:
        raise UnmodeledTransition(f"{key[0]} answered {status}; recorded answers {sorted(map(str, recorded))}")
    session.schedule_transition(key, status)
    return key


def replay_log(path: pathlib.Path, model: ReplayModel, scope: dict,
               skip_prefixes: tuple = ()) -> dict:
    """Replay a whole command log in a fresh session (one session per test)."""
    session = ReplaySession(scope, model.rules)
    last = None
    for n, rec in enumerate(read_log(path), 1):
        name = rec.get("cmd") or rec.get("peer") or rec.get("response") or ""
        if name.startswith(skip_prefixes):
            continue
        try:
            key = replay_record(rec, session, model, last)
        except UnmodeledTransition as e:
            return {"status": "BLOCKED", "line": n, "reason": e.reason, "replayed": session.steps}
        if key is not None:
            last = key
    return {"status": "PASS", "replayed": session.steps}
