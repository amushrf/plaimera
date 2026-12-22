"""Adapters to the toolchain and the host-model test programs.

Architecture v2 keeps three adapters at the edge (toolchain, model endpoint,
rig) so each can be replaced or mocked without changing an algorithm. This
module holds the toolchain side: make-based cross builds of both boards and
host builds of the C test programs in firmware/host. The model endpoints are
in a07_generator.py and the rigs in a09_hil.py.

Builds run in one persistent cache tree per run and case. A snapshot is synced into it
by content: a file is rewritten only when its bytes differ, so make's
timestamp logic recompiles exactly the changed sources and never reuses an
object built from another candidate's text.
"""
from __future__ import annotations

import dataclasses
import json
import os
import pathlib
import re
import shutil
import subprocess
from typing import Iterable, Optional

from ...domain.models import CodeSnapshot, sha256_file


@dataclasses.dataclass
class BuildResult:
    ok: bool
    blocked: Optional[str]            # reason the build could not be attempted
    log: str
    artifacts: dict                   # name -> {"path", "sha256", "bytes"}
    maps: dict                        # variant -> map path
    commands: list


@dataclasses.dataclass
class TestRun:
    name: str
    command: list
    returncode: int
    output: str
    trace: Optional[pathlib.Path] = None
    cmdlog: Optional[pathlib.Path] = None

    @property
    def passed(self) -> bool:
        return self.returncode == 0


def run(cmd: list, cwd: pathlib.Path, timeout: int = 600, env: Optional[dict] = None) -> tuple:
    try:
        p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, timeout=timeout,
                           env={**os.environ, **(env or {})})
        return p.returncode, p.stdout
    except FileNotFoundError as e:
        return 127, f"{cmd[0]}: {e}"
    except subprocess.TimeoutExpired as e:
        partial = e.stdout or ""
        if isinstance(partial, bytes):
            partial = partial.decode(errors="replace")
        return 124, f"timeout after {timeout} s: {' '.join(cmd)}\n{partial}"


def tool_version(cmd: list) -> Optional[str]:
    code, out = run(cmd + ["--version"], pathlib.Path.cwd(), timeout=30)
    return out.splitlines()[0].strip() if code == 0 and out else None


class BuildCache:
    """firmware/ and vendor/ laid out as the Makefiles expect, updated by content.

    `identity` names the case and its pinned artifacts. Each identity has its own
    tree, so a work directory used for two cases, or for one case before and after
    a pin changed, never builds against the other SDK or its objects."""

    def __init__(self, workdir: pathlib.Path, vendor: pathlib.Path, identity: str):
        self.root = pathlib.Path(workdir) / "buildcache" / identity
        self.firmware = self.root / "firmware"
        self.firmware.mkdir(parents=True, exist_ok=True)
        link = self.root / "vendor"
        if not link.exists():
            link.symlink_to(pathlib.Path(vendor).resolve(), target_is_directory=True)
        reference, link = pathlib.Path(vendor).resolve().parent / "reference", self.root / "reference"
        if reference.is_dir() and not link.exists():
            link.symlink_to(reference, target_is_directory=True)
        self.current: Optional[str] = None

    def sync(self, snap: CodeSnapshot) -> pathlib.Path:
        if self.current == snap.revision:
            return self.firmware
        wanted = set(snap.files)
        for rel in snap.files:
            src = snap.root / rel
            dst = self.firmware / rel
            data = src.read_bytes()
            if not dst.exists() or dst.read_bytes() != data:
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(data)
                shutil.copymode(src, dst)
        for p in list(self.firmware.rglob("*")):
            rel = p.relative_to(self.firmware)
            if p.is_file() and "build" not in rel.parts and rel.as_posix() not in wanted:
                p.unlink()
        self.current = snap.revision
        return self.firmware


