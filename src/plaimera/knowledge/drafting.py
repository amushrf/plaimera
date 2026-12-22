"""Draft the API mappings of a new case for an engineer to review.

    used = stack functions the legacy sources call, or implement as callbacks
    candidates = functions and callback members the target headers declare
    for each used function: rank candidates by weighted word overlap of the
        name, parameters and doc comment; keep the best ones with their anchors

The draft is a reading aid. Every entry has status "proposed", the pipeline
refuses proposed bindings, and nothing copies a draft into knowledge.json. The
ranking is lexical and deterministic. It cannot see that one call replaces
several, that a call has no counterpart, or that a target needs extra work with
no legacy source, so mapping types and obligations stay with the engineer.
"""
from __future__ import annotations

import collections
import math
import pathlib
import re

from . import csource
from ..domain.models import Case, thaw

STOP = frozenset("""the a an of to in is are be it this that for and or not if by on with as at from
    int void const char bool uint8 uint16 uint32 uint t u8 u16 u32 uint8_t uint16_t uint32_t struct enum
    static param retval return returns function will must used use can value parameter details brief note""".split())


# Abbreviations common in C headers.
SHORT = {"rd": "read", "wr": "write", "reg": "register", "regs": "register", "init": "initialize",
         "char": "characteristic", "addr": "address", "cb": "callback"}
C_TYPES = {"bool", "int", "char", "void", "short", "long", "float", "double", "unsigned", "signed"}


def words(text: str) -> list:
    found = re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+", text.replace("_", " "))
    found = [SHORT.get(w, w) for w in (x.lower() for x in found)]
    found = [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in found]
    return [w for w in found if len(w) > 1 and w not in STOP]


def declarations(text: str) -> dict:
    """{name: {line, text, comment, callback}} for functions and callback members of a header."""
    lines = text.splitlines()
    names = {n: False for n in csource.declared_functions(text) - C_TYPES}
    names.update({m: True for m in re.findall(r"\(\s*\*\s*(\w+)\s*\)\s*\(", csource.strip(text))})
    out = {}
    for name, callback in names.items():
        pattern = re.compile((r"\(\s*\*\s*" + name + r"\s*\)\s*\(") if callback else (r"\b" + name + r"\s*\("))
        hits = [i for i, l in enumerate(lines) if pattern.search(l) and not l.lstrip().startswith(("*", "/*", "//", "#"))]
        if not hits:
            continue
        i = hits[0]
        end = i
        while end < min(i + 12, len(lines) - 1) and ";" not in lines[end]:
            end += 1
        start = i
        while start > 0 and i - start < 40 and re.match(r"\s*(\*|/\*|//)|.*\*/\s*$", lines[start - 1]):
            start -= 1
        out[name] = {"line": i + 1, "text": lines[i].strip(), "callback": callback,
                     "declaration": " ".join(l.strip() for l in lines[i:end + 1]),
                     "comment": " ".join(lines[start:i])}
    return out


def _bag(name: str, d: dict) -> collections.Counter:
    bag = collections.Counter()
    for source, weight in ((name, 3.0), (d["declaration"], 1.0), (d["comment"], 0.5)):
        for w in set(words(source)):
            bag[w] += weight
    return bag


def _similarity(a: dict, b: dict, idf: dict) -> float:
    dot = sum(v * b[w] * idf[w] ** 2 for w, v in a.items() if w in b)
    norm = math.sqrt(sum((v * idf[w]) ** 2 for w, v in a.items())) * math.sqrt(
        sum((v * idf[w]) ** 2 for w, v in b.items()))
    return dot / norm if norm else 0.0


def legacy_usage(case: Case, api: set) -> dict:
    """Stack functions the legacy sources call or define: {name: [where]}, in source order."""
    used = collections.OrderedDict()
    root = case.legacy_project.root
    for rel in case.spec["legacy"]["sources"]:
        for f in csource.functions((root / rel).read_text(errors="replace")):
            if f.name in api:
                used.setdefault(f.name, []).append({"path": rel, "line": f.line, "role": "implemented callback"})
            for c in f.calls:
                if c.callee in api:
                    used.setdefault(c.callee, []).append(
                        {"path": rel, "line": c.line, "role": "call", "function": f.name,
                         "arguments": len(c.args)})
    return used


