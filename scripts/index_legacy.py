"""Build independent source-only Plaimera graphs for the STM32 examples."""
import argparse
import hashlib
import json
from pathlib import Path

from plaimera.knowledge.a05_graph_builder import GraphBuilder
from plaimera.knowledge.graph import Provenance, TypedGraph
from plaimera.knowledge.passages import passages

ROOT = Path(__file__).resolve().parents[1]


def build(manifest):
    folder = manifest.parent
    spec = json.loads(manifest.read_text())
    case = folder.parent
    if case.name != spec["case"]:
        raise ValueError("case and example disagree")
    inputs = [manifest, folder / spec["source"], case.parent / "f407.c"]
    inputs.extend((folder / d).resolve() for d in spec["documents"])
    paths = [p.relative_to(ROOT).as_posix() for p in inputs]
    hashes = {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in zip(paths, inputs)}
    digest = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    graph = TypedGraph(digest)
    GraphBuilder().parse_sources(graph, ROOT, paths[1:3], "legacy")
    if not graph.has("sym:legacy:" + spec["entry"]):
        raise ValueError("missing application entry")
    for path in paths[3:]:
        for i, (where, body) in enumerate(passages((ROOT / path).read_text(encoding="utf-8")), 1):
            graph.add(f"doc:{path}#{i}", "DocSpan", body, Provenance(path, where, "passage"),
                      path=path, line=None)
    return graph


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "runs" / "legacy-index")
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    for path in sorted((ROOT / "cases/legacy").glob("case*/keil/example.json")):
        result = build(path)
        destination = out / (path.parent.parent.name + ".json")
        result.to_json(destination)
        print(destination.name, result.stats())
