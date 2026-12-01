"""Conservative automatic candidate extraction — insurance for unseen cases.

The skill's primary path is agent-authored claims, because choosing *which* claims matter
is judgement. This module exists for the case where that path produces nothing (budget
exhausted, model did not follow the workflow, unusual document). It emits a small,
deliberately boring set of result-bearing sentences, each quoted verbatim from the page
so the span gate still holds.

It is intentionally conservative: a sentence is kept only if it (a) states a number,
(b) contains a result or comparison cue, and (c) passes every error-level atomicity lint.
Anything else is discarded rather than guessed at. Output is labelled low-confidence and
flagged in `uncertainty`, so an auto run can never be mistaken for a reviewed one.
"""
from __future__ import annotations

import re

from .assertion import lint_claim

SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(])|(?<=\)\.)\s+(?=[A-Z])")
NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d*\.\d+)(?![\w])")
# Units must stand on their own: short tokens like "K" or "eV" match inside words
# otherwise, and a wrong unit makes a numeric claim look verified when it is not.
UNIT = re.compile(
    r"\b(BLEU|F1|AUC|accuracy|precision|recall|RMSE|MAE|R2|R²|percent|"
    r"kcal/mol|kJ/mol|MPa|GPa|km/s|m/s|eV|meV|nm|µm|μm|ms|seconds|minutes|hours|days|"
    r"GB|TB|FLOPs|parameters|tokens|epochs|steps)\b",
    re.I,
)
REF_BEFORE = re.compile(
    r"(table|section|figure|fig\.?|eq\.?|equation|algorithm|appendix|chapter|sect\.?)\s*$", re.I
)
# Meta-text that must never become an assertion: captions and table-row fragments.
CAPTION = re.compile(r"^(table|figure|fig\.?|algorithm|scheme)\s*\d+\s*[:.]", re.I)
FRAGMENT = re.compile(r"^[\(\[]|^[\d\W]|\[\d+\]\s*$")
LABEL = re.compile(r"^(encoder|decoder|attention|input|output|note|here)\s*:\s*", re.I)
MIN_WORDS = 9

CUE_RELATION = (
    (re.compile(r"\boutperform(s|ed)?\b", re.I), "outperforms", "comparative"),
    (re.compile(r"\bunderperform(s|ed)?\b", re.I), "underperforms", "comparative"),
    (re.compile(r"\bworse than\b", re.I), "underperforms", "comparative"),
    (re.compile(r"\bbetter than\b", re.I), "outperforms", "comparative"),
    (re.compile(r"\bachiev(e|es|ed)\b", re.I), "achieves", "empirical_numeric"),
    (re.compile(r"\bestablish(es|ed)?\b", re.I), "achieves", "empirical_numeric"),
    (re.compile(r"\breach(es|ed)?\b", re.I), "achieves", "empirical_numeric"),
    (re.compile(r"\breduc(e|es|ed|tion)\b", re.I), "reduces", "causal"),
    (re.compile(r"\bincreas(e|es|ed)\b", re.I), "increases", "causal"),
    (re.compile(r"\bimprov(e|es|ed|ement)\b", re.I), "improves", "comparative"),
    (re.compile(r"\bdecreas(e|es|ed)\b", re.I), "decreases", "causal"),
    (re.compile(r"\bcorrelat(e|es|ed|ion)\b", re.I), "correlates_with", "observational"),
    (re.compile(r"\brequir(e|es|ed)\b", re.I), "requires", "methodological"),
    (re.compile(r"\bconsist(s|ed)? of\b|\bcomposed of\b", re.I), "is_composed_of", "methodological"),
    # training / configuration statements carry real hyper-parameters and are the bulk
    # of what a methods section asserts; without these the extraction misses them.
    (re.compile(r"\b(trained|training|employ(ed|s)?|used|use|uses|apply|applied|"
                r"set|chose|choose|optimiz(e|ed|er))\b", re.I), "uses", "methodological"),
)

STOP_SUBJECT = re.compile(r"^(the|a|an|this|these|those|we|our|it|its)\b", re.I)


