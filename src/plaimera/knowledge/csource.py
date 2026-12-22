"""A small C scanner: function definitions, call sites, callback arguments,
declarations and struct field order.

The implementation pseudocode builds the graph with tree-sitter and a clang
call graph from the compilation database. This module is the standard-library
stand-in: it handles the conventional C of the case (no K&R definitions, no
function bodies created by macros). Its limits are reported as unresolved
calls rather than guessed.
"""
from __future__ import annotations

import dataclasses
import re
from typing import Optional

KEYWORDS = {"if", "for", "while", "switch", "return", "sizeof", "do", "else", "case",
            "defined", "__attribute__", "_Static_assert", "typeof", "__typeof__", "alignof"}
IDENT = re.compile(r"[A-Za-z_]\w*")
CALL = re.compile(r"\b([A-Za-z_]\w*)\s*\(")


@dataclasses.dataclass(frozen=True)
class CallSite:
    callee: str
    args: tuple
    line: int
    end_line: int = 0


@dataclasses.dataclass(frozen=True)
class Function:
    name: str
    line: int
    end_line: int
    static: bool
    params: str
    calls: tuple            # CallSite, in order


def strip(text: str, preprocessor: bool = True) -> str:
    """Blank out comments, string and character literals and preprocessor
    lines (unless preprocessor=False). The result has the same length and newlines as the input, so
    offsets and line numbers carry over."""
    out = []
    i, n = 0, len(text)
    line_start = True
    while i < n:
        c = text[i]
        if line_start and c in " \t":
            out.append(c)
            i += 1
            continue
        if preprocessor and line_start and c == "#":
            # preprocessor directive, with backslash continuations: blanked, so
            # offsets and line numbers in the result match the input
            while i < n and text[i] != "\n":
                if text[i] == "\\" and i + 1 < n and text[i + 1] == "\n":
                    out.append(" \n")
                    i += 2
                    continue
                out.append(" ")
                i += 1
            continue
        line_start = False
        if text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
            continue
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append("".join("\n" if ch == "\n" else " " for ch in text[i:j]))
            i = j
            continue
        if c in "\"'":
            j = i + 1
            while j < n and text[j] != c:
                j += 2 if text[j] == "\\" else 1
            out.append(c + " " * max(0, min(j, n) - i - 1) + (c if j < n else ""))
            i = j + 1
            continue
        if c == "\n":
            line_start = True
        out.append(c)
        i += 1
    return "".join(out)


def _match(text: str, i: int, open_c: str, close_c: str) -> int:
    depth = 0
    for j in range(i, len(text)):
        if text[j] == open_c:
            depth += 1
        elif text[j] == close_c:
            depth -= 1
            if depth == 0:
                return j
    return -1


def _match_back(text: str, i: int, open_c: str, close_c: str) -> int:
    depth = 0
    for j in range(i, -1, -1):
        if text[j] == close_c:
            depth += 1
        elif text[j] == open_c:
            depth -= 1
            if depth == 0:
                return j
    return -1


def split_args(s: str) -> tuple:
    args, depth, cur = [], 0, []
    for ch in s:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            args.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    tail = "".join(cur).strip()
    if tail or args:
        args.append(tail)
    return tuple(a for a in args)


def calls_in(body: str, first_line: int) -> tuple:
    out = []
    for m in CALL.finditer(body):
        name = m.group(1)
        if name in KEYWORDS:
            continue
        open_i = body.index("(", m.end() - 1)
        close_i = _match(body, open_i, "(", ")")
        if close_i < 0:
            continue
        line = first_line + body.count("\n", 0, m.start())
        end_line = first_line + body.count("\n", 0, close_i)
        out.append(CallSite(name, split_args(body[open_i + 1:close_i]), line, end_line))
    for m in re.finditer(r"\(\s*\*\s*([A-Za-z_]\w*)\s*\)\s*\(",body):
        line=first_line+body.count("\n",0,m.start())
        out.append(CallSite("<indirect:"+m.group(1)+">",(),line,line))
    return tuple(out)


