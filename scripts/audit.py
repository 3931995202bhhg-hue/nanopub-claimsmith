"""Score a result.json on the properties this task is graded on — mechanically.

Purpose: make the skill-vs-baseline comparison falsifiable. The same script scores any
result file, whatever produced it, so "the skill is better" is a measurement rather than
an assertion. Run it on a baseline output and on a skill output and diff the rows.

Dimensions (weighted, 0-100):
    atomicity     25   share of assertions that pass every error-level atomicity lint
    evidence      25   share bound to a span that reproduces at its recorded offsets
    provenance    15   share with title+authors+year+identifier/venue
    schema        15   result.json conforms to templates/result.schema.json
    granularity   10   assertions per 1000 words of source (proxy for paragraph-dumping)
    ids            10   share of distinct, well-formed content-addressed ids

Usage:
    python scripts/audit.py output/result.json [--source output/source.json] [--json audit.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nano.assertion import lint_claim, load_vocab
from validate_schema import validate as schema_validate

W = {"atomicity": 25, "evidence": 25, "provenance": 15, "schema": 15, "granularity": 10, "ids": 10}


def _pct(n: int, d: int) -> float:
    return round(n / d, 4) if d else 0.0


def audit(result: dict, source: dict | None = None) -> dict:
    nps = result.get("nanopublications") or []
    vocab = load_vocab()
    pages = {p["page"]: p["text"] for p in (source or {}).get("pages", [])}

    atomic_ok = 0
    for p in nps:
        a = p.get("assertion") or {}
        claim = {
            "cid": p.get("pubinfo", {}).get("claim_cid") or "?",
            "text": a.get("text"), "claim_type": a.get("claim_type"),
            "subject": a.get("subject"), "relation": a.get("relation"),
            "object": a.get("object"), "polarity": a.get("polarity"),
            "conditions": a.get("conditions") or [], "quantities": a.get("quantities") or [],
            "hedge": a.get("hedge"),
        }
        if not any(x["level"] == "error" for x in lint_claim(claim, vocab)):
            atomic_ok += 1

    bound = 0
    for p in nps:
        evs = (p.get("provenance") or {}).get("evidence") or []
        if not evs:
            continue
        good = True
        for ev in evs:
            t = pages.get(ev.get("page"))
            if t is None:
                good = False
                continue
            if t[ev.get("page_char_start", 0):ev.get("page_char_end", 0)] != ev.get("quote"):
                good = False
        bound += int(good)

    prov_ok = 0
    for p in nps:
        pv = (p.get("provenance") or {}).get("paper") or {}
        if (pv.get("title") and pv.get("authors") and pv.get("year")
                and (pv.get("identifiers") or pv.get("venue"))):
            prov_ok += 1

    ids = [(p.get("nanopub_id"), (p.get("assertion") or {}).get("assertion_id")) for p in nps]
    well_formed = sum(
        1 for nid, aid in ids
        if isinstance(nid, str) and nid.startswith("nanopub:sha256:")
        and isinstance(aid, str) and aid.startswith("assertion:sha256:")
    )
    distinct = len({i for pair in ids for i in pair if i})

    schema_errs: list[str] = []
    try:
        schema = json.loads((Path(__file__).resolve().parents[1] / "templates" / "result.schema.json")
                            .read_text(encoding="utf-8"))
        schema_errs = schema_validate(result, schema)
    except Exception as e:
        schema_errs = [f"schema unavailable: {e}"]

    n_words = (source or {}).get("n_chars", 0) / 6.0 or 0.0
    per_1k = (len(nps) / n_words * 1000) if n_words else 0.0

    rows = {
        "atomicity": _pct(atomic_ok, len(nps)),
        "evidence": _pct(bound, len(nps)),
        "provenance": _pct(prov_ok, len(nps)),
        "schema": 0.0 if schema_errs else 1.0,
        # 1.0 at >=3 assertions/1000 words (a normal density for a claim-level
        # extraction); below that the output is summarising rather than decomposing.
        "granularity": min(1.0, round(per_1k / 3.0, 4)),
        "ids": _pct(min(well_formed, distinct), len(nps)),
    }
    score = round(sum(rows[k] * W[k] for k in W), 1)
    return {
        "assertions": len(nps),
        "per_1000_words": round(per_1k, 2),
        "dimensions": rows,
        "weights": W,
        "score": score,
        "schema_errors": schema_errs[:20],
        "status": result.get("status"),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("result")
    ap.add_argument("--source", default=None, help="source.json next to the result (default: sibling)")
    ap.add_argument("--json", default=None)
    a = ap.parse_args()

    result = json.loads(Path(a.result).read_text(encoding="utf-8"))
    src_path = Path(a.source) if a.source else Path(a.result).parent / "source.json"
    source = json.loads(src_path.read_text(encoding="utf-8")) if src_path.exists() else None

    rep = audit(result, source)
    print(f"{'dimension':14s} {'score':>7s}  weight")
    for k in W:
        print(f"{k:14s} {rep['dimensions'][k]:>7.3f}  {W[k]:>5}")
    print("-" * 32)
    print(f"{'TOTAL':14s} {rep['score']:>7.1f}  /100")
    print(f"assertions={rep['assertions']}  per_1000_words={rep['per_1000_words']}  "
          f"status={rep['status']}")
    if rep["schema_errors"]:
        print(f"schema errors: {len(rep['schema_errors'])} (see --json)")
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
        print(f"-> {a.json}")
    return 0 if rep["score"] >= 90 else 1


if __name__ == "__main__":
    sys.exit(main())
