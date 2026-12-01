# Extraction rules

Rules are written as *testable predicates*, because a rule that only sounds good cannot
be enforced. Each names the gate that enforces it (`A0xx` atomicity, `E0xx` evidence,
`C0xx` consistency, `P0xx` provenance).

## 1. Atomicity — one assertion, one truth value

**Rule A1.** An assertion must be answerable with true/false/unknown without further
splitting.

**Rule A2 (`A004`).** No coordinated clause carrying a second verifiable fact.
Split on `;`, `, and`, `, but`, `while`, `whereas`, and on `and` followed by a new
verb phrase.

| Source sentence | Verdict |
|---|---|
| "We trained the base models for 100,000 steps or 12 hours." | **split** — steps and hours are two facts; the `or` is an equivalence, not one datum |
| "The encoder is composed of a stack of N = 6 identical layers." | atomic ✔ |
| "It is faster and more accurate." | split: faster than what, more accurate by how much |

**Rule A3 (`A002`).** ≤320 characters. Beyond that, the writer is usually summarising.

**Rule A4.** The subject and object must be nouns you could point at, not pronouns.
"This improves results" fails: no subject.

## 2. Scope must be explicit, not implied

**Rule S1 (`A015`).** Universal wording (`all`, `every`, `always`, `never`) requires a
`conditions` entry naming the population/setting.

**Rule S2 (`A016`).** Comparatives (`better than`, `outperforms`, `compared to`) require
a `conditions` entry of `type: comparison` naming the baseline.

**Rule S3.** Every measured number carries its unit and its dataset/split. `28.4` alone
is not a claim; `28.4 BLEU on newstest2014 (WMT 2014 EN-DE)` is.

**Rule S4.** Conditions are not prose decoration — they are the fields that stop a
result being over-generalised. Move "on 8 GPUs", "at 512 dimensions", "for the base
model" out of the sentence and into `conditions[]`.

## 3. Hedges and modality are preserved, never flattened

**Rule H1 (`A014`).** If the paper writes `appear`, `suggest`, `may`, `likely`, the
assertion must keep the hedge and set `hedge: true`. Reporting a hedged finding as
established fact is the single most common faithfulness failure.

**Rule H2.** Do not upgrade strength. "Consistent with" ≠ "causes". "Improves" needs a
measured quantity; without one, use `observational`, not `causal`.

**Rule H3 (`C001`/`A018`).** Negation is carried in `polarity`, and the wording must
agree with it. "No effect on X" is `polarity: negates` on `has_no_effect_on`, not
`affirms` on `affects`.

## 4. Relation direction and type

**Rule R1 (`C003`).** Direction is subject → object. `A outperforms B` and
`B underperforms A` are the same fact; asserting both on the same pair is flagged as a
probable accidental inversion, not a second finding.

**Rule R2 (`A007`).** Only vocabulary relations are accepted. When nothing fits, that is
a signal the assertion is not yet decomposed, not a signal to invent a relation.

**Rule R3.** Match the relation to the evidence's own verb. If the paper says
"associated with", do not write `causes`; use `is_associated_with`.

**Rule R4 (`C002`).** Same subject + relation + object + scope with two different values
is a contradiction. Keep both, report the pair, and let a human adjudicate. Do not
silently pick the number you prefer.

## 5. Evidence — minimal sufficiency, not just overlap

**Rule E1 (`E001`).** The quote must be an exact substring of the canonical page text.
The check is `page_text[start:end] == quote`; there is no fuzzy acceptance.

**Rule E2.** *Minimal sufficiency*: the span alone must entail the assertion without the
surrounding paragraph. Test by covering everything else on the page — if the assertion
is no longer supported, the span is too small; if the span contains the whole paragraph,
it is too large (and usually means the assertion is not atomic).

**Rule E3.** 25–600 characters. Below 25 the span is a fragment ("28.4 BLEU") with no
subject; above 600 it is a section, not evidence.

**Rule E4 (`E003`).** For numeric assertions the number must appear inside the evidence,
not only in the assertion text. If the value lives in a table, cite the table row and
set `locator`; the warning that remains is the correct signal that a human should check
the row.

**Rule E5.** Prefer the sentence that *reports* the result over the sentence that
*summarises* it; prefer both when they agree (that agreement is real confidence, and
`confidence_basis` should say so).

**Rule E6.** A quote found on a neighbouring page is a page-number bug: fix the number
rather than accepting the span.

## 6. Provenance — resolvable by a stranger

**Rule P1 (`P001`–`P004`).** Title, author list and year are mandatory. A reader with no
context must be able to find the paper from these three plus an identifier.

**Rule P2 (`P005`).** At least one identifier (`arxiv`, `doi`, `url`, `pmid`) or a venue.
"Some paper, 2017" is not provenance.

**Rule P3.** `source.sha256` pins the exact bytes the offsets refer to. Two versions of
the same arXiv paper are different sources; the hash is what makes the offsets
meaningful rather than approximate.

**Rule P4.** Never fabricate a DOI, version, arXiv id, or author. If the first page does
not show it, leave it `null` — a null identifier is honest, a guessed one poisons the
whole record.

## 7. Coverage policy

**Rule C1.** Coverage is **assertion-scoped, not paper-scoped**. The result states how
many assertions were emitted and which pages they cite; it never implies that uncited
sections make no claims.

**Rule C2.** Prefer 10–25 well-chosen assertions over 100 shallow ones. Reviewers check
fidelity per assertion; a large unverified set scores worse than a small verified one.

**Rule C3.** If two sections report the same fact, bind both spans and say in
`confidence_basis` that they agree — do not emit two assertions.

## 8. Worked repair loop

```
$ python scripts/cli.py check --claims work/claims.json
WARNING A014 [C19] text: hedging language ['appear'] but no hedge/scope recorded
        hint: set hedge=true and record what the hedge is about; do not drop it

# fix: "Individual attention heads appear to learn to perform different tasks."
#      "hedge": true, conditions += {type: hedge, text: "the paper's own hedge"}

$ python scripts/cli.py build --source work/source.json --claims work/claims.json --out output
ERROR E001 [C07] quote is not a verbatim substring of the page text;
  closest passages: [1421-1641 score=0.87] 'On the WMT 2014 English-to-French ...'

# fix: copy the returned passage exactly, re-run. The gate is the point.
```
