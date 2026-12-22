"""Provenance and attempt records stored in a migration run."""
from __future__ import annotations

import dataclasses
import pathlib
from typing import Mapping

from .models import Blocked

@dataclasses.dataclass(frozen=True)
class Manifest:
    """A4: every pinned input with its hash. Frozen; read by A4, A5 and A9."""
    case_id: str
    entries: tuple                # mappings: id, kind, path, sha256 / commit, version
    hash: str
    paths: Mapping                # resolved locations: root, firmware, vendor, case_dir

    def entry(self, entry_id: str) -> Mapping:
        for e in self.entries:
            if e["id"] == entry_id:
                return e
        raise Blocked(f"manifest has no entry {entry_id}")


@dataclasses.dataclass(frozen=True)
class EvidenceRef:
    path: str
    sha256: str


@dataclasses.dataclass(frozen=True)
class AttemptRecord:
    n: int
    step: str
    attempt: int
    candidate: str | None
    accepted: bool
    blocked: bool | str
    result: str
    context_tokens: int
    prompt_chars: int
    prompt_tokens: int | None
    output_tokens: int | None
    changed_files: int
    base_revision: str | None = None
    failure_kind: str | None = None
    patch_fingerprint: str | None = None
    duplicate_of_attempt: int | None = None
    repair_status: str | None = None


@dataclasses.dataclass(frozen=True)
class RunManifest:
    case: str
    hash: str
    entries: tuple
    paths: Mapping
    schema_version: int = 1