class Toolchain:
    image_label = "cross build"

    def __init__(self, cache: BuildCache, builds: Optional[dict] = None, arm_prefix: str = "arm-none-eabi-", jobs: int = 2,
                 sanitize: bool = True):
        self.cache = cache
        self.builds = builds or {}          # platform -> {"dir", "elf"} from case.yaml
        self.arm_prefix = arm_prefix
        self.jobs = jobs
        self.sanitize = sanitize

    def identity(self) -> dict:
        return {"arm_gcc": tool_version([self.arm_prefix + "gcc"]),
                "host_cc": tool_version(["cc"]), "make": tool_version(["make"])}

    def build_board(self, snap: CodeSnapshot, variants: Iterable[str]) -> BuildResult:
        if tool_version([self.arm_prefix + "gcc"]) is None:
            return BuildResult(False, f"{self.arm_prefix}gcc not found", "", {}, {}, [])
        fw = self.cache.sync(snap)
        board = self.builds[snap.platform]["dir"]
        log, artifacts, maps, cmds = [], {}, {}, []
        ok = True
        for v in variants:
            cmd = ["make", f"-j{self.jobs}", f"VARIANT={v}", f"PREFIX={self.arm_prefix}"]
            cmds.append(" ".join(cmd))
            code, out = run(cmd, fw / board)
            log.append(f"$ {' '.join(cmd)}  (in {board})\n{out}")
            if "BLOCKED" in out and code != 0:
                return BuildResult(False, out.strip().splitlines()[-1], "\n".join(log), artifacts,
                                   maps, cmds)
            if code != 0:
                ok = False
                break
            stem = (fw / board / self.builds[snap.platform]["elf"].format(variant=v)).with_suffix("")
            for ext in (".elf", ".bin", ".hex", ".map"):
                p = stem.with_suffix(ext)
                if p.exists():
                    artifacts[f"{v}{ext}"] = {"path": str(p), "sha256": sha256_file(p),
                                              "bytes": p.stat().st_size}
            maps[v] = stem.with_suffix(".map")
        return BuildResult(ok, None, "\n".join(log), artifacts, maps, cmds)

    def build_host(self, snap: CodeSnapshot, programs: Iterable[str]) -> BuildResult:
        if tool_version(["cc"]) is None:
            return BuildResult(False, "host C compiler (cc) not found", "", {}, {}, [])
        fw = self.cache.sync(snap)
        targets = [f"build/{p}" for p in programs]
        cmd = ["make", f"-j{self.jobs}"] + ([] if self.sanitize else ["SAN="]) + targets
        code, out = run(cmd, fw / "host")
        artifacts = {}
        for p in programs:
            path = fw / "host" / "build" / p
            if path.exists():
                artifacts[p] = {"path": str(path), "sha256": sha256_file(path),
                                "bytes": path.stat().st_size}
        return BuildResult(code == 0, None, f"$ {' '.join(cmd)}  (in host)\n{out}", artifacts, {},
                           [" ".join(cmd)])


class HostPrograms:
    """Runs the C programs of firmware/host from the build cache."""

    def __init__(self, cache: BuildCache):
        self.cache = cache

    def _bin(self, name: str) -> pathlib.Path:
        return self.cache.firmware / "host" / "build" / name

    def unit_tests(self, out_dir: pathlib.Path) -> TestRun:
        out_dir.mkdir(parents=True, exist_ok=True)
        cmd = [str(self._bin("test_core"))]
        code, out = run(cmd, out_dir, timeout=120)
        (out_dir / "test_core.log").write_text(out)
        return TestRun("test_core", cmd, code, out)

    def harness(self, binding: str, variant: str, args: list, out_dir: pathlib.Path,
                name: str, timeout: int = 300) -> TestRun:
        out_dir.mkdir(parents=True, exist_ok=True)
        trace = out_dir / f"{name}.trace.jsonl"
        cmdlog = out_dir / f"{name}.cmd.jsonl"
        cmd = [str(self._bin(f"harness_{binding}_{variant}"))] + args + \
              ["--trace", str(trace), "--cmdlog", str(cmdlog)]
        code, out = run(cmd, out_dir, timeout=timeout)
        (out_dir / f"{name}.log").write_text(out)
        return TestRun(name, cmd, code, out, trace, cmdlog)


def harness_result(trace: Optional[pathlib.Path]) -> dict:
    """The final 'result' record a harness run writes into its trace."""
    if trace is None or not pathlib.Path(trace).exists():
        return {}
    result = {}
    for line in pathlib.Path(trace).read_text().splitlines():
        if '"event":"result"' in line:
            result = json.loads(line)
    return result


def build_failure_kind(log: str, component: str) -> str:
    """Only count compiler/linker failures when their diagnostics are present."""
    if re.search(r"^ERROR: invalid integration edits:", log, re.M):
        return "patch_rejection"
    if "Traceback (most recent call last)" in log or re.search(r"^ERROR:", log, re.M):
        return "build_unclassified"
    if re.search(r"\berror:|\bundefined reference\b|\bmultiple definition\b|\bld(?:\.bfd|\.lld)?:", log, re.I):
        return {"cross": "cross_compile", "host": "host_compile"}.get(component, "build_unclassified")
    return "build_unclassified"


def fail_lines(output: str, limit: int = 6) -> list:
    """Keep compiler notes following a failure within the existing line budget."""
    failure = re.compile(
        r"\bFAIL\b|error:|BLOCKED|\bld(?:\.bfd|\.lld)?:|undefined reference|undefined symbol|multiple definition|cannot find|cannot open|overflow|relocation truncated", re.I)
    selected = []
    for line in output.splitlines():
        if len(selected) >= limit:
            break
        if failure.search(line) or (selected and re.search(r"\bnote:", line, re.I)):
            selected.append(line.strip())
    return selected