def draft(case: Case, keep: int = 5) -> dict:
    platforms = thaw(case.data("knowledge"))["platforms"]
    vendor = case.path("vendor")

    def load(platform: str) -> dict:
        out = {}
        for h in platforms[platform]["api_headers"]:
            text = (vendor / h["repo"] / h["path"]).read_text(errors="replace")
            for name, d in declarations(text).items():
                out.setdefault(name, {**d, "repo": h["repo"], "path": h["path"]})
        return out

    legacy, target = load(case.spec["legacy"]["platform"]), load(case.spec["target"]["platform"])
    bags = {n: _bag(n, d) for n, d in target.items()}
    frequency = collections.Counter(w for b in bags.values() for w in b)
    idf = collections.defaultdict(lambda: math.log(1 + len(bags)))
    idf.update({w: math.log(1 + len(bags) / n) for w, n in frequency.items()})
    anchor = lambda d: {k: d[k] for k in ("repo", "path", "line", "text")}
    rows = []
    for name, sites in legacy_usage(case, set(legacy)).items():
        bag = _bag(name, legacy[name])
        scored = sorted(((round(_similarity(bag, b, idf), 3), n) for n, b in bags.items()), key=lambda x: (-x[0], x[1]))
        rows.append({"legacy": name, "status": "proposed", "used_at": sites, "evidence": anchor(legacy[name]),
                     "candidates": [{"target": n, "score": s, "callback": target[n]["callback"],
                                     "evidence": anchor(target[n])} for s, n in scored[:keep] if s > 0]})
    return {"case": case.id, "status": "proposed", "method": "lexical ranking of declarations; no language model",
            "target_functions_ranked": len(target), "mappings": rows}


def compare(proposal: dict, case: Case) -> dict:
    """How often the reviewed target function is in the draft. Bindings the target
    middleware or template provides have no function to find and are left out."""
    bindings = case.data("knowledge")["bindings"]
    side = {p: [b for b in bindings if b["platform"] == case.spec[p2]["platform"]]
            for p, p2 in (("legacy", "legacy"), ("target", "target"))}
    wanted = {}
    for b in side["legacy"]:
        reviewed = next((t for t in side["target"] if t["concept"] == b["concept"] and not t.get("provided_by")), None)
        for name in b["realization"] if reviewed else ():
            wanted.setdefault(name, set()).update(reviewed["realization"])
    rows = []
    for m in proposal["mappings"]:
        if m["legacy"] in wanted:
            ranks = [i for i, c in enumerate(m["candidates"], 1) if c["target"] in wanted[m["legacy"]]]
            rows.append({"legacy": m["legacy"], "reviewed": sorted(wanted[m["legacy"]]), "rank": min(ranks, default=None)})
    return {"functions": len(rows), "first": sum(r["rank"] == 1 for r in rows),
            "listed": sum(r["rank"] is not None for r in rows), "rows": rows}


def render(proposal: dict, comparison: dict | None = None) -> str:
    lines = [f"# Draft mappings for {proposal['case']}", "",
             "Status: proposed. Review each row and write the accepted ones into knowledge.json yourself.", "",
             "| Legacy function | Used at | Candidates (score) |", "| --- | --- | --- |"]
    for m in proposal["mappings"]:
        where = ", ".join(dict.fromkeys(f"{pathlib.PurePosixPath(s['path']).name}:{s['line']}" for s in m["used_at"]))
        found = ", ".join(f"`{c['target']}` ({c['score']})" for c in m["candidates"]) or "none"
        lines.append(f"| `{m['legacy']}` | {where} | {found} |")
    if comparison:
        lines += ["", f"Against the reviewed bindings: {comparison['first']} of {comparison['functions']} ranked first, "
                      f"{comparison['listed']} of {comparison['functions']} listed."]
    return "\n".join(lines) + "\n"
