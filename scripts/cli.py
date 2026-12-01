"""nanopub-claimsmith CLI.

Agent-facing commands, in the order the SKILL.md workflow uses them:

  source     PDF -> canonical, offset-addressable text (run once)
  sentences  list candidate sentences for a page, with offsets
  find       locate the exact verbatim span for a phrase/number you want to cite
  check      lint claims without building anything (fast repair loop)
  build      bind evidence, assign ids, write result.json + jsonld + csv + validation
  figures    render overview/coverage/anchor figures
  run        end-to-end: source + build + figures from a case directory
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

if __package__ in (None, ""):  # allow `python scripts/cli.py`
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nano.assertion import lint_claims, load_vocab
from nano.build import compile_result, validate_provenance
from nano.common import quote_for_match, read_json, write_json
from nano.source import NoTextLayer, build_source
from nano.verify import EvidenceError, _best_windows, bind

SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(])")


def cmd_source(a):
    try:
        src = build_source(a.pdf, a.label)
    except NoTextLayer as e:
        print(f"STATUS=unable\n{e}", file=sys.stderr)
        return 3
    write_json(a.out, src)
    print(f"OK pages={src['n_pages']} chars={src['n_chars']} backend={src['extractor']} -> {a.out}")
    for w in src["warnings"]:
        print(f"  warn: {w}")
    return 0


def cmd_sentences(a):
    src = read_json(a.source)
    page = next(p for p in src["pages"] if p["page"] == a.page)
    parts = SENT_SPLIT.split(page["text"])
    cur = 0
    n = 0
    for s in parts:
        s2 = s.strip()
        if not s2:
            continue
        start = page["text"].find(s2, cur)
        if start < 0:
            continue
        cur = start + len(s2)
        if a.grep and not re.search(a.grep, s2, re.I):
            continue
        n += 1
        print(f"[{n:03d}] p{a.page} {start}-{start + len(s2)} :: {s2[:400]}")
        if a.limit and n >= a.limit:
            break
    print(f"# {n} sentence(s) shown (page has {len(page['text'])} chars)", file=sys.stderr)
    return 0


def cmd_find(a):
    src = read_json(a.source)
    q = quote_for_match(a.query)
    hits = 0
    for p in src["pages"]:
        if a.page and p["page"] != a.page:
            continue
        for w in _best_windows(p["text"], q, k=a.k):
            if w["score"] < a.min_score:
                continue
            start = w["start"]
            # widen to sentence boundaries so the returned quote is self-contained
            lo = max(p["text"].rfind(". ", 0, start) + 2, 0)
            hi = p["text"].find(". ", w["end"])
            hi = (hi + 1) if hi >= 0 else min(w["end"] + 80, len(p["text"]))
            snippet = p["text"][lo:hi].strip()
            hits += 1
            print(f"--- score={w['score']:.3f} page={p['page']} span={lo}-{hi} len={len(snippet)}")
            print(snippet)
            if hits >= a.k:
                return 0
    print(f"# no candidate above min_score={a.min_score}", file=sys.stderr)
    return 1


def _load_claims(a):
    data = read_json(a.claims)
    if isinstance(data, list):
        data = {"claims": data}
    paper = {**(a.paper_meta and read_json(a.paper_meta) or {}), **(data.get("paper") or {})}
    return data, paper, data.get("claims") or []


def _lint_report(claims, paper):
    vocab = load_vocab()
    lint = lint_claims(claims, vocab)
    prov = validate_provenance(paper) if paper else []
    errs = lint["counts"]["error"] + sum(1 for p in prov if p["level"] == "error")
    for cid, ps in lint["per_claim"].items():
        for p in ps:
            print(f"{p['level'].upper():7s} {p['code']} [{cid}] {p['field']}: {p['message']}"
                  + (f"\n        hint: {p['hint']}" if p.get("hint") else ""))
    for p in prov:
        print(f"{p['level'].upper():7s} {p['code']} [paper] {p['field']}: {p['message']}")
    print(f"# {lint['n_claims']} claims, {lint['counts']['error']} error(s), "
          f"{lint['counts']['warning']} warning(s)")
    return errs


def cmd_check(a):
    _, paper, claims = _load_claims(a)
    return 1 if _lint_report(claims, paper) else 0


def cmd_build(a):
    data, claims_paper, claims = _load_claims(a)
    src = read_json(a.source)
    case = read_json(a.case) if a.case else {}
    # case.json is authoritative for what the platform knows about the paper; the
    # claims file may legitimately omit fields, and a cached claims file must never
    # be able to leave provenance empty when the case supplies it.
    case_paper = {k: v for k, v in (case.get("paper") or {}).items() if v}
    paper = {**case_paper, **{k: v for k, v in claims_paper.items() if v}}
    case_id = a.case_id or case.get("case_id") or case.get("id") or "unknown-case"
    contract = case.get("output_contract") or case.get("contract") or {}
    task = dict(data.get("task") or {})
    task.setdefault("answers", [])
    if not task.get("question"):
        # the case is authoritative for what was asked; task.md is the fallback
        q = case.get("question") or case.get("task") or case.get("prompt")
        if not q and a.task_md and Path(a.task_md).exists():
            txt = Path(a.task_md).read_text(encoding="utf-8", errors="replace").strip()
            q = txt if 0 < len(txt) <= 800 else None
        task["question"] = q
    status_override = None
    if not claims:
        status_override = {"status": "unable", "reasons": ["no claims could be authored from this material"]}
    res = compile_result(case_id, task, src, claims, paper, a.out,
                         contract_fields=contract, extra_status=status_override)
    v = res["verification"]
    print(f"STATUS={res['status']} assertions={v['coverage']['n_assertions']} "
          f"errors={v['counts']['errors']} warnings={v['counts']['warnings']}")
    for p in v["problems"]:
        if p["level"] == "error":
            print(f"  ERROR {p.get('code')} {p.get('claim', '')} {p['message'][:300]}")
    print(f"-> {Path(a.out) / 'result.json'}")
    # Exit 0 even for partial/unable: the honest outcome is *in* result.json, and a
    # non-zero code makes an automated runner treat a usable artefact as a crash.
    return 0


def cmd_figures(a):
    from nano.viz import anchor_pages, fig_coverage, fig_overview

    res = read_json(a.result)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    made = [fig_overview(res, out / "overview.png"), fig_coverage(res, out / "coverage.png")]
    if a.pdf and Path(a.pdf).exists():
        made += [p for p in anchor_pages(a.pdf, res, out) if p.exists()]
    for m in made:
        print(f"figure: {m}")
    return 0


def cmd_autoclaim(a):
    from nano.autoclaim import as_claims_document

    src = read_json(a.source)
    paper = {"title": a.title, "authors": a.authors.split(",") if a.authors else [],
             "year": a.year, "venue": a.venue, "identifiers": {"arxiv": a.arxiv} if a.arxiv else {}}
    paper = {k: v for k, v in paper.items() if v not in (None, "", [])}
    doc = as_claims_document(src, paper, max_claims=a.max)
    write_json(a.out, doc)
    print(f"auto-proposed {len(doc['claims'])} claim(s) -> {a.out}")
    if len(doc["claims"]) < 3:
        print("WARNING: very few result-bearing sentences found; the document may be "
              "argumentative or the extraction may be poor — author claims by hand.",
              file=sys.stderr)
    return 0


def cmd_run(a):
    inp, out = Path(a.input), Path(a.out)
    pdf = Path(a.pdf) if a.pdf else next(iter(sorted(inp.glob("*.pdf"))), None)
    case = {}
    if (inp / "case.json").exists():
        try:
            case = read_json(inp / "case.json")
        except Exception:
            case = {}
    case_id = a.case_id or case.get("case_id") or case.get("id") or inp.name
    material_text = None
    if not pdf:
        skip = {"task.md", "readme.md", "case.json"}
        for cand in sorted(inp.glob("*")):
            if cand.suffix.lower() in (".txt", ".md") and cand.name.lower() not in skip:
                material_text = cand
                break
    if not pdf and not material_text:
        write_json(out / "result.json", {
            "case_id": case_id, "skill": {"name": "nanopub-claimsmith", "version": "1.0.0"},
            "status": "unable", "status_reasons": [f"no PDF or text material found under {inp}"],
            "nanopublications": [], "sources": [], "verification": {}, "uncertainty": [],
            "limits": ["input material could not be located"], "run": {}})
        print("STATUS=unable (no material)", file=sys.stderr)
        return 0
    src_path = out / "source.json"
    if pdf:
        rc = cmd_source(argparse.Namespace(pdf=str(pdf), label=pdf.name, out=str(src_path)))
        if rc != 0:
            write_json(out / "result.json", {
                "case_id": case_id, "skill": {"name": "nanopub-claimsmith", "version": "1.0.0"},
                "status": "unable",
                "status_reasons": ["no text layer obtainable from the supplied material (no OCR available)"],
                "nanopublications": [], "sources": [], "verification": {},
                "uncertainty": [], "limits": ["material unreadable without OCR; no content was invented"],
                "run": {}})
            print("STATUS=unable (no text layer)", file=sys.stderr)
            return 0
    else:
        from nano.source import build_source_text

        write_json(src_path, build_source_text(material_text))
        print(f"OK text material={material_text.name} -> {src_path}")
    claims_path = Path(a.claims) if a.claims else out / "claims.json"
    if not claims_path.exists():
        # Fallback: never leave an unreadable case without an artefact.
        paper_meta = case.get("paper") or {}
        ns = argparse.Namespace(
            source=str(src_path), out=str(claims_path), max=a.max_auto,
            title=paper_meta.get("title"), authors=",".join(paper_meta.get("authors") or []),
            year=paper_meta.get("year"), venue=paper_meta.get("venue"),
            arxiv=(paper_meta.get("identifiers") or {}).get("arxiv"))
        print(f"# {claims_path} not found: falling back to auto-proposed claims", file=sys.stderr)
        cmd_autoclaim(ns)
    ns = argparse.Namespace(source=str(src_path), claims=str(claims_path), case=str(inp / "case.json"),
                            case_id=case_id, out=str(out), paper_meta=None,
                            task_md=str(inp / "task.md"))
    cmd_build(ns)
    cmd_figures(argparse.Namespace(result=str(out / "result.json"), out=str(out / "figures"), pdf=str(pdf)))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="nanopub-claimsmith", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("source", help="PDF -> canonical page text")
    s.add_argument("--pdf", required=True); s.add_argument("--out", required=True)
    s.add_argument("--label"); s.set_defaults(fn=cmd_source)

    s = sub.add_parser("sentences", help="candidate sentences on a page")
    s.add_argument("--source", required=True); s.add_argument("--page", type=int, required=True)
    s.add_argument("--grep"); s.add_argument("--limit", type=int, default=40)
    s.set_defaults(fn=cmd_sentences)

    s = sub.add_parser("find", help="exact verbatim span for a phrase")
    s.add_argument("--source", required=True); s.add_argument("--query", required=True)
    s.add_argument("--page", type=int); s.add_argument("--k", type=int, default=3)
    s.add_argument("--min-score", type=float, default=0.55)
    s.set_defaults(fn=cmd_find)

    s = sub.add_parser("check", help="lint claims")
    s.add_argument("--claims", required=True); s.add_argument("--paper-meta")
    s.set_defaults(fn=cmd_check)

    s = sub.add_parser("build", help="bind evidence + write result bundle")
    s.add_argument("--source", required=True); s.add_argument("--claims", required=True)
    s.add_argument("--out", required=True); s.add_argument("--case")
    s.add_argument("--case-id"); s.add_argument("--task-md"); s.add_argument("--paper-meta")
    s.set_defaults(fn=cmd_build)

    s = sub.add_parser("figures", help="render figures")
    s.add_argument("--result", required=True); s.add_argument("--out", required=True)
    s.add_argument("--pdf"); s.set_defaults(fn=cmd_figures)

    s = sub.add_parser("run", help="end-to-end from an input directory")
    s.add_argument("--input", required=True); s.add_argument("--out", required=True)
    s.add_argument("--pdf"); s.add_argument("--claims"); s.add_argument("--case-id")
    s.add_argument("--max-auto", type=int, default=12)
    s.set_defaults(fn=cmd_run)

    s = sub.add_parser("autoclaim", help="conservative automatic candidate extraction")
    s.add_argument("--source", required=True); s.add_argument("--out", required=True)
    s.add_argument("--max", type=int, default=12)
    s.add_argument("--title"); s.add_argument("--authors"); s.add_argument("--year", type=int)
    s.add_argument("--venue"); s.add_argument("--arxiv")
    s.set_defaults(fn=cmd_autoclaim)

    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