def _sentences(page_text: str) -> list[tuple[str, int]]:
    """Sentences as *verbatim* substrings of the page text, split at inline labels too.

    PDF text glues headings and labels onto the following sentence
    ("... respectively. 3.1 Encoder and Decoder Stacks Encoder: The encoder is ...").
    Splitting at those boundaries gives one claim per sentence without editing the text,
    so every piece stays an exact substring and evidence binding still holds.
    """
    out: list[tuple[str, int]] = []
    cur = 0
    for s in SENT_SPLIT.split(page_text):
        s2 = s.strip()
        if not s2:
            continue
        i = page_text.find(s2, cur)
        if i < 0:
            continue
        cur = i + len(s2)
        cuts = [m.end() for m in
                re.finditer(r"\b(?:Encoder|Decoder|Attention|Input|Output)\s*:\s", s2)]
        cuts += [m.end() for m in
                 re.finditer(r"\b\d+\.\d+\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\s", s2)]
        starts = [0] + sorted(c for c in cuts if 0 < c < len(s2))
        for k, st in enumerate(starts):
            en = starts[k + 1] if k + 1 < len(starts) else len(s2)
            piece = s2[st:en]
            lead = len(piece) - len(piece.lstrip())
            piece = piece.strip()
            if len(piece) >= 20:
                out.append((piece, i + st + lead))
    return out


def _relation(text: str) -> tuple[str, str] | None:
    for rx, rel, ctype in CUE_RELATION:
        if rx.search(text):
            return rel, ctype
    return None


# The relation vocabulary says "achieves"; papers write "establishes", "reaches",
# "attains". Without the synonyms the subject cut falls back to the sentence tail.
REL_SYNONYMS = {
    "achiev": ["achiev", "establish", "reach", "attain", "report", "obtain", "deliver"],
    "outperform": ["outperform", "better than", "beats", "beat"],
    "underperform": ["underperform", "worse than"],
    "uses": ["use", "employ", "train", "adopt", "apply", "set", "choose"],
    "reduces": ["reduc", "decreas", "lower", "drop"],
    "increases": ["increas", "rais", "grow"],
    "is_composed_of": ["composed of", "consist", "made up of"],
}


def _subject(text: str, rel_word: str) -> str:
    """The subject of the clause carrying the relation, not the whole sentence.

    Heuristics, in order: cut before the relation verb; if the verb is not literally
    present, cut before the copula; drop a leading prepositional or subordinate clause;
    drop a trailing auxiliary; cheap-balance parentheses; keep the last few words.
    """
    head = text
    hits = [text.lower().find(stem.lower())
            for stem in REL_SYNONYMS.get(rel_word, [rel_word])]
    hits = [h for h in hits if h >= 0]
    if hits:
        head = text[: min(hits)]
    else:
        m2 = re.search(r"\b(is|are|was|were|has|have|can|could)\b", text, re.I)
        if m2:
            head = text[: m2.start()]

    head = re.sub(r"^(in|on|for|with|using|after|during|from|when|while|whereas|although|because|if)\b"
                  r"[^,]{0,80},\s*", "", head.strip(), flags=re.I)
    head = re.sub(r"^(while|whereas|although|because|if|when)\s+", "", head, flags=re.I)
    head = re.sub(r"^(the|a|an|this|these|those|we|our|it|its)\s+", "", head, flags=re.I)
    head = re.sub(r"\s+(is|are|was|were|has|have|also)\b.*$", "", head, flags=re.I)
    head = head.strip(" ,;:.")
    if head.count("(") != head.count(")") and "(" in head:
        head = head[: head.rfind("(")]
    words = head.split()
    if len(words) > 8:
        head = " ".join(words[-8:])
    return head.strip(" ,;:.") or "the reported system"


def _value_unit(text: str) -> tuple[float | None, str | None]:
    """Only accept a number that reads as a result, never a cross-reference.

    A candidate is rejected when it sits inside ``[...]`` (citation), follows
    Table/Section/Figure/Eq (locator), or has neither an adjacent unit nor an
    explicit assignment like ``N = 6``. Rejecting is the safe direction: a missing
    value yields a non-numeric claim, a wrong value yields a false one.
    """
    for m in NUM.finditer(text):
        start, end = m.span()
        if text[max(0, start - 1):start] == "[" and "]" in text[end:end + 12]:
            continue
        if REF_BEFORE.search(text[max(0, start - 12):start]):
            continue
        after = text[end:end + 22]
        before = text[max(0, start - 6):start]
        u = UNIT.search(after) or UNIT.search(text[max(0, start - 24):end])
        assigned = "=" in before or "=" in text[max(0, start - 3):start]
        if not (u or assigned):
            continue
        raw = m.group(1).replace(",", "")
        try:
            val = float(raw)
        except ValueError:
            continue
        return val, (u.group(1) if u else None)
    return None, None


BAD_SUBJECT_HEAD = {"or", "and", "but", "while", "whereas", "the", "a", "an", "of", "in",
                    "for", "with", "to", "that", "this", "these", "those", "each", "all"}
