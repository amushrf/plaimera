"""Compare the lightweight C scanner with libclang for a single translation unit.

Run in the build directory with the original compiler arguments, excluding the
compiler, input, -c, dependency generation and output options. No compiler or
build commands are executed. Missing headers are errors, not absent call edges.
"""
import argparse
import json
from pathlib import Path

from plaimera.knowledge import csource


def compare(source, flags):
    from clang.cindex import CursorKind, Diagnostic, Index

    source = Path(source).resolve()
    unit = Index.create().parse(str(source), args=flags)
    errors = [str(d) for d in unit.diagnostics if d.severity >= Diagnostic.Error]
    if errors:
        raise ValueError("\n".join(errors))
    direct, indirect, definitions = set(), [], set()
    for fn in unit.cursor.get_children():
        if fn.kind != CursorKind.FUNCTION_DECL or not fn.is_definition():
            continue
        if not fn.location.file or Path(fn.location.file.name).resolve() != source:
            continue
        definitions.add(fn.spelling)
        for node in fn.walk_preorder():
            if node.kind != CursorKind.CALL_EXPR:
                continue
            target = node.referenced
            if target and target.kind == CursorKind.FUNCTION_DECL:
                direct.add((fn.spelling, target.spelling))
            else:
                indirect.append({"caller": fn.spelling, "line": node.location.line})
    functions = csource.functions(source.read_text())
    names = {f.name for f in functions}
    scanned = {(f.name, call.callee) for f in functions for call in f.calls}
    return {"file": str(source), "directory": str(Path.cwd()), "flags": flags,
            "definitions": {"common": sorted(names & definitions),
                            "scanner_only": sorted(names - definitions),
                            "clang_only": sorted(definitions - names)},
            "calls": {"common": sorted(scanned & direct), "scanner_only": sorted(scanned - direct),
                      "clang_only": sorted(direct - scanned), "indirect": indirect}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("flags", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        report = compare(args.source, args.flags)
    except (ImportError, OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
