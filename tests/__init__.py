"""Shared test helpers."""
import importlib
import pathlib

CASES = pathlib.Path(__file__).resolve().parents[1] / "cases" / "legacy"


def ble_checks(module=None):
    """The checks package of the BLE case, or one of its modules."""
    from plaimera.domain.case_checks import load_checks
    from plaimera.stages.prepare.a04_case import CasePreparer
    case_dir = CASES / "legacy" / "case1_ble_temperature_oled_baseline_v4tov5"
    package = type(load_checks(case_dir, CasePreparer.load_spec(case_dir))).__module__
    return importlib.import_module(package + ("." + module if module else ""))
