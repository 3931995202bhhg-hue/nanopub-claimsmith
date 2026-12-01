"""Controlled vocabulary + atomicity linter for scientific assertions.

Philosophy: an assertion is only worth emitting if a reviewer can decide it
true/false *without* reinterpreting the sentence.  Everything here exists to make
the three ways that fails visible: the claim packs several facts, the claim drops
the condition it depends on, or the claim overstates what was measured.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

VOCAB_PATH = Path(__file__).resolve().parents[2] / "references" / "relation-vocabulary.json"

CLAIM_TYPES = (
    "empirical_numeric",
    "comparative",
    "causal",
    "methodological",
    "negative",
    "definitional",
    "observational",
)

ENTITY_TYPES = (
    "model", "method", "dataset", "metric", "material", "population",
    "gene", "protein", "system", "theory", "quantity", "phenomenon", "other",
)

HEDGES = (
    "may", "might", "could", "suggest", "suggests", "suggesting", "appears",
    "appear", "likely", "unlikely", "potentially", "presumably", "seems",
    "seem", "possibly", "probably", "indicate", "indicates", "tends",
)

# Words that make a sentence unfalsifiable if the scope is not kept.
UNIVERSALS = (
    "always", "never", "all ", "every ", "universally", "invariably",
    "entirely", "completely", "without exception",
)

HEDGE_SCOPE_TYPES = ("hypothesis", "limitation", "uncertainty", "speculation")

DEFAULT_VOCAB = {
    "version": "1.0.0",
    "relations": {
        "increases": {"inverse": "decreases", "object_kind": "quantity", "sign": "+"},
        "decreases": {"inverse": "increases", "object_kind": "quantity", "sign": "-"},
        "achieves": {"inverse": None, "object_kind": "metric_value", "sign": None},
        "outperforms": {"inverse": "underperforms", "object_kind": "entity", "sign": "+"},
        "underperforms": {"inverse": "outperforms", "object_kind": "entity", "sign": "-"},
        "equals": {"inverse": "equals", "object_kind": "quantity", "sign": "="},
        "exceeds": {"inverse": None, "object_kind": "threshold", "sign": ">"},
        "correlates_with": {"inverse": "correlates_with", "object_kind": "quantity", "sign": None},
        "causes": {"inverse": None, "object_kind": "phenomenon", "sign": None},
        "requires": {"inverse": None, "object_kind": "condition", "sign": None},
        "improves": {"inverse": "reduces", "object_kind": "quantity", "sign": "+"},
        "reduces": {"inverse": "improves", "object_kind": "quantity", "sign": "-"},
        "predicts": {"inverse": None, "object_kind": "quantity", "sign": None},
        "is_composed_of": {"inverse": None, "object_kind": "structure", "sign": None},
        "is_component_of": {"inverse": "is_composed_of", "object_kind": "structure", "sign": None},
        "uses": {"inverse": None, "object_kind": "method", "sign": None},
        "extends": {"inverse": None, "object_kind": "method", "sign": None},
        "replaces": {"inverse": None, "object_kind": "method", "sign": None},
        "is_equivalent_to": {"inverse": "is_equivalent_to", "object_kind": "entity", "sign": "="},
        "is_associated_with": {"inverse": "is_associated_with", "object_kind": "entity", "sign": None},
        "has_no_effect_on": {"inverse": None, "object_kind": "quantity", "sign": "0"},
        "is_defined_as": {"inverse": None, "object_kind": "definition", "sign": None},
        "measures": {"inverse": None, "object_kind": "quantity", "sign": None},
        "reports": {"inverse": None, "object_kind": "quantity", "sign": None},
    },
}


def load_vocab() -> dict:
    if VOCAB_PATH.exists():
        return json.loads(VOCAB_PATH.read_text(encoding="utf-8"))
    return DEFAULT_VOCAB


def relations(vocab: dict | None = None) -> dict:
    return (vocab or load_vocab())["relations"]


# --------------------------------------------------------------------------- #
# linter
# --------------------------------------------------------------------------- #
class Problem(dict):
    """{code, level, field, message, hint} - level in {error, warning}."""

    def __init__(self, code, level, field, message, hint=""):
        super().__init__(code=code, level=level, field=field, message=message, hint=hint)


def _has_word(text: str, words) -> list[str]:
    low = text.lower()
    return [w for w in words if re.search(rf"(?<![a-z]){re.escape(w)}", low)]


_CLAUSE_SPLIT = re.compile(r";|,\s*(?:and|but|while|whereas)\s+|\s+(?:and|but)\s+(?=(?:also\s+)?[a-z]+(?:ed|es|s)\b)")


def lint_claim(claim: dict, vocab: dict | None = None) -> list[Problem]:
    """Structural, mechanically checkable atomicity rules. Returns problems."""
    rel = relations(vocab)
    probs: list[Problem] = []
    text = (claim.get("text") or "").strip()
    cid = claim.get("cid") or "?"

    if not text:
        probs.append(Problem("A001", "error", "text", "assertion text is empty"))
        return probs
    if len(text) > 320:
        probs.append(Problem("A002", "error", "text",
                             f"text is {len(text)} chars; a single assertion should stay under 320",
                             "split at the coordinated/contrastive boundary"))
    if text.count(". ") >= 1 and text.rstrip().endswith("."):
        if re.search(r"[.!?]\s+[A-Z]", text):
            probs.append(Problem("A003", "error", "text", "text contains more than one sentence",
                                 "one assertion per sentence; emit the rest as separate claims"))
    m = _CLAUSE_SPLIT.search(text)
    if m:
        probs.append(Problem("A004", "error", "text",
                             f"possible compound clause at {m.group(0)!r} — two verifiable facts in one assertion",
                             "split into separate claims, or move the second fact into conditions/object"))

    subj = claim.get("subject") or {}
    obj = claim.get("object") or {}
    if not subj.get("name"):
        probs.append(Problem("A005", "error", "subject.name", "subject.name is required"))
    if not claim.get("relation"):
        probs.append(Problem("A006", "error", "relation", "relation is required"))
    elif claim["relation"] not in rel:
        probs.append(Problem("A007", "error", "relation",
                             f"relation {claim['relation']!r} is not in the controlled vocabulary",
                             f"pick one of: {', '.join(sorted(rel))}"))
    if not obj.get("name"):
        probs.append(Problem("A008", "error", "object.name", "object.name is required"))

    ctype = claim.get("claim_type")
    if ctype not in CLAIM_TYPES:
        probs.append(Problem("A009", "error", "claim_type",
                             f"claim_type {ctype!r} not one of {CLAIM_TYPES}"))

    # numeric claims must carry a machine-readable value *and* the text must state it
    qs = claim.get("quantities") or []
    if ctype == "empirical_numeric" and not qs and obj.get("value") is None:
        probs.append(Problem("A010", "error", "quantities",
                             "empirical_numeric claim has no quantity value",
                             "add quantities[].value+unit, or reclassify as observational"))
    for q in qs:
        if q.get("value") is None:
            probs.append(Problem("A011", "error", "quantities.value", "quantity without a value"))
        v = q.get("value")
        if v is not None and not _number_in_text(v, text):
            probs.append(Problem("A012", "warning", "quantities",
                                 f"value {v} does not appear literally in the assertion text",
                                 "state the number in the assertion so it is independently checkable"))
        if not q.get("unit") and ctype == "empirical_numeric":
            probs.append(Problem("A013", "warning", "quantities.unit", "quantity without a unit"))

    if _has_word(text, HEDGES) and not claim.get("hedge"):
        probs.append(Problem("A014", "warning", "text",
                             f"hedging language {_has_word(text, HEDGES)} but no hedge/scope recorded",
                             "set hedge=true and record what the hedge is about; do not drop it"))

    if _has_word(text, UNIVERSALS) and not claim.get("conditions"):
        probs.append(Problem("A015", "warning", "conditions",
                             f"universal wording {_has_word(text, UNIVERSALS)} with no scope conditions",
                             "state the population/setting the universal applies to"))

    if ctype in ("comparative", "empirical_numeric"):
        if re.search(r"\b(than|compared (?:to|with)|versus|vs\.?)\b", text, re.I) and not claim.get("conditions"):
            probs.append(Problem("A016", "error", "conditions",
                                 "comparative wording without a recorded baseline/comparison",
                                 "add conditions[] entry of type 'comparison' naming the baseline"))

    neg = bool(re.search(r"\b(not|no|never|cannot|did not|does not|fail(?:s|ed)? to)\b", text, re.I))
    pol = claim.get("polarity")
    if pol not in ("affirms", "negates"):
        probs.append(Problem("A017", "error", "polarity", f"polarity {pol!r} must be affirms|negates"))
    elif neg and pol == "affirms":
        probs.append(Problem("A018", "error", "polarity",
                             "text is negated but polarity=affirms",
                             "set polarity=negates, or rephrase the assertion positively"))

    if subj.get("name") and obj.get("name") and subj["name"].strip().lower() == obj["name"].strip().lower():
        probs.append(Problem("A019", "error", "object.name",
                             "subject and object are the same entity — relation direction is ill-defined"))
    return probs


def _number_in_text(value, text: str) -> bool:
    from .common import value_in_text

    return value_in_text(value, text)


def lint_claims(claims: list[dict], vocab: dict | None = None) -> dict:
    per: dict[str, list[dict]] = {}
    counts = {"error": 0, "warning": 0}
    for c in claims:
        ps = lint_claim(c, vocab)
        if ps:
            per[c.get("cid") or "?"] = ps
        for p in ps:
            counts[p["level"]] += 1
    return {"per_claim": per, "counts": counts, "n_claims": len(claims)}
