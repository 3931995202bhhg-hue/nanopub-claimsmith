"""Self-test: prove the build is deterministic, verifiable and contract-shaped.

Run this before you trust a result.  It re-derives everything from the source and
checks the claims the skill makes about itself:

  1. determinism   two builds produce the same payload (timestamps excluded)
  2. id stability  nanopub/assertion ids do not change between runs
  3. evidence      every span is an exact substring at its recorded offsets
  4. contract      result.json carries the fields the platform requires
  5. uniqueness    no duplicate assertion ids

Exit code 0 only if all of them hold.  Any failure prints the exact span that
broke, so the repair is mechanical rather than a hunt.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nano.common import canonical_json, read_json
from nano.source import build_source
from nano.build import compile_result

REQUIRED_TOP = ("case_id", "status", "nanopublications", "sources", "verification",
                "uncertainty", "limits", "run")
REQUIRED_ASSERTION = ("assertion_id", "text", "claim_type", "subject", "relation",
                      "object", "polarity", "conditions")
REQUIRED_EVIDENCE = ("quote", "page", "page_char_start", "page_char_end", "verified")
VOLATILE = ("created_at",)


def strip_volatile(obj):
    if isinstance(obj, dict):
        return {k: strip_volatile(v) for k, v in obj.items() if k not in VOLATILE}
    if isinstance(obj, list):
        return [strip_volatile(v) for v in obj]
    return obj


def check(result: dict, source: dict, paper: dict) -> list[str]:
    fails: list[str] = []

    for k in REQUIRED_TOP:
        if k not in result:
            fails.append(f"result.json missing top-level field {k!r}")

    pages = {p["page"]: p["text"] for p in source["pages"]}
    seen_ids = set()
    for p in result.get("nanopublications", []):
        a = p.get("assertion") or {}
        for k in REQUIRED_ASSERTION:
            if k not in a:
                fails.append(f"{a.get('assertion_id', '?')}: assertion missing {k!r}")
        if a.get("assertion_id") in seen_ids:
            fails.append(f"duplicate assertion_id {a.get('assertion_id')}")
        seen_ids.add(a.get("assertion_id"))
        for ev in (p.get("provenance") or {}).get("evidence", []):
            for k in REQUIRED_EVIDENCE:
                if k not in ev:
                    fails.append(f"{a.get('assertion_id', '?')}: evidence missing {k!r}")
            text = pages.get(ev.get("page"))
            if text is None:
                fails.append(f"{a.get('assertion_id')}: evidence cites unknown page {ev.get('page')}")
                continue
            s, e = ev.get("page_char_start"), ev.get("page_char_end")
            if text[s:e] != ev.get("quote"):
                fails.append(
                    f"{a.get('assertion_id')}: span p{ev.get('page')}[{s}:{e}] does not reproduce the quote "
                    f"(stored={ev.get('quote', '')[:60]!r} actual={text[s:e][:60]!r})"
                )
            if ev.get("verified") is not True:
                fails.append(f"{a.get('assertion_id')}: evidence not marked verified")

    # provenance must be resolvable
    for p in result.get("nanopublications", []):
        pv = (p.get("provenance") or {}).get("paper") or {}
        for k in ("title", "authors", "year"):
            if not pv.get(k):
                fails.append(f"provenance missing {k}")
        if not pv.get("identifiers") and not pv.get("venue"):
            fails.append("provenance has neither identifiers nor venue — not resolvable")

    # measured coverage must match recomputed coverage
    cov = (result.get("verification") or {}).get("coverage") or {}
    nps = result.get("nanopublications") or []
    if cov.get("n_assertions") != len(nps):
        fails.append(f"coverage.n_assertions={cov.get('n_assertions')} but {len(nps)} nanopubs present")
    with_ev = sum(1 for p in nps if (p.get("provenance") or {}).get("evidence"))
    if cov.get("n_with_verified_evidence") != with_ev:
        fails.append(f"coverage.n_with_verified_evidence={cov.get('n_with_verified_evidence')} != {with_ev}")
    return fails


def main(claims_path: str, out_dir: str) -> int:
    out = Path(out_dir)
    data = read_json(claims_path)
    claims = data.get("claims") or data
    paper = data.get("paper") or {}

    src = read_json(out / "source.json") if (out / "source.json").exists() else None
    if src is None:
        print("no source.json next to result; pass a built directory", file=sys.stderr)
        return 2

    stored = read_json(out / "result.json")
    case_id = stored.get("case_id") or "selftest"
    import shutil

    scratch = out.parent / "_selftest"
    if scratch.exists():
        shutil.rmtree(scratch)
    r1 = compile_result(case_id, {"question": None}, src, claims, paper, scratch / "t1")
    r2 = compile_result(case_id, {"question": None}, src, claims, paper, scratch / "t2")
    fails = check(r1, src, paper)

    if canonical_json(strip_volatile(r1)) != canonical_json(strip_volatile(r2)):
        fails.append("build is not deterministic: two runs differed after stripping timestamps")
    ids1 = [p["nanopub_id"] for p in r1["nanopublications"]]
    ids2 = [p["nanopub_id"] for p in r2["nanopublications"]]
    if ids1 != ids2:
        fails.append("nanopub ids are not stable across runs")

    real = read_json(out / "result.json")
    # Compare the scientific payload only: case_id/task/run legitimately differ
    # between a self-test invocation and the case that was actually built.
    payload_keys = ("nanopublications", "sources", "verification", "uncertainty", "limits")
    proj = lambda r: canonical_json(strip_volatile({k: r.get(k) for k in payload_keys}))
    if proj(real) != proj(r1):
        fails.append("result.json on disk does not match a fresh rebuild (stale artifact?)")
    print(f"determinism : {'OK' if not any('determin' in f for f in fails) else 'FAIL'}")
    print(f"id stability: {'OK' if ids1 == ids2 else 'FAIL'}")
    print(f"evidence    : {'OK' if not any('span' in f or 'evidence' in f for f in fails) else 'FAIL'}")
    print(f"assertions  : {len(r1['nanopublications'])}")
    print(f"status      : {r1['status']}")
    if fails:
        print(f"\n{len(fails)} FAILURE(S):")
        for f in fails:
            print(f"  - {f}")
        return 1
    print("\nALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "."))
