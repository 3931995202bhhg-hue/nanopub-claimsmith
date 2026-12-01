"""Evidence binding: turn a quoted sentence into a *verifiable* offset span.

The hard rule: a quote is accepted only if it is an exact substring of the
canonical page text.  Anything else comes back with the closest passages that
*did* match, so the caller can repair the quote from the source instead of
paraphrasing until it passes.  This is what makes "对得上" machine-checkable.
"""
from __future__ import annotations

import difflib
import re

from .common import para_index, quote_for_match

MIN_QUOTE = 25
MAX_QUOTE = 600


class EvidenceError(ValueError):
    pass


def _tokens(s: str) -> list[tuple[str, int]]:
    return [(m.group(0), m.start()) for m in re.finditer(r"[A-Za-z0-9][A-Za-z0-9.\-]*", s)]


def _best_windows(page_text: str, quote: str, k: int = 3) -> list[dict]:
    """Sliding-window fuzzy match, seeded by the rarest quote token."""
    if not page_text or not quote:
        return []
    qt = [t for t, _ in _tokens(quote)]
    if not qt:
        return []
    words = _tokens(page_text)
    freq: dict[str, int] = {}
    for w, _ in words:
        freq[w.lower()] = freq.get(w.lower(), 0) + 1
    # rarest token that is long enough to be distinctive
    seeds = sorted((freq.get(t.lower(), 10**6), t) for t in qt if len(t) >= 4)
    target_len = max(len(quote), 40)
    seen: dict[int, float] = {}
    for _, seed in seeds[:4]:
        for w, pos in words:
            if w.lower() != seed.lower():
                continue
            for start in (max(0, pos - target_len // 2), pos):
                cand = page_text[start:start + target_len]
                if not cand:
                    continue
                score = difflib.SequenceMatcher(None, quote, cand).ratio()
                seen[start] = max(seen.get(start, 0.0), score)
        if len(seen) > 40:
            break
    ranked = sorted(seen.items(), key=lambda kv: -kv[1])[:k]
    out = []
    for start, score in ranked:
        out.append(
            {
                "start": start,
                "end": start + min(target_len, len(page_text) - start),
                "score": round(score, 4),
                "text": page_text[start:start + min(target_len, 220)],
            }
        )
    return out


def bind(resolved_source: dict, ev: dict) -> dict:
    """Resolve one declared evidence item against the page text.

    Mutates and returns a binding dict; raises EvidenceError when it cannot bind.
    """
    page_no = ev.get("page")
    quote = quote_for_match(ev.get("quote") or "")
    if not quote:
        raise EvidenceError("evidence has no quote")
    if page_no is None:
        raise EvidenceError("evidence has no page number")
    page = None
    for p in resolved_source["pages"]:
        if p["page"] == int(page_no):
            page = p
            break
    if page is None:
        raise EvidenceError(f"page {page_no} does not exist (1..{resolved_source['n_pages']})")

    text = page["text"]
    idx = text.find(quote)
    if idx < 0:
        # try the declared page neighbours before giving up (page numbering drift)
        for p in resolved_source["pages"]:
            if abs(p["page"] - int(page_no)) <= 1 and p["page"] != int(page_no):
                j = p["text"].find(quote)
                if j >= 0:
                    raise EvidenceError(
                        f"quote found on page {p['page']}, not the declared page {page_no} "
                        f"(span {j}-{j + len(quote)}) — fix the page number"
                    )
        cands = _best_windows(text, quote)
        msg = "quote is not a verbatim substring of the page text"
        if cands:
            msg += "; closest passages: " + " | ".join(
                f"[{c['start']}-{c['end']} score={c['score']}] {c['text'][:140]!r}" for c in cands
            )
        raise EvidenceError(msg)

    start, end = idx, idx + len(quote)
    if len(quote) < MIN_QUOTE:
        raise EvidenceError(f"quote is {len(quote)} chars (< {MIN_QUOTE}); not a sufficient evidence span")
    if len(quote) > MAX_QUOTE:
        raise EvidenceError(f"quote is {len(quote)} chars (> {MAX_QUOTE}); trim to the minimal sufficient span")

    return {
        "role": ev.get("role", "supports"),
        "evidence_type": ev.get("evidence_type", "direct"),
        "quote": quote,
        "page": p["page"],
        "paragraph": para_index(p["paragraph_starts"], start),
        "page_char_start": start,
        "page_char_end": end,
        "global_start": p["global_start"] + start,
        "global_end": p["global_start"] + end,
        "locator": ev.get("locator") or "",
        "verified": True,
        "source_id": resolved_source["source_id"],
        "match": {"method": "exact_substring", "normalisation": resolved_source["normalisation"]},
    }


def check_numeric_in_evidence(claim: dict, bindings: list[dict]) -> list[str]:
    """For numeric claims the number must be inside the evidence, not only in the claim."""
    from .common import value_in_text

    warnings = []
    vals: list = [q.get("value") for q in (claim.get("quantities") or []) if q.get("value") is not None]
    if claim.get("object", {}).get("value") is not None:
        vals.append(claim["object"]["value"])
    if not vals:
        return warnings
    joined = " ".join(b["quote"] for b in bindings)
    seen: set[str] = set()
    for v in vals:
        key = str(v)
        if key in seen:
            continue
        seen.add(key)
        if not value_in_text(v, joined):
            warnings.append(
                f"numeric value {v} not found in any bound evidence span — "
                "value may come from a table; cite the table row as evidence or mark evidence_type=table"
            )
    return warnings
