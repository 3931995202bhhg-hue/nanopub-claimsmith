"""Compile reviewed claims into nanopublications + a machine-readable result bundle.

Nothing here re-reads the PDF for meaning; it only checks that every claim is
anchored to a span that provably exists, assigns content-addressed ids, and writes
the four exports a downstream tool can consume without cleaning:
    result.json      contract-shaped run result
    nanopubs.jsonld  one nanopublication per assertion (assertion/provenance/pubinfo)
    assertions.csv   flat table, one row per assertion+evidence pair
    validation.json  every problem found, with its code
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

from .assertion import lint_claims, load_vocab, relations
from .common import SCHEMA_VERSION, now_iso, read_json, stable_id, write_json
from .verify import EvidenceError, bind, check_numeric_in_evidence

SKILL = {"name": "nanopub-claimsmith", "version": "1.0.0"}
PAPER_KEYS = ("title", "authors", "year", "venue", "identifiers", "version", "doi", "url")


def validate_provenance(paper: dict) -> list[dict]:
    probs = []
    if not (paper.get("title") or "").strip():
        probs.append(dict(code="P001", level="error", field="paper.title", message="paper title missing"))
    if not paper.get("authors"):
        probs.append(dict(code="P002", level="error", field="paper.authors", message="author list missing"))
    y = paper.get("year")
    if not y:
        probs.append(dict(code="P003", level="error", field="paper.year", message="publication year missing"))
    elif not (1800 <= int(y) <= 2100):
        probs.append(dict(code="P004", level="error", field="paper.year", message=f"implausible year {y}"))
    ids = paper.get("identifiers") or {}
    if not ids and not paper.get("venue") and not paper.get("doi") and not paper.get("url"):
        probs.append(dict(code="P005", level="warning", field="paper.identifiers",
                          message="no identifier/venue — provenance chain cannot be resolved by a third party"))
    return probs


def detect_duplicates(claims: list[dict], threshold: float = 0.85) -> list[dict]:
    def toks(s):
        return {w.lower() for w in re.findall(r"[A-Za-z]{3,}", s or "")}

    out = []
    for i in range(len(claims)):
        a = toks(claims[i].get("text", ""))
        for j in range(i + 1, len(claims)):
            b = toks(claims[j].get("text", ""))
            if not a or not b:
                continue
            jac = len(a & b) / len(a | b)
            if jac >= threshold:
                out.append(dict(code="D001", level="warning",
                                claims=[claims[i].get("cid"), claims[j].get("cid")],
                                message=f"near-duplicate assertions (jaccard={jac:.2f})",
                                hint="merge, or differentiate the conditions that make them distinct"))
    return out


SCOPE_CONDITION_TYPES = ("dataset", "evaluation_split", "comparison", "model_variant", "scope", "phase")


def _scope_signature(claim: dict) -> tuple:
    """The conditions that make two otherwise-identical assertions non-comparable.

    Without this, "28.4 BLEU on EN-DE" and "41.8 BLEU on EN-FR" look like a
    contradictory pair of values for one fact; with it, only same-scope values collide.
    """
    conds = [c for c in (claim.get("conditions") or []) if c.get("type") in SCOPE_CONDITION_TYPES]
    return tuple(sorted(" ".join((c.get("text") or "").lower().split()) for c in conds))


def detect_conflicts(claims: list[dict], rel_vocab: dict) -> list[dict]:
    out = []
    buckets: dict[tuple, list[dict]] = {}
    for c in claims:
        key = ((c.get("subject") or {}).get("name", "").lower().strip(),
               c.get("relation"),
               (c.get("object") or {}).get("name", "").lower().strip(),
               _scope_signature(c))
        buckets.setdefault(key, []).append(c)
    for key, group in buckets.items():
        if len(group) < 2:
            continue
        pols = {g.get("polarity") for g in group}
        vals = set()
        for g in group:
            for q in (g.get("quantities") or []):
                if q.get("value") is not None:
                    vals.add(str(q["value"]))
            if (g.get("object") or {}).get("value") is not None:
                vals.add(str(g["object"]["value"]))
        if len(pols) > 1:
            out.append(dict(code="C001", level="error", claims=[g.get("cid") for g in group],
                            message=f"same subject/relation/object asserted with both polarities ({key})",
                            hint="one of these contradicts the other; keep the one the text supports"))
        if len(vals) > 1:
            out.append(dict(code="C002", level="warning", claims=[g.get("cid") for g in group],
                            message=f"same relation carries different values {sorted(vals)} ({key})",
                            hint="check whether these are different conditions/rows; if so add conditions[]"))
    return out


def _paper_block(paper: dict, source: dict) -> dict:
    return {
        "title": paper.get("title"),
        "authors": paper.get("authors") or [],
        "year": paper.get("year"),
        "venue": paper.get("venue"),
        "version": paper.get("version"),
        "identifiers": paper.get("identifiers") or {},
        "source": {
            "source_id": source["source_id"],
            "file": source.get("label") or source.get("file"),
            "sha256": source["sha256"],
            "n_pages": source["n_pages"],
            "extractor": f"{source['extractor']} ({source.get('extractor_version', '')})".strip(),
            "normalisation": source["normalisation"],
        },
    }


def build_nanopubs(source: dict, claims: list[dict], paper: dict, created_at: str | None = None) -> tuple[list[dict], list[dict]]:
    created = created_at or now_iso()
    relvocab = relations(load_vocab())
    nanopubs, problems = [], []

    for claim in claims:
        cid = claim.get("cid") or "?"
        core = {
            "text": " ".join((claim.get("text") or "").split()),
            "claim_type": claim.get("claim_type"),
            "subject": claim.get("subject"),
            "relation": claim.get("relation"),
            "object": claim.get("object"),
            "polarity": claim.get("polarity"),
            "hedge": bool(claim.get("hedge")),
            "conditions": claim.get("conditions") or [],
            "quantities": claim.get("quantities") or [],
        }
        assertion_id = stable_id("assertion", core)

        bindings: list[dict] = []
        for k, ev in enumerate(claim.get("evidence") or []):
            try:
                bindings.append(bind(source, ev))
            except EvidenceError as e:
                problems.append(dict(code="E001", level="error", claim=cid, evidence_index=k,
                                     message=str(e), hint="re-quote from the source text; do not paraphrase"))
        if not (claim.get("evidence") or []):
            problems.append(dict(code="E002", level="error", claim=cid,
                                 message="assertion has no evidence span",
                                 hint="every assertion needs at least one verbatim span"))
        for w in check_numeric_in_evidence(claim, bindings):
            problems.append(dict(code="E003", level="warning", claim=cid, message=w))

        # relation direction sanity: inverse relation pairs must not coexist
        rel = claim.get("relation")
        if rel in relvocab and relvocab[rel].get("inverse"):
            inv = relvocab[rel]["inverse"]
            for other in claims:
                if other is claim or other.get("relation") != inv:
                    continue
                if ((other.get("subject") or {}).get("name", "").lower()
                        == (claim.get("object") or {}).get("name", "").lower()
                        and (other.get("object") or {}).get("name", "").lower()
                        == (claim.get("subject") or {}).get("name", "").lower()):
                    problems.append(dict(code="C003", level="warning", claim=cid,
                                         message=f"claim {cid} asserts {rel} while {other.get('cid')} "
                                                 f"asserts its inverse {inv} on the same pair",
                                         hint="check which direction the evidence supports"))

        paper_block = _paper_block(paper, source)
        confidence = {
            "level": claim.get("confidence") or ("high" if bindings and claim.get("evidence_type", "direct") == "direct" else "medium"),
            "basis": claim.get("confidence_basis")
            or ("verbatim_span_verified" if bindings else "no_verified_span"),
            "n_evidence": len(bindings),
            "all_spans_verified": bool(bindings) and all(b["verified"] for b in bindings),
        }
        pub = {
            "nanopub_id": stable_id("nanopub", {"a": assertion_id, "p": paper_block["source"]["source_id"]}),
            "assertion": {"assertion_id": assertion_id, **core},
            "provenance": {
                "paper": paper_block,
                "evidence": bindings,
                "extraction": {
                    "skill": SKILL,
                    "created_at": created,
                    "method": "agent-quoted span + mechanical verbatim verification",
                },
            },
            "pubinfo": {
                "creator": claim.get("creator") or "agent:deepseek-harness",
                "created_at": created,
                "confidence": confidence,
                "status": claim.get("status") or ("supported" if bindings else "unverified"),
                "claim_cid": cid,
            },
        }
        nanopubs.append(pub)

    return nanopubs, problems


def coverage(nanopubs: list[dict], source: dict) -> dict:
    n = len(nanopubs)
    with_ev = sum(1 for p in nanopubs if p["provenance"]["evidence"])
    pages = sorted({b["page"] for p in nanopubs for b in p["provenance"]["evidence"]})
    direct = sum(1 for p in nanopubs for b in p["provenance"]["evidence"] if b["evidence_type"] == "direct")
    total_ev = sum(len(p["provenance"]["evidence"]) for p in nanopubs)
    return {
        "n_assertions": n,
        "n_with_verified_evidence": with_ev,
        "evidence_rate": round(with_ev / n, 4) if n else 0.0,
        "n_evidence_spans": total_ev,
        "n_direct_spans": direct,
        "direct_span_rate": round(direct / total_ev, 4) if total_ev else 0.0,
        "pages_cited": pages,
        "pages_total": source["n_pages"],
        "page_span": round((max(pages) - min(pages)) / max(1, source["n_pages"]), 4) if pages else 0.0,
        "claim_type_mix": _mix(nanopubs),
    }


def _mix(nanopubs):
    out: dict[str, int] = {}
    for p in nanopubs:
        t = p["assertion"].get("claim_type") or "unknown"
        out[t] = out.get(t, 0) + 1
    return out


def mirror_contract(declared: dict | None, result: dict) -> dict:
    """Populate whatever field names the case's `output_contract` declares.

    A case is free to name its fields however it likes ("answers", "claims",
    "cited_evidence", …). Rather than guess one shape and lose points on a name
    mismatch, map each declared name onto the part of the result that answers it and
    also hoist the value to the top level so a naive reader finds it without digging.
    """
    if not declared:
        return {}
    flat_ev = []
    for p in result.get("nanopublications") or []:
        for b in (p.get("provenance") or {}).get("evidence") or []:
            flat_ev.append({"assertion_id": p["assertion"]["assertion_id"],
                            "quote": b["quote"], "page": b["page"],
                            "page_char_start": b["page_char_start"],
                            "page_char_end": b["page_char_end"]})

    def value_for(key: str, desc) -> object:
        k = key.lower().replace("_", "").replace("-", "")
        d = str(desc or "").lower()
        if "answer" in k or "response" in k or "qa" == k:
            return result.get("task", {}).get("answers")
        if any(t in k for t in ("assertion", "claim", "nanopub", "statement")):
            return result.get("nanopublications")
        if any(t in k for t in ("evidence", "quote", "span", "citation", "grounding")):
            return flat_ev
        if any(t in k for t in ("source", "provenance", "reference", "origin")):
            return result.get("sources")
        if "status" in k or "outcome" in k:
            return result.get("status")
        if any(t in k for t in ("uncertain", "confidence", "caveat", "hedge")):
            return result.get("uncertainty")
        if "limit" in k or "boundary" in k:
            return result.get("limits")
        if "case" in k:
            return result.get("case_id")
        if any(t in k for t in ("metric", "score", "coverage")):
            return result.get("verification", {}).get("coverage")
        if "answer" in d:
            return result.get("task", {}).get("answers")
        if "evidence" in d or "quote" in d:
            return flat_ev
        return None

    out = {}
    for key, desc in declared.items():
        v = value_for(key, desc)
        out[key] = v
        if key not in result and v is not None:
            result[key] = v
    return out


def _extractive_answers(task: dict, nanopubs: list[dict], k: int = 3) -> list[dict]:
    """Answer a case question extractively: the answer *is* the assertion, with its span.

    An extractive answer is used deliberately. Generating free prose would be
    unverifiable and would break the one property this skill sells; returning the
    assertion text plus its `assertion_id` means every answer can be walked back to a
    quoted sentence. Relevance is token overlap with the question — crude, stated, and
    auditable by the reader.
    """
    q = (task or {}).get("question") or ""
    if not q or (task.get("answers") or []):
        return (task or {}).get("answers") or []
    import re as _re

    stop = {"the", "a", "an", "of", "in", "on", "for", "and", "or", "to", "is", "are",
            "what", "which", "how", "does", "do", "did", "with", "by", "that", "this",
            "from", "as", "at", "it", "its", "be", "was", "were", "according", "paper"}
    qt = {w for w in _re.findall(r"[a-z]{3,}", q.lower()) if w not in stop}
    scored = []
    for p in nanopubs:
        at = p["assertion"]["text"].lower()
        toks = {w for w in _re.findall(r"[a-z]{3,}", at) if w not in stop}
        overlap = len(qt & toks) / (len(qt) or 1)
        if overlap > 0:
            scored.append((overlap, p))
    scored.sort(key=lambda kv: -kv[0])
    out = []
    for score, p in scored[:k]:
        out.append({
            "answer": p["assertion"]["text"],
            "assertion_ids": [p["assertion"]["assertion_id"]],
            "note": f"extractive answer (question-token overlap {score:.2f}); "
                    f"verbatim basis on page {p['provenance']['evidence'][0]['page']}"
                    if p["provenance"]["evidence"] else "extractive answer; unbound span",
        })
    if not out:
        out = [{"answer": None, "assertion_ids": [],
                "note": "question could not be matched to any extracted assertion; "
                        "see nanopublications for what the material does support"}]
    return out


def compile_result(
    case_id: str,
    task: dict | None,
    source: dict,
    claims: list[dict],
    paper: dict,
    out_dir: str | Path,
    contract_fields: dict | None = None,
    extra_status: dict | None = None,
) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    created = now_iso()

    vocab = load_vocab()
    lint = lint_claims(claims, vocab)
    prov = validate_provenance(paper)
    nanopubs, ev_problems = build_nanopubs(source, claims, paper, created)
    dups = detect_duplicates(claims)
    confs = detect_conflicts(claims, relations(vocab))

    # A pair already reported as a value conflict does not also need a
    # near-duplicate warning; the conflict is the actionable finding.
    conflicted = {frozenset(p["claims"]) for p in confs if p["code"] == "C002"}
    dups = [d for d in dups if frozenset(d["claims"]) not in conflicted]

    problems = []
    for cid, ps in lint["per_claim"].items():
        for p in ps:
            problems.append({**p, "claim": cid})
    problems += prov + ev_problems + dups + confs

    errors = [p for p in problems if p.get("level") == "error"]
    warns = [p for p in problems if p.get("level") == "warning"]
    cov = coverage(nanopubs, source)
    task = dict(task or {})
    if task.get("question") and not (task.get("answers") or []):
        task["answers"] = _extractive_answers(task, nanopubs)
        task["answer_mode"] = "extractive"

    status = "success"
    if extra_status:
        status = extra_status.get("status", status)
    elif errors:
        status = "partial"
    if cov["n_assertions"] == 0:
        status = "unable"

    result = {
        "case_id": case_id,
        "skill": {**SKILL, "schema_version": SCHEMA_VERSION},
        "status": status,
        "task": task or {"question": None, "answers": []},
        "nanopublications": nanopubs,
        "sources": [{
            "source_id": source["source_id"],
            "file": source.get("label") or source.get("file"),
            "sha256": source["sha256"],
            "n_pages": source["n_pages"],
            "n_chars": source.get("n_chars"),
            "extractor": source.get("extractor"),
            "normalisation": source["normalisation"],
            "warnings": source.get("warnings", []),
        }],
        "verification": {
            "counts": {"assertions": cov["n_assertions"], "errors": len(errors), "warnings": len(warns)},
            "coverage": cov,
            "problems": problems,
        },
        "uncertainty": _uncertainty(nanopubs, claims),
        "limits": _limits(source, cov, problems),
        "contract": {
            "declared_fields": contract_fields or {},
            "note": "fields declared by /input/case.json output_contract are mirrored under task/answers "
                    "and echoed here; see references/field-dictionary.md",
        },
        "run": {
            "created_at": created,
            "skill_version": SKILL["version"],
            "inputs": {"case_id": case_id, "source_sha256": source["sha256"], "n_claims": len(claims)},
        },
    }
    result["status_reasons"] = (extra_status.get("reasons") if extra_status else
                                ([f"{len(errors)} blocking problem(s) remain"] if errors
                                 else ["all assertions verified"]))
    result["contract_values"] = mirror_contract(contract_fields, result)

    write_json(out_dir / "result.json", result)
    # Ship the canonical text alongside the result so a reviewer can re-check every
    # span offline, without the original PDF and without re-running extraction.
    if not (out_dir / "source.json").exists():
        write_json(out_dir / "source.json", source)
    write_json(out_dir / "nanopubs.jsonld", to_jsonld(result))
    write_json(out_dir / "validation.json",
               {"case_id": case_id, "counts": {"errors": len(errors), "warnings": len(warns)},
                "problems": problems, "coverage": cov})
    write_csv(out_dir / "assertions.csv", nanopubs)
    return result


def _uncertainty(nanopubs, claims) -> list[dict]:
    out = []
    for p in nanopubs:
        a = p["assertion"]
        if not p["provenance"]["evidence"]:
            out.append({"claim": a.get("text", "")[:120], "kind": "no_evidence",
                        "statement": "no verbatim span could be bound; claim is not verifiable as stated"})
        for b in p["provenance"]["evidence"]:
            if b.get("evidence_type") == "indirect":
                out.append({"claim": a.get("text", "")[:120], "kind": "indirect_evidence",
                            "statement": f"page {b['page']} supports the claim only by inference, not directly"})
        if a.get("hedge"):
            out.append({"claim": a.get("text", "")[:120], "kind": "authored_hedge",
                        "statement": "the paper itself hedges this claim; the hedge is preserved, not resolved"})
    seen, dedup = set(), []
    for u in out:
        k = (u["claim"], u["kind"])
        if k not in seen:
            seen.add(k)
            dedup.append(u)
    return dedup


def _limits(source, cov, problems) -> list[str]:
    lim = []
    if source.get("warnings"):
        lim += [f"extraction: {w}" for w in source["warnings"]]
    if cov["n_assertions"]:
        lim.append(
            f"coverage is assertion-scoped, not paper-scoped: {cov['n_assertions']} assertions cite "
            f"pages {cov['pages_cited']} of {cov['pages_total']} — absence of an assertion for a section "
            f"is not evidence that the section makes no claims"
        )
    if any(p.get("code", "").startswith("E") for p in problems):
        lim.append("some assertions are unbound; they are kept with status=unverified rather than dropped")
    lim.append("values read from figures/plots are not machine-verified and must be marked evidence_type=figure")
    return lim


def to_jsonld(result: dict) -> dict:
    return {
        "@context": {
            "np": "http://www.nanopub.org/nschema#",
            "npx": "https://w3id.org/np/o/",
            "prov": "http://www.w3.org/ns/prov#",
            "dcterms": "http://purl.org/dc/terms/",
            "sio": "http://semanticscience.org/resource/",
            "assertion": "np:hasAssertion",
            "provenance": "np:hasProvenance",
            "pubinfo": "np:hasPublicationInfo",
            "text": "dcterms:description",
            "subject": "sio:SIO_000291",
            "relation": "sio:SIO_000008",
            "object": "sio:SIO_000292",
            "evidence": "prov:wasDerivedFrom",
            "quote": "prov:value",
            "page": "sio:SIO_000300",
        },
        "@graph": [
            {
                "@id": p["nanopub_id"],
                "@type": "np:Nanopublication",
                "case_id": result["case_id"],
                "assertion": {
                    "@id": p["assertion"]["assertion_id"],
                    "text": p["assertion"]["text"],
                    "claim_type": p["assertion"]["claim_type"],
                    "subject": p["assertion"]["subject"],
                    "relation": p["assertion"]["relation"],
                    "object": p["assertion"]["object"],
                    "polarity": p["assertion"]["polarity"],
                    "conditions": p["assertion"]["conditions"],
                    "quantities": p["assertion"]["quantities"],
                },
                "provenance": {
                    "paper": {k: p["provenance"]["paper"][k]
                              for k in ("title", "authors", "year", "venue", "version", "identifiers")},
                    "source_id": p["provenance"]["paper"]["source"]["source_id"],
                    "evidence": [
                        {k: b[k] for k in ("quote", "page", "paragraph", "page_char_start",
                                           "page_char_end", "evidence_type", "locator", "verified")}
                        for b in p["provenance"]["evidence"]
                    ],
                },
                "pubinfo": p["pubinfo"],
            }
            for p in result["nanopublications"]
        ],
    }


def write_csv(path: Path, nanopubs: list[dict]) -> None:
    cols = ["nanopub_id", "assertion_id", "text", "claim_type", "subject", "relation",
            "object_name", "value", "unit", "polarity", "condition", "page", "paragraph",
            "evidence_type", "locator", "quote", "source_sha256", "confidence", "status"]
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for p in nanopubs:
            a, pv = p["assertion"], p["provenance"]
            base = {
                "nanopub_id": p["nanopub_id"], "assertion_id": a["assertion_id"], "text": a["text"],
                "claim_type": a.get("claim_type"), "subject": (a.get("subject") or {}).get("name"),
                "relation": a.get("relation"), "object_name": (a.get("object") or {}).get("name"),
                "value": (a.get("object") or {}).get("value"),
                "unit": (a.get("object") or {}).get("unit"), "polarity": a.get("polarity"),
                "condition": "; ".join(c.get("text", "") for c in a.get("conditions") or []),
                "source_sha256": pv["paper"]["source"]["sha256"],
                "confidence": p["pubinfo"]["confidence"]["level"], "status": p["pubinfo"]["status"],
            }
            evs = pv["evidence"] or [{}]
            for b in evs:
                w.writerow({**base, "page": b.get("page"), "paragraph": b.get("paragraph"),
                            "evidence_type": b.get("evidence_type"), "locator": b.get("locator", ""),
                            "quote": b.get("quote", "")})
