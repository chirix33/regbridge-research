"""Validate the reporting-guideline standards data in data/guidelines/.

Usage (from the repository root, no network access needed):

    python -I data/guidelines/validate.py

Checks: required files and fields; ID formats; referential integrity between crosswalk edges,
items and sources; change_type / null rules; crosswalk cardinality; governance rules (hard only
with direct_standard_encoding or mechanical_derivation, author_interpretation only advisory,
nothing promoted beyond candidate by a non-user, expert_validated false); regex compilation;
verbatim presence of quotes taken from XML statements; SHA-256 digests of every snapshot.
Exits 1 on any error. Missing non-redistributable snapshots (kept out of git) are warnings.
"""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
SNAP = ROOT / "snapshots"
PAIRS = {
    "spirit-2013-2025": ("SPIRIT-2013", "SPIRIT-2025", "spirit"),
    "consort-2010-2025": ("CONSORT-2010", "CONSORT-2025", "consort"),
    "prisma-2009-2020": ("PRISMA-2009", "PRISMA-2020", "prisma"),
}
FILES = ["sources.yaml", "items_old.yaml", "items_new.yaml", "crosswalk.yaml", "stale_patterns.yaml"]
CHANGE_TYPES = {"UNCHANGED", "RENUMBERED", "REVISED", "MERGED_INTO", "SPLIT_INTO", "REMOVED", "ADDED"}
ONE_TO_ONE = {"UNCHANGED", "RENUMBERED", "REVISED"}
BASES = {"direct_standard_encoding", "mechanical_derivation", "author_interpretation", "semantic_inference"}
HARD_BASES = {"direct_standard_encoding", "mechanical_derivation"}
MODES = {"hard", "advisory", "semantic_signal", "disabled"}
REVIEW = {"candidate", "source_verified", "author_adjudicated_for_demo", "rejected"}
ITEM_ID = re.compile(r"^(SPIRIT|CONSORT|PRISMA)-(\d{4}):(\d{1,2}[a-f]?)$")


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def err(self, where: str, msg: str) -> None:
        self.errors.append(f"ERROR {where}: {msg}")

    def warn(self, where: str, msg: str) -> None:
        self.warnings.append(f"WARN  {where}: {msg}")


