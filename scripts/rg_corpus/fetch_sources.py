"""Download (once) every external input W2 needs into data/rg-corpus/_cache/ and record digests.

Network is used only here. Every other script in scripts/rg_corpus/ reads the cache and is offline.

  python scripts/rg_corpus/fetch_sources.py            # fetch what is missing
  python scripts/rg_corpus/fetch_sources.py --only scctm|prisma-ai|prisma-text|licences

Pinned inputs
- SPIRIT-CONSORT-TM: github.com/ScienceNLP-Lab/RCT-Transparency @ SCCTM_COMMIT (data CC BY 4.0, code MIT)
- PRISMA-AI-Share:   github.com/youkiti/PRISMA-AI-Share @ PAI_COMMIT (code MIT; annotations CC BY-SA 4.0
  per Zenodo 10.5281/zenodo.17547700, whose files are access-restricted, so the public share repo is used)
- PRISMA review full texts: Europe PMC fullTextXML for open-access PMC copies (licence recorded per review)
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CACHE, http_get, now_utc, read_json, sha256_file, write_json  # noqa: E402

SCCTM_REPO = "https://github.com/ScienceNLP-Lab/RCT-Transparency.git"
SCCTM_COMMIT = "152ca898647e396b4b63798f71cb1fc0ecbb3959"
PAI_REPO = "https://github.com/youkiti/PRISMA-AI-Share.git"
PAI_COMMIT = "ba62ca8e41afa0d27733a4e37c6f39782187fac7"
PAI_FILES = [
    "results/license_filter/enriched/suda2025_merged_with_cc.json",
    "results/license_filter/enriched/tsuge2025_merged_with_cc.json",
    "checklists/canonical/PRISMA_2020_checklist.json",
    "checklists/canonical/PRISMA_2020_abstract_checklist.json",
    "LICENSE",
    "CITATION.cff",
]
MANIFEST = CACHE / "fetch_manifest.json"


def _git(args: list[str], cwd: Path | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def _sparse_clone(repo: str, commit: str, dest: Path, paths: list[str]) -> None:
    if (dest / ".git").exists():
        head = _git(["rev-parse", "HEAD"], cwd=dest).strip()
        if head == commit:
            return
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not (dest / ".git").exists():
        _git(["clone", "-q", "--filter=blob:none", "--no-checkout", repo, str(dest)])
    _git(["sparse-checkout", "set", "--no-cone", *paths], cwd=dest)
    _git(["-c", "advice.detachedHead=false", "checkout", "-q", commit], cwd=dest)


def fetch_scctm(manifest: dict) -> None:
    dest = CACHE / "scctm"
    _sparse_clone(SCCTM_REPO, SCCTM_COMMIT, dest, ["/SPIRIT-CONSORT-TM/data/", "/SPIRIT-CONSORT-TM/src_sentence_level/mapping.csv", "/SPIRIT-CONSORT-TM/README.md", "/LICENSE"])
    base = dest / "SPIRIT-CONSORT-TM"
    files = {
        p: sha256_file(base / p)
        for p in ["data/articles.csv", "data/sentences.csv", "src_sentence_level/mapping.csv"]
    }
    manifest["scctm"] = {
        "dataset": "SPIRIT-CONSORT-TM",
        "repo": SCCTM_REPO,
        "commit": SCCTM_COMMIT,
        "paper": "Jiang et al., Sci Data 12:355 (2025), PMC11871027, doi:10.1038/s41597-025-04629-1",
        "osf": "https://osf.io/8rg4h/",
        "license_data": "CC-BY-4.0",
        "license_code": "MIT",
        "files_sha256": files,
        "retrieved_at": manifest.get("scctm", {}).get("retrieved_at") or now_utc(),
    }


def fetch_prisma_ai(manifest: dict) -> None:
    dest = CACHE / "prisma-ai-share"
    _sparse_clone(PAI_REPO, PAI_COMMIT, dest, [f"/{p}" for p in PAI_FILES])
    manifest["prisma_ai"] = {
        "dataset": "PRISMA-AI",
        "repo": PAI_REPO,
        "commit": PAI_COMMIT,
        "zenodo": "https://doi.org/10.5281/zenodo.17547700 (files access-restricted on 2026-12-06)",
        "paper": "Kataoka et al., arXiv:2511.16707; Int J Med Inform doi:10.1016/j.ijmedinf.2026.106561",
        "license_annotations": "CC-BY-SA-4.0",
        "license_code": "MIT",
        "files_sha256": {p: sha256_file(dest / p) for p in PAI_FILES},
        "retrieved_at": manifest.get("prisma_ai", {}).get("retrieved_at") or now_utc(),
    }


def _prisma_entries() -> list[dict]:
    base = CACHE / "prisma-ai-share" / "results" / "license_filter" / "enriched"
    out = []
    for name in ("suda2025_merged_with_cc.json", "tsuge2025_merged_with_cc.json"):
        out.extend(read_json(base / name))
    return out


def _idconv(dois: list[str]) -> dict[str, str]:
    """DOI -> PMCID through the NCBI ID converter (no personal data sent)."""
    found: dict[str, str] = {}
    for i in range(0, len(dois), 150):
        chunk = dois[i : i + 150]
        q = urllib.parse.urlencode({"ids": ",".join(chunk), "format": "json", "tool": "regbridge-corpus"})
        data = json.loads(http_get(f"https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/?{q}"))
        for rec in data.get("records", []):
            if rec.get("pmcid") and rec.get("doi"):
                found[rec["doi"].lower()] = rec["pmcid"]
        time.sleep(0.5)
    return found


def _epmc_meta(pmcids: list[str]) -> dict[str, dict]:
    """Europe PMC core metadata (licence, OA flag, pub year) for a list of PMCIDs."""
    out: dict[str, dict] = {}
    for i in range(0, len(pmcids), 40):
        chunk = pmcids[i : i + 40]
        query = " OR ".join(f"PMCID:{p}" for p in chunk)
        q = urllib.parse.urlencode({"query": query, "format": "json", "resultType": "core", "pageSize": 100})
        data = json.loads(http_get(f"https://www.ebi.ac.uk/europepmc/webservices/rest/search?{q}"))
        for r in data.get("resultList", {}).get("result", []):
            if r.get("pmcid"):
                out[r["pmcid"]] = {
                    "license": r.get("license"),
                    "isOpenAccess": r.get("isOpenAccess"),
                    "inEPMC": r.get("inEPMC"),
                    "pubYear": r.get("pubYear"),
                    "firstPublicationDate": r.get("firstPublicationDate"),
                    "doi": r.get("doi"),
                }
        time.sleep(0.3)
    return out


def fetch_prisma_text(manifest: dict) -> None:
    entries = [e for e in _prisma_entries() if e["metadata"].get("creative_commons_license")]
    dois = sorted({e["metadata"]["doi"].lower() for e in entries if e["metadata"].get("doi")})
    idmap = _idconv(dois)
    meta = _epmc_meta(sorted(set(idmap.values())))
    xml_dir = CACHE / "prisma-pmc"
    xml_dir.mkdir(parents=True, exist_ok=True)
    texts: dict[str, dict] = {}
    for doi in dois:
        pmcid = idmap.get(doi)
        rec: dict = {"doi": doi, "pmcid": pmcid, "epmc": meta.get(pmcid) if pmcid else None}
        if pmcid:
            path = xml_dir / f"{pmcid}.xml"
            if not path.exists():
                try:
                    data = http_get(f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML")
                    if b"<body" in data:
                        path.write_bytes(data)
                    else:
                        rec["error"] = "no <body> in fullTextXML"
                except urllib.error.HTTPError as exc:
                    rec["error"] = f"HTTP {exc.code}"
                time.sleep(0.3)
            if path.exists():
                rec["xml_path"] = path.relative_to(CACHE).as_posix()
                rec["sha256"] = sha256_file(path)
        texts[doi] = rec
    manifest["prisma_text"] = {
        "source": "Europe PMC REST fullTextXML (PMC open-access copies)",
        "retrieved_at": now_utc(),
        "n_cc_entries": len(entries),
        "n_with_pmcid": sum(1 for r in texts.values() if r["pmcid"]),
        "n_with_fulltext": sum(1 for r in texts.values() if r.get("xml_path")),
        "records": texts,
    }


def fetch_scctm_licences(manifest: dict) -> None:
    import csv

    path = CACHE / "scctm" / "SPIRIT-CONSORT-TM" / "data" / "articles.csv"
    with path.open(encoding="utf-8") as fh:
        pmcids = sorted({r["PMCID"] for r in csv.DictReader(fh)})
    meta = _epmc_meta(pmcids)
    manifest["scctm_article_licences"] = {
        "source": "Europe PMC REST search (resultType=core)",
        "retrieved_at": now_utc(),
        "records": {p: meta.get(p) for p in pmcids},
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["scctm", "prisma-ai", "prisma-text", "licences"])
    args = ap.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    gi = CACHE / ".gitignore"
    if not gi.exists():
        gi.write_text("# raw downloads; re-create with scripts/rg_corpus/fetch_sources.py\n*\n!.gitignore\n!fetch_manifest.json\n")
    manifest = read_json(MANIFEST) if MANIFEST.exists() else {}
    steps = {
        "scctm": fetch_scctm,
        "prisma-ai": fetch_prisma_ai,
        "prisma-text": fetch_prisma_text,
        "licences": fetch_scctm_licences,
    }
    for name, fn in steps.items():
        if args.only and args.only != name:
            continue
        print(f"[fetch] {name} ...", flush=True)
        fn(manifest)
        write_json(MANIFEST, manifest)
    print(f"[fetch] manifest -> {MANIFEST}")


if __name__ == "__main__":
    main()
