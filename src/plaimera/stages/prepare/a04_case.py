"""A4: case preparation and baseline capture (CasePreparer.prepare_case).

    manifest = pin_and_hash(inputs); require(complete_and_compatible(manifest))
    require(protocol.max_attempts > 0); case = Case(manifest, freeze(protocol))
    legacy = build_exact(manifest.legacy); require(legacy.build_passed)
    episodes = run_hil(legacy, case.baseline_suite, case.rig, manifest)
    require(baseline_is_usable(episodes, case.criteria))
    case.baseline = freeze_baseline(legacy, episodes, case.criteria)
    case.replay_model = checks.build_replay(checks.reference_traces())

Pinning covers the case data, the firmware sources, the declared artifacts
(their commits and digests are compared with the pinned ones), the toolchain
identities, the model configuration and whatever the case's own checks add.
What only a board can tell is read from the board; a protocol that requires it
blocks here until it is recorded in case.yaml.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import time

import yaml
from typing import Any, Optional

from .acquire import case_files, declared, indexed_documents, pin_files
from ...artifacts import make_snapshot
from ...domain.case_checks import load_checks
from ...domain.manifest import Manifest
from ...domain.ports import Toolchain
from ...domain.models import (Case, CheckStatus, CodeSnapshot, freeze, require,
                      sha256_bytes, sha256_file, to_json)

DATA_FILES = ("knowledge", "feature_model", "taxonomy", "contract", "timing")


def git_head(repo: pathlib.Path) -> Optional[str]:
    try:
        return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True,
                              text=True, timeout=30).stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


class CasePreparer:
    def __init__(self, hil: Any = None, verifier: Any = None):
        self.hil = hil                # HilRunner (A9)
        self.verifier = verifier      # for build_exact (A2 BUILD stage)

    # ---- loading and pinning -------------------------------------------------------
    @staticmethod
    def load_spec(case_dir: pathlib.Path) -> dict:
        spec_path = case_dir / "case.yaml"
        if spec_path.is_file():
            spec = yaml.safe_load(spec_path.read_text())
        else:
            spec = json.loads((case_dir / "case.json").read_text())
        spec["_dir"] = str(case_dir.resolve())
        if spec.get("artifacts"):
            spec["vendor_repos"] = declared(case_dir, spec)["git"]
        return spec

    @staticmethod
    def load_protocol(case_dir: pathlib.Path, name: str) -> dict:
        path = pathlib.Path(case_dir) / f"protocol_{name}.json"
        require(path.is_file(), f"case {pathlib.Path(case_dir).name} has no protocol {name}")
        return json.loads(path.read_text())

    def pin_and_hash(self, case_dir: pathlib.Path, spec: dict, protocol_name: str,
                     toolchain: Optional[Toolchain], model=None, rig=None) -> tuple:
        root = (case_dir / spec["root"]).resolve()
        firmware = root / spec["firmware"]
        vendor = root / spec["vendor"]
        entries, problems = [], []

        def add_file(entry_id: str, kind: str, path: pathlib.Path) -> None:
            if path.is_file():
                entries.append({"id": entry_id, "kind": kind,
                                "path": str(path.relative_to(root)), "sha256": sha256_file(path)})
            else:
                problems.append(f"missing {kind} {path}")

        for name in DATA_FILES + ("decisions",):
            require((case_dir / spec[name]).is_file(), f"case file {spec[name]} missing")
        require((case_dir / f"protocol_{protocol_name}.json").is_file(), f"protocol {protocol_name} missing")
        require((case_dir / spec["model"]["path"]).is_file(), "model file missing")
        for p in case_files(case_dir):
            if not p.is_relative_to(firmware):
                add_file(f"case:{p.relative_to(case_dir).as_posix()}", "case_file", p)
        for folder in ("src/plaimera", "scripts"):
            for p in sorted((root/folder).rglob("*")):
                if p.is_file() and p.suffix in (".py",".sh") and "__pycache__" not in p.parts:add_file("framework:"+str(p.relative_to(root)),"implementation",p)
        for rel in ("requirements.lock", "requirements.txt", "Makefile", "pyproject.toml"):
            add_file("environment:"+rel,"environment",root/rel)
        for document in spec.get("documents",[]):
            kind = "board_reference" if document.get("kind") == "board_reference" else "document"
            add_file("document:" + document["path"], kind, root / document["path"])
        for p in sorted(firmware.rglob("*")):
            rel = p.relative_to(firmware)
            if p.is_file() and "build" not in rel.parts and "__pycache__" not in rel.parts:
                add_file(f"firmware:{rel.as_posix()}", "source", p)
        checks = load_checks(case_dir, spec)
        for repo in spec["vendor_repos"]:
            head = git_head(vendor / repo["name"])
            entries.append({"id": f"vendor:{repo['name']}", "kind": "vendor",
                            "path": f"{spec['vendor']}/{repo['name']}", "commit": head,
                            "pinned": repo["commit"], "url": repo["url"]})
            if head is None:
                problems.append(f"vendor repository {repo['name']} missing (python -m plaimera fetch --case {case_dir})")
            elif head != repo["commit"]:
                problems.append(f"vendor {repo['name']} at {head}, pinned {repo['commit']}")
        for find in (pin_files, indexed_documents):
            more, bad = find(case_dir, spec)
            entries += more
            problems += bad
        from .pins import verify_repo
        links={(vendor/r["name"]).resolve():r["commit"] for r in spec["vendor_repos"]}
        for repo in spec["vendor_repos"]:
            if git_head(vendor/repo["name"]):
                problems += [repo["name"]+": "+p for p in verify_repo(vendor/repo["name"],links)]
        original=spec.get("original_reference")
        if original:
            import hashlib
            path=root/original["path"]; identity=path/"SOURCE_IDENTITY.json"
            if not identity.is_file() or sha256_file(identity)!=original["identity_sha256"]:problems.append("original reference identity changed")
            else:
                source=json.loads(identity.read_text())
                for rel,sha in source["files"].items():
                    p=path/rel
                    if not p.is_file():problems.append("original missing "+rel);continue
                    b=p.read_bytes()
                    if hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()!=sha:problems.append("original modified "+rel)
                entries.append({"id":"original:source","kind":"original","commit":source["commit"],"identity_sha256":sha256_file(identity)})
        for rel,expected in spec.get("embedding",{}).get("assets",{}).items():
            p=root/rel
            if not p.is_file() or sha256_file(p)!=expected:problems.append("embedding artifact missing or changed: "+rel)
            else:add_file("embedding:"+rel,"embedding",p)
        if rig is not None:entries.append({"id":"rig:config","kind":"rig",**rig.describe()})
        descriptor = spec["target"].get("integration_targets")
        if descriptor:
            from ...adapters.toolchain.integration import integration_catalog
            try:
                catalog = integration_catalog(firmware, vendor, descriptor)
                entries.append({"id": "integration:catalog", "kind": "editable_interface", "files": catalog,
                                "sha256": sha256_bytes(json.dumps(catalog, sort_keys=True).encode())})
            except (OSError, ValueError, KeyError) as exc:
                problems.append("SDK integration catalog unavailable: " + str(exc))
        more, bad = checks.pin(spec, vendor)
        entries += more
        problems += bad
        if toolchain is not None:
            entries.append({"id": "toolchain", "kind": "toolchain", **toolchain.identity()})
        model = dict(model.info) if model is not None else spec["model"]
        entries.append({"id": "model:config", "kind": "model", **model})
        body = json.dumps(entries, sort_keys=True).encode()
        manifest = Manifest(case_id=spec["id"], entries=freeze(entries), hash=sha256_bytes(body)[:16],
                            paths=freeze({"root": str(root), "firmware": str(firmware),
                                          "vendor": str(vendor), "case_dir": str(case_dir.resolve())}))
        return manifest, problems

    def load(self, case_dir: pathlib.Path, protocol_name: str, workdir: pathlib.Path,
             toolchain: Optional[Toolchain] = None, model: Any = None, rig: Any = None) -> Case:
        """Pin, freeze the protocol and make the two snapshots (no baseline yet)."""
        case_dir = pathlib.Path(case_dir).resolve()
        spec = self.load_spec(case_dir)
        protocol = self.load_protocol(case_dir, protocol_name)
        require(protocol.get("frozen") is True, f"protocol {protocol_name} is not frozen")
        manifest, problems = self.pin_and_hash(case_dir, spec, protocol_name, toolchain, model, rig)
        require(not problems, "manifest incomplete or incompatible: " + "; ".join(problems))
        require(int(protocol["max_attempts"]) > 0, "protocol.max_attempts must be positive")
        checks = load_checks(case_dir, spec)
        not_ready = checks.protocol_problems(protocol)
        require(not not_ready, "; ".join(not_ready))
        if protocol.get("require_actual_model"):
            require(getattr(model,"info",{}).get("kind") in ("llama_cpp","ollama"),"this protocol requires a frozen actual model configuration; recorded patches are rehearsal only")
        data = {name: json.loads((case_dir / spec[name]).read_text()) for name in DATA_FILES}
        workdir = pathlib.Path(workdir).resolve()
        store = workdir / "snapshots"
        firmware = pathlib.Path(manifest.paths["firmware"])
        legacy = make_snapshot(firmware, {}, spec["legacy"]["platform"], manifest.hash, store)
        overlay_dir = case_dir / spec["target"]["overlay"]
        overlays = {p.relative_to(overlay_dir).as_posix(): p.read_bytes()
                    for p in overlay_dir.rglob("*") if p.is_file()}
        target = make_snapshot(firmware, overlays, spec["target"]["platform"], manifest.hash, store)
        return Case(id=spec["id"], manifest=manifest, checks=checks, spec=freeze(spec), protocol=freeze(protocol),
                    data=freeze(data), legacy_project=legacy, target_project=target, model=model,
                    rig=rig, workdir=str(workdir), baseline=None, replay_model=None,
                    integration_catalog=manifest.entry("integration:catalog")["files"]
                    if spec["target"].get("integration_targets") else {},
                    prepared_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))

    # ---- A4 -------------------------------------------------------------------------
    def prepare_case(self, case: Case, baseline_builder: Any) -> Case:
        legacy = case.legacy_project
        build = self.verifier.build_exact(legacy, case)
        record = case.workdir / "legacy_build.json"
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(to_json(build.to_dict()) + "\n")
        require(build.status == CheckStatus.PASS,
                "legacy build failed: " + "; ".join(build.diagnostics) + f"; build record: {record}")
        episodes = self.hil.run_hil(legacy, case.protocol["baseline_suite"], case.rig, case.manifest,
                                    case.workdir / "baseline")
        require(all(e.status != CheckStatus.BLOCKED for e in episodes) and episodes,
                "baseline acquisition blocked: " + "; ".join(e.reason for e in episodes
                                                               if e.status == CheckStatus.BLOCKED))
        baseline = baseline_builder(legacy, episodes, case)
        replay = case.checks.build_replay(case.checks.reference_traces(case, self.verifier), case)
        return case.with_fields(baseline=baseline, replay_model=replay, legacy_build=build)
