"""Split a document of the case into passages the graph can cite."""
from __future__ import annotations

import re


def passages(text: str, limit: int = 1500) -> list:
    """(location, text) pairs. Pages follow the "[page N]" markers of an extracted
    PDF; other text is located by line. Paragraphs stay whole unless one exceeds the limit."""
    out, page, start, held = [], None, 1, []

    def close(end: int) -> None:
        body = "\n".join(held).strip()
        if body:
            where = f"page {page}, lines {start}-{end}" if page else f"L{start}-L{end}"
            out.append((where, body))
        held.clear()

    for number, line in enumerate(text.splitlines(), 1):
        marker = re.fullmatch(r"\[page (\d+)\]", line.strip())
        size = sum(len(l) + 1 for l in held)
        if marker or size + len(line) > limit or (not line.strip() and size > limit // 2):
            close(number - 1)
            start = number + (1 if marker or not line.strip() else 0)
            if marker:
                page = int(marker.group(1))
                continue
            if not line.strip():
                continue
        held.append(line[:limit])
    close(len(text.splitlines()))
    return out