def load(path: Path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


_plain_cache: dict[str, str] = {}


def xml_plain(path: Path) -> str:
    key = str(path)
    if key not in _plain_cache:
        raw = path.read_text(encoding="utf-8")
        t = re.sub(r"<[^>]+>", " ", raw)
        _plain_cache[key] = " ".join(t.replace(" ", " ").replace(" ", " ").split())
    return _plain_cache[key]


def check_evidence(r: Report, where: str, ev, sources: dict, need_quote: bool = False) -> None:
    if not isinstance(ev, dict):
        r.err(where, "evidence must be a mapping")
        return
    sid = ev.get("source_id")
    if sid not in sources:
        r.err(where, f"evidence.source_id {sid!r} not in sources.yaml")
        return
    if not ev.get("locator"):
        r.err(where, "evidence.locator is empty")
    q = ev.get("quote")
    if need_quote and not q:
        r.err(where, "evidence.quote is empty")
    src = sources[sid]
    p = SNAP / src["local_path"]
    if q and p.suffix == ".xml" and p.exists():
        if " ".join(q.split()) not in xml_plain(p):
            r.err(where, f"quote not found verbatim in {src['local_path']}: {q[:80]!r}")


def check_governance(r: Report, where: str, obj: dict) -> None:
    rs = obj.get("review_status")
    if rs not in REVIEW:
        r.err(where, f"review_status {rs!r} not in {sorted(REVIEW)}")
    if rs != "candidate" and not (obj.get("review_event") or {}).get("reviewer"):
        r.err(where, f"review_status {rs} needs a review_event from the user's adjudication_log.yaml")
    if obj.get("expert_validated", False) is not False:
        r.err(where, "expert_validated must be false (no recorded qualified review)")
    if "enforcement_mode" in obj:
        mode, basis = obj.get("enforcement_mode"), obj.get("verification_basis")
        if mode not in MODES:
            r.err(where, f"enforcement_mode {mode!r} invalid")
        if basis not in BASES:
            r.err(where, f"verification_basis {basis!r} invalid")
        if mode == "hard" and basis not in HARD_BASES:
            r.err(where, f"hard enforcement requires direct_standard_encoding or mechanical_derivation, got {basis}")
        if basis == "author_interpretation" and mode not in ("advisory", "disabled"):
            r.err(where, "author_interpretation must be advisory (or disabled)")
        if basis == "semantic_inference" and mode not in ("semantic_signal", "disabled"):
            r.err(where, "semantic_inference must be semantic_signal (or disabled)")


def validate_pair(r: Report, pair_id: str) -> dict:
    old_v, new_v, short = PAIRS[pair_id]
    d = ROOT / pair_id
    stats: dict = {"pair": pair_id}
    missing = [f for f in FILES if not (d / f).exists()]
    for f in missing:
        r.err(pair_id, f"missing {f}")
    if missing:
        return stats

    # sources
    src_doc = load(d / "sources.yaml")
    if src_doc.get("pair_id") != pair_id:
        r.err(f"{pair_id}/sources.yaml", "pair_id mismatch")
    sources = {}
    for s in src_doc.get("sources", []):
        w = f"{pair_id}/sources.yaml:{s.get('id')}"
        for k in ("id", "title", "issuer", "version", "url", "retrieved_at", "local_path", "sha256", "license", "bindingness", "review_status"):
            if not s.get(k):
                r.err(w, f"missing field {k}")
        if s.get("id") in sources:
            r.err(w, "duplicate source id")
        sources[s.get("id")] = s
        check_governance(r, w, s)
        if not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", str(s.get("retrieved_at", ""))):
            r.err(w, "retrieved_at must be a UTC timestamp like 2026-12-06T23:52:00Z")
        p = SNAP / str(s.get("local_path", ""))
        try:
            p.resolve().relative_to(SNAP.resolve())
        except ValueError:
            r.err(w, "local_path escapes snapshots/")
            continue
        if not p.exists():
            if s.get("redistributable", True):
                r.err(w, f"snapshot missing: {s.get('local_path')}")
            else:
                r.warn(w, f"non-redistributable snapshot not present locally (expected outside git): {s.get('local_path')}")
        elif sha256(p) != s.get("sha256"):
            r.err(w, f"SHA-256 mismatch for {s.get('local_path')}")

    # items
    items = {}
    for fname, ver in (("items_old.yaml", old_v), ("items_new.yaml", new_v)):
        doc = load(d / fname)
        if doc.get("version") != ver:
            r.err(f"{pair_id}/{fname}", f"version should be {ver}, got {doc.get('version')}")
        seen = set()
        for it in doc.get("items", []):
            w = f"{pair_id}/{fname}:{it.get('id')}"
            m = ITEM_ID.match(str(it.get("id", "")))
            if not m or f"{m.group(1)}-{m.group(2)}" != ver:
                r.err(w, f"id must look like {ver}:<number>")
            elif m.group(3) != str(it.get("number")):
                r.err(w, "number does not match id")
            if it.get("id") in seen:
                r.err(w, "duplicate item id")
            seen.add(it.get("id"))
            if not it.get("text") or not it.get("section"):
                r.err(w, "text and section are required")
            if not isinstance(it.get("aliases", []), list):
                r.err(w, "aliases must be a list")
            check_evidence(r, w, it.get("evidence"), sources)
            check_governance(r, w, it)
            items[it.get("id")] = (fname, it)
        stats[fname] = len(seen)
    old_ids = {k for k, (f, _) in items.items() if f == "items_old.yaml"}
    new_ids = {k for k, (f, _) in items.items() if f == "items_new.yaml"}

    # crosswalk
    xw = load(d / "crosswalk.yaml")
    if xw.get("pair_id") != pair_id:
        r.err(f"{pair_id}/crosswalk.yaml", "pair_id mismatch")
    edges = xw.get("edges", [])
    ids = set()
    out_edges: dict[str, list[dict]] = {}
    in_edges: dict[str, list[dict]] = {}
    counts: dict[str, int] = {}
    advisory = []
    for e in edges:
        w = f"{pair_id}/crosswalk.yaml:{e.get('id')}"
        if not re.match(rf"^xw-{short}-\d{{4}}$", str(e.get("id", ""))):
            r.err(w, f"edge id must look like xw-{short}-0001")
        if e.get("id") in ids:
            r.err(w, "duplicate edge id")
        ids.add(e.get("id"))
        ct, o, n = e.get("change_type"), e.get("old_item"), e.get("new_item")
        if ct not in CHANGE_TYPES:
            r.err(w, f"change_type {ct!r} invalid")
        if ct == "ADDED" and not (o is None and n):
            r.err(w, "ADDED requires old_item null and new_item set")
        elif ct == "REMOVED" and not (n is None and o):
            r.err(w, "REMOVED requires new_item null and old_item set")
        elif ct not in ("ADDED", "REMOVED") and not (o and n):
            r.err(w, f"{ct} requires both old_item and new_item")
        if o is not None and o not in old_ids:
            r.err(w, f"old_item {o} not in items_old.yaml")
        if n is not None and n not in new_ids:
            r.err(w, f"new_item {n} not in items_new.yaml")
        if ct == "UNCHANGED" and o and n and o.split(":")[1] != n.split(":")[1]:
            r.err(w, "UNCHANGED requires the same item number (use RENUMBERED)")
        check_evidence(r, w, e.get("evidence"), sources, need_quote=True)
        for k, sev in enumerate(e.get("supporting_evidence", []) or []):
            check_evidence(r, f"{w}.supporting_evidence[{k}]", sev, sources)
        check_governance(r, w, e)
        if e.get("enforcement_mode") != "hard" and not e.get("note"):
            r.err(w, "non-hard edges must explain why in note")
        if o:
            out_edges.setdefault(o, []).append(e)
        if n:
            in_edges.setdefault(n, []).append(e)
        counts[ct] = counts.get(ct, 0) + 1
        if e.get("enforcement_mode") != "hard":
            advisory.append(e.get("id"))

    # coverage and cardinality
    for o in sorted(old_ids - set(out_edges)):
        r.err(pair_id, f"old item {o} has no crosswalk edge")
    for n in sorted(new_ids - set(in_edges)):
        r.err(pair_id, f"new item {n} has no crosswalk edge")
    for o, es in out_edges.items():
        firm = [e for e in es if not e.get("conflict_group")]
        types = {e["change_type"] for e in firm}
        if any(e.get("conflict_group") and e.get("enforcement_mode") == "hard" for e in es):
            r.err(pair_id, f"{o}: edges in a conflict_group must not be hard")
        if len(firm) > 1 and types != {"SPLIT_INTO"}:
            r.err(pair_id, f"{o}: several non-conflict edges must all be SPLIT_INTO, got {sorted(types)}")
        if len(firm) == 1 and types == {"SPLIT_INTO"}:
            r.err(pair_id, f"{o}: a single SPLIT_INTO edge is not a split")
    for n, es in in_edges.items():
        types = [e["change_type"] for e in es]
        if "ADDED" in types and len(es) > 1:
            r.err(pair_id, f"{n}: ADDED item must have no other incoming edge")
        if any(t in ONE_TO_ONE for t in types) and len([e for e in es if not e.get("conflict_group")]) > 1:
            r.err(pair_id, f"{n}: a 1:1 edge ({types}) cannot share its target with other edges")
        if "MERGED_INTO" in types and len(es) < 2:
            r.err(pair_id, f"{n}: MERGED_INTO target has a single source")
    stats["edges"] = len(edges)
    stats["by_change_type"] = dict(sorted(counts.items()))
    stats["advisory_edges"] = advisory

    # stale patterns
    sp = load(d / "stale_patterns.yaml")
    pids = set()
    for pt in sp.get("patterns", []):
        w = f"{pair_id}/stale_patterns.yaml:{pt.get('id')}"
        for k in ("id", "regex", "description", "evidence", "enforcement_mode", "review_status"):
            if not pt.get(k):
                r.err(w, f"missing field {k}")
        if pt.get("id") in pids:
            r.err(w, "duplicate pattern id")
        pids.add(pt.get("id"))
        try:
            re.compile(pt.get("regex", ""), re.IGNORECASE if "IGNORECASE" in (pt.get("flags") or "") else 0)
        except re.error as ex:
            r.err(w, f"regex does not compile: {ex}")
        check_evidence(r, w, pt.get("evidence"), sources)
        for k, sev in enumerate(pt.get("supporting_evidence", []) or []):
            check_evidence(r, f"{w}.supporting_evidence[{k}]", sev, sources)
        check_governance(r, w, pt)
    stats["stale_patterns"] = len(pids)
    stats["_old_ids"], stats["_new_ids"] = old_ids, new_ids
    return stats


def check_label_map(r: Report, all_stats: list[dict]) -> None:
    p = ROOT / "scctm_label_map.yaml"
    if not p.exists():
        r.err("scctm_label_map.yaml", "missing")
        return
    doc = load(p)
    known = set()
    for s in all_stats:
        known |= s.get("_old_ids", set())
    labels = doc.get("labels", [])
    for row in labels:
        for k in ("spirit_2013", "consort_2010"):
            v = row.get(k)
            if v is not None and v not in known:
                r.err("scctm_label_map.yaml", f"{row.get('label')}: {k} {v} is not a known item")
    if len(labels) != 83:
        r.warn("scctm_label_map.yaml", f"expected 83 corpus labels, found {len(labels)}")


def self_test(r: Report) -> None:
    """Spot-check the hard stale patterns against tiny inline examples (no corpus text)."""
    cases = {
        "spirit-2013-2025": [("This protocol follows the SPIRIT 2013 checklist.", True), ("Reported per SPIRIT 2025.", False)],
        "consort-2010-2025": [("See the CONSORT 2010 flow diagram (Fig 1).", True), ("using the CONSORT 2010 extension for cluster trials", False)],
        "prisma-2009-2020": [("reported according to PRISMA 2009 guidelines", True), ("following PRISMA 2020", False)],
    }
    for pair_id, examples in cases.items():
        pats = {p["id"]: p for p in load(ROOT / pair_id / "stale_patterns.yaml")["patterns"]}
        pid = next(k for k in pats if k.endswith("-version-name"))
        rx = re.compile(pats[pid]["regex"], re.IGNORECASE)
        for text, expected in examples:
            if bool(rx.search(text)) != expected:
                r.err(f"{pair_id}/stale_patterns.yaml:{pid}", f"self-test failed on {text!r} (expected match={expected})")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    r = Report()
    all_stats = [validate_pair(r, p) for p in PAIRS]
    check_label_map(r, all_stats)
    if not r.errors:
        self_test(r)
    for s in all_stats:
        if "edges" in s:
            print(f"{s['pair']}: {s['items_old.yaml']} old items, {s['items_new.yaml']} new items, "
                  f"{s['edges']} edges {s['by_change_type']}, {s['stale_patterns']} stale patterns, "
                  f"advisory edges: {', '.join(s['advisory_edges']) or 'none'}")
    for w in r.warnings:
        print(w)
    for e in r.errors:
        print(e)
    print(f"{'FAIL' if r.errors else 'OK'}: {len(r.errors)} errors, {len(r.warnings)} warnings")
    return 1 if r.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
