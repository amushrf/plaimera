"""Index selected completed archives with hashes for the manifest and outcome."""

import argparse
import json
from pathlib import Path

from plaimera.domain.models import sha256_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, default=Path("runs.index.json"))
    args = parser.parse_args()
    index = json.loads(args.out.read_text()) if args.out.is_file() else {"schema_version": 1, "runs": []}
    entries = {entry["id"]: entry for entry in index["runs"]}
    for directory in args.archives:
        manifest = directory / "manifest.json"
        outcome = directory / "outcome.json"
        if not manifest.is_file() or not outcome.is_file():
            parser.error(f"incomplete archive: {directory}")
        entry = {
            "id": directory.name,
            "archive": directory.as_posix(),
            "manifest_sha256": sha256_file(manifest),
            "outcome_sha256": sha256_file(outcome),
        }
        if directory.name in entries and entries[directory.name] != entry:
            parser.error(f"archive id already indexed with different files or location: {directory.name}")
        entries[directory.name] = entry
    index["runs"] = [entries[key] for key in sorted(entries)]
    args.out.write_text(json.dumps(index, indent=2) + "\n")


if __name__ == "__main__":
    main()
