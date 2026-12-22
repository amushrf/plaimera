#!/usr/bin/env python3
"""Assemble the target firmware project from the pinned STM32CubeWB example.

Copies Projects/P-NUCLEO-WB55.Nucleo/Applications/BLE/BLE_Custom from a
pinned STM32CubeWB checkout into build/project (the SDK checkout is never
modified), replaces the template's custom service files with the temperature ones,
adds the board and portable sources, and inserts the lines listed in
App/integration_edits.json into USER CODE blocks of the template (app_ble.c
and app_conf.h). Every anchor must match exactly once, so a different SDK
release fails here instead of building something unreviewed. The edit list is
data, not code, so a migration step can add a hook without editing this file.

Writes build/project/INTEGRATION.json with SHA-256 hashes of every input and
every edited file, for the Plaimera evidence archive.

Usage: python3 integrate.py [--sdk ../../vendor/STM32CubeWB] [--out build/project]
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

PINNED_COMMIT = "7c5aa7dcd2c0abe787f922bb06a6213c724d08e4"   # STM32CubeWB v1.24.0
EXAMPLE = Path("Projects/P-NUCLEO-WB55.Nucleo/Applications/BLE/BLE_Custom")
HERE = Path(__file__).resolve().parent
COMMON = HERE.parent / "common"

OWN_APP_FILES = ["custom_app.c", "custom_app.h", "custom_stm.c", "custom_stm.h",
                 "board_wb55.c", "board_wb55.h"]
COMMON_FILES = ["temperature_app.c", "temperature_app.h", "tsvc.c", "tsvc.h", "tsvc_port.h",
                "temperature_contract.c", "temperature_contract.h", "tmp125.c", "tmp125.h", "board.h"]

EDITS_FILE = HERE / "App" / "integration_edits.json"


def load_edits(path: Path) -> list:
    """(file, anchor, text inserted on the line after the anchor) triples."""
    data = json.loads(path.read_text())
    if not isinstance(data, dict) or not isinstance(data.get("edits"), list):
        raise ValueError("integration document must contain an edits array")
    result = []
    # This utility also runs standalone with the system Python, outside the framework venv.
    for number, entry in enumerate(data["edits"], 1):
        if not isinstance(entry, dict):
            raise ValueError(f"integration entry {number}: expected file, anchor and text")
        missing = [key for key in ("file", "anchor", "text") if key not in entry]
        if missing:
            raise ValueError(f"integration entry {number}: missing required field(s): {', '.join(missing)}")
        if set(entry) != {"file", "anchor", "text"} or any(not isinstance(entry[key], str) or not entry[key].strip() for key in entry):
            raise ValueError(f"integration entry {number}: expected exactly three nonempty strings: file, anchor, text")
        rel, anchor, text = entry["file"], entry["anchor"], entry["text"]
        if Path(rel).is_absolute() or ".." in Path(rel).parts or "\\" in rel or ":" in rel:
            raise ValueError(f"integration entry {number}: file must stay inside the copied SDK project")
        result.append((rel, anchor, text))
    return result


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_head(repo: Path) -> str:
    return subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"],
                                   text=True).strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    vendor = HERE.parent.parent / "vendor"
    if not vendor.is_dir():
        vendor = HERE.parents[1] / "artifacts"
    ap.add_argument("--sdk", type=Path, default=vendor / "STM32CubeWB")
    ap.add_argument("--out", type=Path, default=HERE / "build" / "project")
    ap.add_argument("--allow-other-sdk", action="store_true",
                    help="build from an SDK commit other than the pinned one")
    args = ap.parse_args()

    try:
        edits = load_edits(EDITS_FILE)
        targets = json.loads((HERE / "integration_targets.json").read_text())
        for rel, _, _ in edits:
            if rel not in targets["files"]:
                raise ValueError(f"{rel!r} is an application/unsupported path, not an SDK integration target; "
                                 "use an outer replace edit for application C files")
    except (ValueError, OSError) as exc:
        print(f"ERROR: invalid integration edits: {exc}", file=sys.stderr)
        return 3

    sdk = args.sdk.resolve()
    src = sdk / EXAMPLE
    if not src.is_dir():
        print(f"BLOCKED: {src} not found; run python -m plaimera fetch", file=sys.stderr)
        return 2
    head = git_head(sdk)
    if head != PINNED_COMMIT and not args.allow_other_sdk:
        print(f"BLOCKED: STM32CubeWB is {head}, pinned {PINNED_COMMIT}", file=sys.stderr)
        return 2

    out = args.out.resolve()
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(src, out, ignore=shutil.ignore_patterns("EWARM", "MDK-ARM", "*.ioc"))

    app = out / "STM32_WPAN" / "App"
    record = {"sdk_commit": head, "example": str(EXAMPLE), "replaced": {}, "added": {},
              "edits": []}
    for name in OWN_APP_FILES:
        target = app / name
        entry = {}
        if target.exists():
            entry["template_sha256"] = sha256(target)
        shutil.copy2(HERE / "App" / name, target)
        entry["sha256"] = sha256(target)
        record["replaced" if "template_sha256" in entry else "added"][name] = entry
    common_dst = out / "Temperature_Common"
    common_dst.mkdir()
    for name in COMMON_FILES:
        shutil.copy2(COMMON / name, common_dst / name)
        record["added"][f"Temperature_Common/{name}"] = {"sha256": sha256(common_dst / name)}

    record["added"]["integration_edits.json"] = {"sha256": sha256(EDITS_FILE)}
    for rel, anchor, text in edits:
        path = (out / rel).resolve()
        if not path.is_relative_to(out) or not path.is_file():
            print(f"ERROR: integration file {rel!r} must exist inside the copied SDK project", file=sys.stderr)
            return 3
        body = path.read_text()
        count = body.count(anchor)
        if count != 1:
            print(f"ERROR: anchor {anchor!r} found {count} times in {rel}", file=sys.stderr)
            return 3
        before = sha256(path)
        path.write_text(body.replace(anchor, anchor + "\n" + text, 1))
        record["edits"].append({"file": rel, "anchor": anchor, "inserted": text,
                                "before_sha256": before, "after_sha256": sha256(path)})

    (out / "INTEGRATION.json").write_text(json.dumps(record, indent=2) + "\n")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
