"""Deterministic rule-based sentence splitter for PRISMA review paragraphs (SCCTM ships its own sentences)."""

from __future__ import annotations

import re

_ABBREV = {
    "e.g", "i.e", "et al", "etc", "vs", "fig", "figs", "no", "nos", "ref", "refs", "approx", "ca", "cf",
    "dr", "mr", "mrs", "ms", "prof", "st", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept",
    "oct", "nov", "dec", "vol", "eq", "al", "suppl", "resp", "min", "max", "sd", "n.b",
}
_BOUNDARY = re.compile(r"(?<=[.!?])[\"')\]]*\s+(?=[\"'(\[]?[A-Z0-9])")


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    out: list[str] = []
    start = 0
    for m in _BOUNDARY.finditer(text):
        cand = text[start : m.start()].strip()
        last = re.search(r"([A-Za-z.]+)\.?[\"')\]]*$", cand)
        tok = (last.group(1).lower().rstrip(".") if last else "")
        if tok in _ABBREV or (len(tok) == 1 and tok.isalpha()):
            continue  # abbreviation or single initial: not a boundary
        if len(cand) < 3:
            continue
        out.append(cand)
        start = m.end()
    tail = text[start:].strip()
    if tail:
        out.append(tail)
    return out
