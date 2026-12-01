# Limits

Stated up front, because an unstated limit becomes a wrong claim downstream.

## What this skill does not do

1. **It does not read for you.** The scripts verify and package; the assertion set is a
   judgement call made by the agent. Two agents on the same paper will produce different
   (both defensible) assertion sets. The skill makes each assertion checkable, not
   canonical.
2. **It does not decide truth.** A verified span proves *the paper says this*, not *this
   is true*. Nanopublications record provenance of a statement, not validity of a fact.
   Do not present `pubinfo.status: supported` as scientific consensus.
3. **It does not OCR.** No text layer → `unable`. Silent empty output is the failure mode
   being avoided.
4. **It does not read figures.** Values in plots are not machine-extracted; claims that
   depend on them must be marked `evidence_type: figure` and carried in `limits`.
5. **It does not verify table semantics.** A table row can be cited, but whether
   `Transformer (big) 41.8` is the EN-FR column is a human check. `E003` warns; it does
   not resolve.
6. **It does not resolve cross-paper conflicts.** It can surface a contradiction inside
   one paper (`C002`). Reconciling two papers that disagree is out of scope.
7. **It does not judge whether an assertion matters.** Importance is not a field.

## Known blind spots of the mechanical gates

| Gate | What it cannot see |
|---|---|
| Exact-substring evidence | A quote can be verbatim and still be *irrelevant* (e.g. the same number in a different context). Sufficiency is judged by the agent and re-checked by a human. |
| Atomicity heuristics | A well-camouflaged compound sentence can pass. `A004` catches the common coordinations, not all of them. |
| `C002` conflict detection | Only fires when subject, relation, object *and* scope signatures match. Contradictions phrased with different vocabulary escape it. |
| Numeric equality | Compares spellings of the same value; cannot know that `28.4` and `28.40` come from different rows. |
| Coverage numbers | `evidence_rate` measures binding, not completeness. 100% bound on 5 assertions says nothing about the other 200 claims in the paper. |
| Page numbers | Inherited from the extraction backend; a PDF with unnumbered cover pages can be off. The span check still holds because spans are page-local. |

## Normalisation caveat

Offsets are valid **for one normalisation recipe and one PDF hash**
(`nfkc+vocab-dehyphen+ws-collapse@2`). Change either and old offsets no longer reproduce.
The result records both, and `selftest.py` re-derives them, so a mismatch is detectable
rather than silent.

## Disclosure policy

- Unverifiable assertions stay in the output with `status: unverified` — deleting a claim
  because it failed the gate would hide the failure.
- Contradictions are reported, never averaged away or silently resolved to the more
  convenient number.
- `limits[]` must be non-empty for a real paper. An empty `limits` list is treated as a
  defect by reviewers, and rightly so.

## When to prefer a different approach

- Need every claim in a long review paper → run per section and merge, rather than one
  pass; assertion-scoped coverage does not pretend to be exhaustive.
- Need the numbers as data (not claims) → table extraction, not this skill.
- Need a summary → summarise, then use `check` to verify the summary's sentences against
  the source; do not disguise a summary as nanopublications.
