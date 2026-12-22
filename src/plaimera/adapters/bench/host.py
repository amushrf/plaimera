"""Host firmware harness implementing the bench interface."""
from __future__ import annotations

import contextlib
import pathlib
from typing import Iterable, Optional

from ..toolchain import HostPrograms, harness_result
from ...domain.case_checks import CaseChecks
from ...domain.manifest import Manifest
from ...domain.ports import Toolchain
from ...domain.models import AcquisitionError, CheckStatus, CodeSnapshot, Device


class HostModelRig:
    origin = "host_model"

    def __init__(self, toolchain: Toolchain, programs: HostPrograms, checks: CaseChecks, variant: str = "fixture"):
        self.toolchain = toolchain
        self.programs = programs
        self.checks = checks
        self.scenarios = checks.scenarios
        self.variant = variant
        self.snapshot: Optional[CodeSnapshot] = None

    def describe(self) -> dict:
        return {"rig": "host_model", "origin": self.origin, "variant": self.variant}

    def device_for(self, platform: str) -> Device:
        return Device(name=f"host_model:{self.checks.binding(platform)}", platform=platform,
                      binding=self.checks.harness_binding(platform))

    def supports(self, suite: Iterable[dict]) -> bool:
        return all(s["scenario"] in self.scenarios for s in suite)

    def flash_application(self, dut: Device, code: CodeSnapshot) -> None:
        program = f"harness_{dut.binding}_{self.variant}"
        res = self.toolchain.build_host(code, [program])
        if not res.ok:
            raise AcquisitionError(f"host-model image {program} did not build: "
                                   + res.log.strip().splitlines()[-1][:300])
        dut.image = {"program": program, **res.artifacts.get(program, {})}
        dut.revision = code.revision
        self.snapshot = code

    def installed_configuration_matches(self, dut: Device, manifest: Manifest,
                                        code: CodeSnapshot) -> bool:
        return dut.revision == code.revision and bool(dut.image.get("sha256"))

    def restore_preconditions(self, dut: Device, scenario: dict) -> None:
        """Every harness process starts from reset with no bonds or storage."""

    @contextlib.contextmanager
    def capture_all(self, dut: Device, out_dir: pathlib.Path, name: str):
        out_dir.mkdir(parents=True, exist_ok=True)
        yield {"trace": out_dir / f"{name}.trace.jsonl", "cmdlog": out_dir / f"{name}.cmd.jsonl"}

    def run_peer_script(self, dut: Device, scenario: dict, out_dir: pathlib.Path, name: str,
                        timeout: int = 300) -> dict:
        args = ["--scenario", scenario["scenario"]] + self.checks.harness_args(self.snapshot, dut.platform)
        run = self.programs.harness(dut.binding, self.variant, args, out_dir, name, timeout)
        if run.returncode not in (0, 1):
            raise AcquisitionError(f"harness exited {run.returncode}: {run.output[-300:]}")
        result = harness_result(run.trace)
        if not result:
            raise AcquisitionError(f"no result record in {run.trace}")
        return {"status": CheckStatus.PASS if run.returncode == 0 else CheckStatus.FAIL,
                "result": result, "trace": run.trace, "cmdlog": run.cmdlog,
                "log": run.output}