EQUATION = re.compile(r"^[A-Za-z][A-Za-z0-9]*\s*\([^)]{0,20}\)\s*=|\b[A-Za-z]\d\s*[+\-]\s*[A-Za-z]\d\b")


def _subject_ok(name: str) -> bool:
    """A subject must read as an entity, not as a value, formula or stray conjunction."""
    if not name or len(name.strip()) < 3:
        return False
    if "=" in name or any(ch.isdigit() for ch in name):
        return False
    head = name.strip().split()[0].lower().strip(",;:")
    if head in BAD_SUBJECT_HEAD:
        return False
    if len(name.strip()) > 80:
        return False
    return True


def propose(source: dict, max_claims: int = 12, min_chars: int = 40) -> list[dict]:
    """Return candidate claims that already pass the atomicity linter."""
    cands: list[dict] = []
    seen: set[str] = set()
    for page in source["pages"]:
        if page.get("low_text"):
            continue
        for sent, start in _sentences(page["text"]):
            cut = re.search(r"\s\d+(?:\.\d+)+\s+(?:Encoder|Decoder|Attention|Model|Models|Training|Results|Optimizer|Regularization|Background|Introduction|Conclusion|Experiments|Analysis|Architecture|Embeddings)\b", sent)
            if cut:
                sent = sent[: cut.start()].rstrip()   # drop a heading glued to the tail
            if len(sent) < min_chars or len(sent) > 320:
                continue
            if CAPTION.match(sent) or FRAGMENT.match(sent) or EQUATION.search(sent):
                continue          # captions, table-row debris and formulas are not claims
            if len(sent.split()) < MIN_WORDS:
                continue          # headings and stubs
            if not NUM.search(sent):
                continue
            r = _relation(sent)
            if not r:
                continue
            rel, ctype = r
            val, unit = _value_unit(sent)
            if unit is None and "%" in sent:
                unit = "%"
            # Auto mode only emits claims whose number is actually readable as a result:
            # a unit-bearing value, an explicit assignment, or a stated comparison.
            if val is None:
                continue
            if unit is None and "=" not in sent and ctype not in ("comparative",):
                continue
            if val is None and ctype == "empirical_numeric":
                ctype = "observational"  # no safely extracted value -> do not claim one
            body = LABEL.sub("", sent)
            body = body[0].upper() + body[1:] if body else body
            rel_word = {"outperforms": "outperform", "underperforms": "underperform",
                        "achieves": "achiev", "reduces": "reduc", "increases": "increas",
                        "improves": "improv", "decreases": "decreas",
                        "correlates_with": "correlat", "requires": "requir",
                        "is_composed_of": "composed of"}.get(rel, rel)
            if unit is None:
                ctype = "observational"   # a bare number without a unit is not a metric claim
            claim = {
                "cid": f"AUTO{len(cands) + 1:02d}",
                "text": (body if body.endswith(".") else body + "."),
                "claim_type": ctype,
                "subject": {"name": _subject(sent, rel_word), "type": "other"},
                "relation": rel,
                "object": {"name": (unit or "reported quantity"),
                           "value": val, "unit": unit,
                           "role": "metric_value" if val is not None else "outcome"},
                "polarity": "affirms",
                "conditions": [{"type": "scope", "text": f"as stated on page {page['page']}"}],
                "quantities": ([{"name": unit or "value", "value": val, "unit": unit}]
                               if val is not None else []),
                "evidence": [{"quote": sent, "page": page["page"], "role": "supports",
                              "evidence_type": "direct", "locator": "auto-extracted sentence"}],
                "confidence": "low",
                "confidence_basis": "auto-extracted candidate; not reviewed by an agent",
            }
            if not _subject_ok(claim["subject"]["name"]):
                continue          # a claim with the wrong subject is worse than no claim
            if any(p["level"] == "error" for p in lint_claim(claim)):
                continue
            key = re.sub(r"\W+", "", sent.lower())[:120]
            if key in seen:
                continue
            seen.add(key)
            cands.append(claim)
            if len(cands) >= max_claims:
                return cands
    return cands


def as_claims_document(source: dict, paper: dict, max_claims: int = 12) -> dict:
    claims = propose(source, max_claims=max_claims)
    return {
        "paper": paper,
        "task": {
            "question": None,
            "answers": [],
            "note": "claims were auto-proposed (no agent authoring step); treat as low-confidence",
        },
        "generated_by": "nano.autoclaim (heuristic, conservative)",
        "claims": claims,
    }
