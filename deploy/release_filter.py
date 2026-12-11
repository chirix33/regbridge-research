"""Keep only publicly redistributable text in a deployment image (run at image build time).

The public demo may serve only documents whose licence allows redistribution
(``source.redistributable_text: true``; data/rg-corpus/README.md, AGENTS.md section 3). A git
checkout already holds only those, but a build from a working folder can also contain rebuilt
non-redistributable articles, unfiltered predictions and run logs. This filter removes them from
the image copy, so every build source gives the same public content. It never touches the
repository itself: it is only called on the image's copy under ``/app``.

Usage: ``python -I release_filter.py <root>`` where ``<root>`` holds data/ and results/.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path


def redistributable_ids(documents: Path) -> set[str]:
    keep: set[str] = set()
    for path in sorted(documents.glob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            path.unlink()
            continue
        source = doc.get("source") if isinstance(doc, dict) else None
        if isinstance(source, dict) and source.get("redistributable_text") is True:
            keep.add(str(doc.get("doc_id") or path.stem))
        else:
            path.unlink()
    return keep


def filter_predictions(path: Path, keep: set[str]) -> tuple[int, int]:
    kept_lines: list[str] = []
    dropped = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            doc_id = json.loads(line).get("doc_id")
        except (ValueError, AttributeError):
            dropped += 1
            continue
        if doc_id in keep:
            kept_lines.append(line)
        else:
            dropped += 1
    path.write_text("".join(f"{line}\n" for line in kept_lines), encoding="utf-8")
    return len(kept_lines), dropped


def main(root: Path) -> None:
    corpus = root / "data" / "rg-corpus"
    keep = redistributable_ids(corpus / "documents")
    if not keep:
        raise SystemExit("release_filter: no redistributable documents found; refusing to build")
    # Raw downloads and annotation packets are never served.
    for name in ("_cache", "annotation"):
        shutil.rmtree(corpus / name, ignore_errors=True)
    kept = dropped = 0
    results = root / "results"
    for log in results.rglob("run_log.jsonl"):
        log.unlink()
    for predictions in results.rglob("predictions.jsonl"):
        k, d = filter_predictions(predictions, keep)
        kept, dropped = kept + k, dropped + d
    print(
        f"release_filter: {len(keep)} redistributable documents; "
        f"predictions kept {kept}, dropped {dropped}"
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: release_filter.py <root>")
    main(Path(sys.argv[1]).resolve())
