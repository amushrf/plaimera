"""A9: hardware-in-the-loop execution (HilRunner.run_hil) and the rigs.

    dut = rig.device_for(code.platform); require(suite.schedule and rig.supports(suite))
    flash_application(dut, code.image)
    require(installed_configuration_matches(dut, manifest, code))
    for scenario, trial in suite.schedule:
        restore_preconditions; with capture_all: reset_as_specified; run_peer_script
        except AcquisitionError: blocked_outcome
        episodes.append(save_episode(...)); stop at the first BLOCKED

HostModelRig and PhysicalRig are re-exported for existing callers.
"""
from __future__ import annotations

import pathlib

from ....adapters.bench import PhysicalRig
from ....adapters.bench.host import HostModelRig
from ....domain.manifest import Manifest
from ....domain.ports import Bench
from ....domain.models import AcquisitionError, Blocked, CheckStatus, CodeSnapshot, Episode, require


class HilRunner:
    def run_hil(self, code: CodeSnapshot, suite: list, rig: Bench, manifest: Manifest,
                out_dir: pathlib.Path) -> list:
        out_dir = pathlib.Path(out_dir) / code.revision
        episodes = []
        try:
            dut = rig.device_for(code.platform)
            require(suite and rig.supports(suite), "the rig does not support the suite")
            if hasattr(rig,"bind_manifest"):rig.bind_manifest(manifest)
            rig.flash_application(dut, code)
            require(rig.installed_configuration_matches(dut, manifest, code),
                    "installed configuration does not match the snapshot")
        except (AcquisitionError,Blocked) as e:
            return [self._blocked(code, suite[0]["scenario"] if suite else "-", 1, rig, str(e))]
        for sc in suite:
            for trial in range(1, int(sc.get("trials", 1)) + 1):
                name = f"{sc['scenario']}-t{trial}"
                try:
                    rig.restore_preconditions(dut, sc)
                    with rig.capture_all(dut, out_dir, name):
                        outcome = rig.run_peer_script(dut, sc, out_dir, name)
                    ep = Episode(id=f"{code.revision}:{name}", revision=code.revision,
                                 scenario=sc["scenario"], trial=trial, board=dut.name,
                                 origin=rig.origin, status=outcome["status"], trace=outcome["trace"],
                                 cmdlog=outcome["cmdlog"], result=outcome["result"],
                                 image=dict(dut.image))
                except (AcquisitionError,Blocked) as e:
                    ep = self._blocked(code, sc["scenario"], trial, rig, str(e))
                episodes.append(ep)
                if ep.status == CheckStatus.BLOCKED:
                    return episodes
        return episodes

    @staticmethod
    def _blocked(code: CodeSnapshot, scenario: str, trial: int, rig: Bench, reason: str) -> Episode:
        active=getattr(rig,"active",{})
        trace=pathlib.Path(active["trace"]) if active.get("trace") and pathlib.Path(active["trace"]).is_file() else None
        cmdlog=pathlib.Path(active["cmdlog"]) if active.get("cmdlog") and pathlib.Path(active["cmdlog"]).is_file() else None
        return Episode(id=f"{code.revision}:{scenario}-t{trial}", revision=code.revision,
                       scenario=scenario, trial=trial, board=rig.describe()["rig"], origin=rig.origin,
                       status=CheckStatus.BLOCKED, trace=trace, cmdlog=cmdlog, result={}, reason=reason)