def functions(text: str) -> list:
    """Top-level function definitions of one C file."""
    s = strip(text)
    out = []
    depth = 0
    i = 0
    while i < len(s):
        c = s[i]
        if c == "{":
            if depth == 0:
                k = i - 1
                while k >= 0 and s[k].isspace():
                    k -= 1
                if k >= 0 and s[k] == ")":
                    open_p = _match_back(s, k, "(", ")")
                    m = re.search(r"([A-Za-z_]\w*)\s*$", s[:open_p]) if open_p > 0 else None
                    if m and m.group(1) not in KEYWORDS:
                        end = _match(s, i, "{", "}")
                        if end < 0:
                            break
                        head_start = s.rfind(";", 0, m.start())
                        head_start = max(head_start, s.rfind("}", 0, m.start())) + 1
                        head = s[head_start:m.start()]
                        line = s.count("\n", 0, m.start()) + 1
                        body = s[i:end + 1]
                        first_line = s.count("\n", 0, i) + 1
                        out.append(Function(
                            name=m.group(1), line=line, end_line=s.count("\n", 0, end) + 1,
                            static=bool(re.search(r"\bstatic\b", head)),
                            params=" ".join(s[open_p + 1:k].split()),
                            calls=calls_in(body, first_line)))
                        i = end + 1
                        continue
            depth += 1
        elif c == "}":
            depth -= 1
        i += 1
    return out


def declared_functions(text: str) -> set:
    """Names declared (or defined) as functions at top level, for API headers."""
    s = strip(text)
    names = set()
    for m in re.finditer(r"\b([A-Za-z_]\w*)\s*\(", s):
        name = m.group(1)
        if name in KEYWORDS:
            continue
        before = s[:m.start()].rstrip()
        # a declaration starts after ';', '}' or the start of the file and has a type before
        prev = before[-1:] if before else ""
        if prev and (prev.isalnum() or prev in "_*"):
            line_start = max(before.rfind(";"), before.rfind("}"), before.rfind("{"))
            head = before[line_start + 1:]
            if "=" not in head and "(" not in head and IDENT.search(head):
                names.add(name)
    return names


def struct_fields(text: str, end_line: int) -> Optional[list]:
    """Field names, in order, of the struct whose closing '}' is on end_line."""
    s = strip(text)
    lines = s.split("\n")
    if end_line < 1 or end_line > len(lines):
        return None
    offset = sum(len(l) + 1 for l in lines[:end_line - 1])
    close = s.find("}", offset)
    if close < 0:
        return None
    open_ = _match_back(s, close, "{", "}")
    if open_ < 0:
        return None
    fields = []
    for decl in s[open_ + 1:close].split(";"):
        decl = " ".join(decl.split())
        if not decl:
            continue
        m = re.search(r"([A-Za-z_]\w*)\s*(\[[^\]]*\])?\s*$", decl)
        if m:
            fields.append(m.group(1))
    return fields


def tokens(text: str) -> list:
    """Identifier, number and punctuation tokens of C text (comments removed)."""
    return re.findall(r"[A-Za-z_]\w*|\d\w*|\S", strip(text))


def is_rename(old: str, new: str) -> bool:
    """True when new is old with identifiers consistently renamed (a bijection)
    and nothing else changed."""
    a, b = tokens(old), tokens(new)
    if len(a) != len(b) or a == b:
        return False
    fwd, back = {}, {}
    for x, y in zip(a, b):
        ident = IDENT.fullmatch(x) and IDENT.fullmatch(y)
        if x != y and not ident:
            return False
        if ident and (fwd.setdefault(x, y) != y or back.setdefault(y, x) != x):
            return False
    return True


def enclosing_declaration(text: str, start: int) -> Optional[str]:
    """Name declared by the top-level statement or #define containing offset start."""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", start)
    line = text[line_start:line_end if line_end >= 0 else len(text)]
    m = re.match(r"\s*#\s*define\s+([A-Za-z_]\w*)", line)
    if m:
        return m.group(1)
    s = strip(text)
    prev = max(s.rfind(";", 0, start), s.rfind("}", 0, start))
    stmt = s[prev + 1:start]
    m = re.search(r"([A-Za-z_]\w*)\s*(\[[^\]]*\])?\s*=\s*\{?\s*$", stmt) or \
        re.search(r"([A-Za-z_]\w*)\s*(\[[^\]]*\])?\s*=", stmt)
    return m.group(1) if m else None
