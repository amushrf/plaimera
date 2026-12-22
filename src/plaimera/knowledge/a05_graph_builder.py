"""A5: knowledge graph construction (GraphBuilder.build_graph).

    graph = TypedGraph(manifest)
    for source in manifest.sources:   facts from the C scanner (functions, calls)
    for document in manifest.documents: cited DocSpans, each anchor re-read
    feature model, mapping taxonomy, reviewed mappings and obligations
    resolve_proven_entities(); require(no_unresolved_critical_ambiguities)

Here the reviewed facts come from knowledge.json. Every doc anchor in it names
a pinned file, a line and the text that must be on that line; the builder
re-reads each one and blocks on a mismatch, so a wrong line number or an SDK
update cannot slip a stale citation into a prompt. Layout claims (the field
order of an event structure) are checked against the struct definition in the
header. Entity merges use identity only: a symbol is (side, name), so the
legacy and target function of the same name stay two nodes, related through bindings.
Documents a case marks for indexing add their passages as further DocSpans, each
with its page or line range. Extracting facts from prose with a model is not
implemented.
"""
from __future__ import annotations

import pathlib
from typing import Iterable

from . import csource
from .graph import Provenance, TypedGraph
from .passages import passages
from ..domain.models import Case, require, thaw

# Calls the scanner sees that are not functions of the project: the C library and
# compiler helpers. A case adds its SDK's prefixes as external_prefixes.
EXTERNAL_PREFIXES = ("__", "memcpy", "memset", "memcmp", "strlen", "strncpy", "snprintf", "printf")


def _doc_id(d: dict) -> str:
    return f"doc:{d['repo']}:{d['path']}:{d['line']}"


def _doc_text(lines: list, line: int) -> str:
    """The anchor line, the comment block above it and the declaration below."""
    i = line - 1
    start = i
    while start > 0 and i - start < 25:
        prev = lines[start - 1].strip()
        if prev.startswith(("*", "/*", "//")) or prev.endswith("*/"):
            start -= 1
        else:
            break
    end = i
    while end < len(lines) - 1 and end - i < 14 and not any(t in lines[end] for t in (";", "{")):
        end += 1
    return "\n".join(l.rstrip() for l in lines[start:end + 1])


class GraphBuilder:
    def __init__(self) -> None:
        self.file_cache: dict = {}
        self.external: tuple = EXTERNAL_PREFIXES

    # ---- helpers ------------------------------------------------------------------
    def _read(self, path: pathlib.Path) -> str:
        key = str(path)
        if key not in self.file_cache:
            require(path.is_file(), f"pinned input missing: {path}")
            self.file_cache[key] = path.read_text(errors="replace")
        return self.file_cache[key]

    def _doc(self, g: TypedGraph, case: Case, d: dict) -> str:
        """Add one verified DocSpan; block when the anchor text is not on its line."""
        node_id = _doc_id(d)
        if g.has(node_id):
            return node_id
        path = case.path("vendor") / d["repo"] / d["path"]
        text = self._read(path)
        lines = text.splitlines()
        require(1 <= d["line"] <= len(lines), f"anchor {node_id}: file has {len(lines)} lines")
        require(d["text"] in lines[d["line"] - 1],
                f"anchor {node_id} expects {d['text']!r}, line reads {lines[d['line'] - 1].strip()!r}")
        g.add(node_id, "DocSpan", _doc_text(lines, d["line"]),
              Provenance(f"{d['repo']}/{d['path']}", f"L{d['line']}", "anchor-check"),
              repo=d["repo"], path=d["path"], line=d["line"])
        return node_id

    def _symbols(self, g: TypedGraph, text: str, artifact: str, side: str,
                 revision: str = None, template: bool = False) -> list:
        out = []
        src_lines = text.splitlines()
        for fn in csource.functions(text):
            body = "\n".join(src_lines[fn.line - 1:fn.end_line])
            node_id = f"sym:{side}:{fn.name}" + (f"@{revision}" if revision else "")
            g.add(node_id, "Symbol", body[:1800],
                  Provenance(artifact, f"L{fn.line}-L{fn.end_line}", "csource", revision),
                  revision=revision, name=fn.name, side=side, file=artifact, line=fn.line,
                  static=fn.static, template=template,
                  calls=[c.callee for c in fn.calls])
            out.append((node_id, fn))
        return out

    def parse_sources(self, g: TypedGraph, root: pathlib.Path, files: Iterable[str], side: str,
                      revision: str = None, artifact_prefix: str = "", template: bool = False,
                      link_revision: str = None) -> None:
        """link_revision: also resolve calls to symbols of that revision (the
        template calls into the application files of the current base)."""
        defined = []
        for rel in files:
            path = root / rel
            defined += self._symbols(g, self._read(path) if not revision else path.read_text(),
                                     artifact_prefix + rel, side, revision, template)
        for node_id, fn in defined:
            for c in fn.calls:
                candidates = [f"sym:{side}:{c.callee}@{r}" for r in (revision, link_revision) if r]
                candidates.append(f"sym:{side}:{c.callee}")
                callee = next((x for x in candidates if g.has(x)), None)
                if callee is not None:
                    g.link(node_id, callee, "CALLS", f"{fn.name}:L{c.line}", revision)
                elif not c.callee.startswith(self.external) and not c.callee.isupper():
                    g.unresolved.append({"side": side, "caller": fn.name, "callee": c.callee,
                                         "line": c.line, "revision": revision})

    # ---- A5 ---------------------------------------------------------------------------
    def build_graph(self, case: Case) -> TypedGraph:
        g = TypedGraph(case.manifest.hash)
        # plain copies: the graph is deep-copied by A1 and A14, the case data is frozen
        knowledge = thaw(case.data("knowledge"))
        self.external = EXTERNAL_PREFIXES + tuple(knowledge.get("external_prefixes", ()))
        g.taxonomy = thaw(case.data("taxonomy"))
        g.feature_model = thaw(case.data("feature_model"))
        spec = thaw(case.spec)

        # API declarations of each platform (identity evidence for realizations)
        api = {}
        for platform, p in knowledge["platforms"].items():
            names = set()
            for h in p["api_headers"]:
                path = case.path("vendor") / h["repo"] / h["path"]
                for name in csource.declared_functions(self._read(path)):
                    names.add(name)
                    node_id = f"sym:{p['side']}:{name}"
                    g.add(node_id, "Symbol", f"{name} declared in {h['path']}",
                          Provenance(f"{h['repo']}/{h['path']}", name, "csource"),
                          name=name, side=p["side"], api=True, platform=platform)
            api[platform] = names

        # sources: legacy tree, target base (seed overlay), template
        legacy = case.legacy_project
        self.parse_sources(g, legacy.root, spec["legacy"]["sources"], "LEGACY",
                           artifact_prefix="firmware/")
        target = case.target_project
        self.parse_sources(g, target.root, spec["target"]["sources"], "TARGET",
                           revision=target.revision, artifact_prefix="firmware/")
        g.history.append(target.revision)
        tf = knowledge.get("template_facts", {})
        if tf:
            tpl_root = case.path("vendor") / tf["repo"] / tf["root"]
            self.parse_sources(g, tpl_root, tf["sources"], "TARGET",
                               artifact_prefix=f"{tf['repo']}/{tf['root']}", template=True,
                               link_revision=target.revision)

        # feature model
        for name, f in g.feature_model["features"].items():
            g.add(f"feature:{name}", "Feature", f"feature {name}" +
                  (f" ({f.get('kind')}, group {f.get('group')})" if f.get("kind") else ""),
                  Provenance("feature_model.json", name, "load"), name=name, **f)

        # requirements of the frozen contract
        contract = thaw(case.data("contract"))
        for r in contract["requirements"]:
            g.add(f"requirement:{r['id']}", "Requirement", r["text"],
                  Provenance(spec["contract"], r["id"], "load"), concepts=list(r["concepts"]))

        # concepts, bindings, mappings
        for c in knowledge["concepts"]:
            cid = f"concept:{c['id']}"
            g.add(cid, "Concept", f"{c['id']}: {c['name']}. Observables: {', '.join(c['observables'])}.",
                  Provenance("knowledge.json", c["id"], "review"), concept=c["id"], **c)
            for feat in c["features"]:
                require(g.has(f"feature:{feat}"), f"concept {c['id']} names unknown feature {feat}")
                g.link(f"feature:{feat}", cid, "ENABLES", "knowledge.json")
            for r in contract["requirements"]:
                if c["id"] in r["concepts"]:
                    g.link(cid, f"requirement:{r['id']}", "REQUIRES", "contract.json")
            mid = f"mapping:{c['id']}"
            g.add(mid, "Mapping", f"{c['id']} maps by {c['mapping_type']}",
                  Provenance("knowledge.json", c["id"], "review"), concept=c["id"],
                  type=c["mapping_type"])
            g.link(mid, cid, "MAPS", "knowledge.json")
        for b in knowledge["bindings"]:
            require(b.get("status") != "proposed", f"binding {b['platform']}:{b['concept']} is a draft; review it first")
            bid = f"binding:{b['platform']}:{b['concept']}"
            cid = f"concept:{b['concept']}"
            require(g.has(cid), f"binding {bid} names unknown concept")
            side = knowledge["platforms"][b["platform"]]["side"]
            g.add(bid, "Binding", f"{b['platform']} realizes {b['concept']} with "
                  f"{', '.join(b['realization'])}: {b.get('text', '')}"
                  + (f" Conditions: {'; '.join(b['conditions'])}." if b.get("conditions") else "")
                  + (f" Field order: {', '.join(b['layout'])}." if b.get("layout") else ""),
                  Provenance("knowledge.json", bid, "review"), side=side,
                  **{k: v for k, v in b.items() if k != "text"})
            g.link(cid, bid, "BINDS", "knowledge.json")
            for d in b.get("docs", []):
                g.link(bid, self._doc(g, case, d), "DOCUMENTED_IN", "knowledge.json")
            if b.get("layout"):
                d = b["docs"][0]
                fields = csource.struct_fields(
                    self._read(case.path("vendor") / d["repo"] / d["path"]), d["line"])
                require(fields == list(b["layout"]),
                        f"{bid}: layout {b['layout']} but the header declares {fields}")
            for name in list(b["realization"]) + [s["symbol"] for s in b.get("sources", [])]:
                for sym in (f"sym:{side}:{name}", f"sym:{side}:{name}@{target.revision}"):
                    if g.has(sym):
                        g.link(sym, cid, "REALIZES", bid)
        for o in knowledge["obligations"]:
            oid = f"obligation:{o['id']}"
            g.add(oid, "Obligation", f"{o['id']} ({o['platform']}): {o['requirement']}",
                  Provenance("knowledge.json", o["id"], "review"), **o)
            for d in o["docs"]:
                g.link(oid, self._doc(g, case, d), "DOCUMENTED_IN", "knowledge.json")
        for rule in g.feature_model.get("obligation_rules", []):
            for ob in rule["triggers"]:
                require(g.has(f"obligation:{ob}"), f"feature rule triggers unknown obligation {ob}")
                g.link(f"feature:{rule['feature']}", f"obligation:{ob}", "TRIGGERS", "feature_model.json")
        for root in tf.get("isr_roots", ()):
            if root.get("doc"):
                self._doc(g, case, root["doc"])

        for entry in case.manifest.entries:
            if entry["kind"] in ("indexed_document", "board_reference"):
                base = "root" if entry["kind"] == "board_reference" else "vendor"
                text = self._read(case.path(base) / entry["path"])
                for n, (where, body) in enumerate(passages(text), 1):
                    g.add(f"doc:{entry['path']}#{n}", "DocSpan", body,
                          Provenance(entry["path"], where, "passage"), path=entry["path"], line=None)

        self.resolve_proven_entities(g)
        self.require_no_critical_ambiguities(g, knowledge, api)
        return g

    @staticmethod
    def resolve_proven_entities(g: TypedGraph) -> None:
        """Symbols are keyed by (side, name): a header declaration and its
        definition on the same side are one node (already merged by id). Same
        names on different sides stay distinct and are only RELATED."""
        by_name: dict = {}
        for n in g.nodes("Symbol"):
            if n.revision is None:
                by_name.setdefault(n.attrs["name"], set()).add(n.id)
        for name, ids in by_name.items():
            if len(ids) == 2 and {i.split(":")[1] for i in ids} == {"LEGACY", "TARGET"}:
                a, b = sorted(ids)
                g.link(a, b, "RELATED", "same name, different stack: not merged")

    @staticmethod
    def require_no_critical_ambiguities(g: TypedGraph, knowledge: dict, api: dict) -> None:
        problems = []
        for b in knowledge["bindings"]:
            if b.get("provided_by") in ("template", "middleware"):
                continue
            side = knowledge["platforms"][b["platform"]]["side"]
            defined = {n.attrs["name"] for n in g.nodes("Symbol") if n.attrs.get("side") == side}
            for real in b["realization"]:
                known = (real in api[b["platform"]] or real in defined
                         or any(real in g.get(_doc_id(d)).text for d in b.get("docs", [])))
                if not known:
                    problems.append(f"binding {b['platform']}:{b['concept']} realization {real} "
                                    "is not declared, defined or documented in the pinned inputs")
        require(not problems, "; ".join(problems))
