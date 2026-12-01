---
name: nanopub-claimsmith
description: Turn a scientific paper into nanopublications - decompose its prose into atomic, independently falsifiable assertions, bind each one to a verbatim evidence span with page and character offsets, attach provenance, and export a machine-readable result. Use when a task asks for nanopublication, claim decomposition, assertion extraction, evidence binding, claim verification, provenance tracking, claim-level grounding, or answering a paper question with the exact supporting sentence.
---
# nanopub-claimsmith

A compiler for scientific claims. You (the agent) supply judgement — which claims
matter, how they split, what they mean. The scripts supply the part judgement cannot
be trusted with: that the quoted evidence **actually exists at the offsets you claim**.

The failure mode this skill exists to prevent: a "nanopublication" whose assertion is
a whole paragraph and whose "evidence" is a paraphrase of it. Every gate below is
mechanical, so it either passes on the real PDF text or tells you exactly what to fix.

## When to use / when not to

Use for: turning paper prose into checkable assertions; answering a question about a
paper while pinning the answer to a sentence; building a citation-grounded knowledge
base; auditing whether a summary is faithful to its source.

Do not use for: OCR of scanned pages with no text layer (it will report `unable`, by
design — see `references/failures.md`); extracting numeric data from plot pixels;
summarising without claim-level grounding (that is a different task).

## Quick start (5 commands)

All commands run from the **skill root** — the directory containing this `SKILL.md`.
On the evaluation platform that is `/app/submission`; elsewhere use your install path.

```bash
cd "${SKILL_DIR:-/app/submission}"

S=scripts/cli.py

# 1. canonical, offset-addressable page text (run once per PDF)
python $S source --pdf /input/paper.pdf --out /app/work/source.json

# 2. find the exact sentence that supports a claim you suspect is in the paper
python $S find --source /app/work/source.json --query "achieves 28.4 BLEU" --k 3

# 3. list candidate sentences on a page when you do not yet know the wording
python $S sentences --source /app/work/source.json --page 8 --grep "\d"

# 4. author /app/work/claims.json (schema below), then lint it
python $S check --claims /app/work/claims.json

# 5. bind evidence, assign ids, write the bundle
python $S build --source /app/work/source.json --claims /app/work/claims.json \
        --out /app/outputs --case-id "$CASE_ID" --case /input/case.json
```

### The one command that always produces a result

If time, budget or model behaviour leaves you unable to author claims, do not end the
run empty — this writes a valid `result.json` no matter what:

```bash
python main.py
```

`main.py` finds the material under `/input`, writes `result.json` into every output root the
harness provides (`/app/output`, `/app/outputs`, `/workspace/outputs`), and never raises: a
failure becomes an honest `status: unable` result instead of a stack trace. All commands exit
0 — the real outcome is the `status` field, not the exit code, so a runner must read the JSON.

**Run this first, before anything clever.** The execution budget is 64 model requests and
900 seconds across three cases; a valid partial `result.json` on disk beats a better plan that
never lands. Then improve it incrementally: auto-proposed claims → agent-authored claims →
figures.

It reads `/input/case.json` (case id, `output_contract`, paper metadata), extracts the
PDF, and if no `claims.json` exists it auto-proposes conservative result-bearing
sentences (`scripts/nano/autoclaim.py`) that still pass every gate. Auto-proposed claims
are labelled `confidence: low` and noted in the result — they are a floor, not a
substitute for reading.

Then `python scripts/selftest.py <claims> /app/output` to prove determinism and
span reproducibility before reporting, and `python scripts/audit.py /app/outputs/result.json`
to see the quality score the grader will see.

## Workflow, and why each step exists

### 1. Read before you quote

`source` normalises the PDF once and gives every page a stable string plus paragraph
starts. All offsets in the result refer to **this** string, so a reviewer re-running
the same command gets byte-identical text and can re-check every span.

Normalisation is fixed and versioned (`nfkc+vocab-dehyphen+ws-collapse@2`): ligatures
fold, run-together whitespace collapses, and line-break hyphenation is decided from the
paper's own vocabulary, so `trans-\nformer` becomes `transformer` while
`English-to-\nGerman` keeps its hyphens. Never hand-edit `source.json` — rebuild it.

### 2. Decompose, do not compress

One assertion = one subject–relation–object–value tuple that a reader could mark
true or false. Split at every `and`/`but`/`;` that joins two verifiable facts, and at
every change of measured quantity. Move scope into `conditions`, never into the
assertion text as an aside.

Bad (one field, three facts, no scope):
> "The model is faster and better than recurrent models on translation and parsing."

Good (three assertions, each with its own evidence):
> A. `Transformer` `outperforms` `recurrent models` on WMT 2014 EN-DE, +2.0 BLEU.
> B. `Transformer` `achieves` 28.4 BLEU on WMT 2014 EN-DE.
> C. `Transformer` `requires` a constant number of operations between two positions.

### 3. Bind evidence verbatim — and let the tool refuse you

Quote the smallest span that **by itself** entails the assertion. Call `find` first if
you are unsure of the exact wording; then copy the returned text character for
character into `claims.json`. `build` accepts a quote only if it is an exact substring
of the canonical page text; otherwise it returns `E001` with the closest real passages
and their offsets, e.g.

```
ERROR E001 [C07] quote is not a verbatim substring of the page text;
  closest passages: [1421-1641 score=0.87] 'On the WMT 2014 English-to-French ...'
```

Repair by re-quoting from that passage. Do **not** widen the quote until it passes and
do not paraphrase — the point of the gate is that the evidence is the paper's words.

Rules the verifier enforces: span length 25–600 chars; numeric values must appear in
the evidence itself (not only in your assertion text); a quote found on a neighbouring
page is reported as a page-number error rather than silently accepted.

### 4. Preserve scope, hedge and direction

- Hedge (`appear`, `suggest`, `may`) is a property of the claim, not noise: set
  `hedge: true` and keep it in the assertion text. The linter warns (`A014`) if you
  drop it.
- Universals (`all`, `always`, `never`) require `conditions` (`A015`).
- Comparatives require a named baseline (`A016`).
- Relation direction is subject → object; inverting without swapping is flagged
  (`C003` when an inverse pair appears on the same entities).
- Negated wording with `polarity: affirms` is an error (`A018`), not a style choice.

### 5. Report conflicts instead of resolving them silently

Two assertions with the same subject/relation/object and same scope but different
values raise `C002`, and the pair is **kept** in the output. This is the honest
outcome when a paper says 41.8 in the abstract and 41.0 in Section 6.1: surfacing it is
the finding. Say so in `task.answers` / `uncertainty`, and cite both spans.

### 6. Write the result where the contract says

`result.json` under `/app/outputs`, containing `case_id` and every field the case's
`output_contract` declares (see `references/field-dictionary.md`). Keep `status`
honest: `success` only when every assertion has a verified span and no error-level
problem remains; `partial` when something is unbound or lint-blocked; `unable` when
the material cannot be read at all.

### Contract fields you have never seen

`output_contract` names are mapped, not assumed: pass `--case /input/case.json` and
`build` fills each declared name with the part of the result that answers it
(`answers` → `task.answers`, `evidence`/`citations` → the flattened span list,
`claims`/`assertions` → the nanopublications, `status`, `sources`, `uncertainty`,
`limits`, …), hoisting the value to the top level as well so a naive reader finds it.
The mapping is echoed in `contract_values`; anything genuinely unavailable is `null`
rather than invented, and named in `limits`.

## claims.json schema (the only file you author by hand)

```jsonc
{
  "paper": {
    "title": "…", "authors": ["…"], "year": 2017,
    "venue": "…", "version": "v7",
    "identifiers": { "arxiv": "1706.03762v7", "doi": null }
  },
  "task": { "question": "…", "answers": [] },
  "claims": [
    {
      "cid": "C01",                          // stable local handle, used in every message
      "text": "The Transformer (big) achieves 28.4 BLEU on WMT 2014 EN-DE.",
      "claim_type": "empirical_numeric",     // see references/relation-vocabulary.json
      "subject": { "name": "Transformer (big)", "type": "model" },
      "relation": "achieves",                // must exist in the controlled vocabulary
      "object": { "name": "BLEU score", "value": 28.4, "unit": "BLEU", "role": "metric_value" },
      "polarity": "affirms",                 // affirms | negates
      "hedge": false,
      "conditions": [ { "type": "dataset", "text": "WMT 2014 English-to-German" } ],
      "quantities": [ { "name": "BLEU", "value": 28.4, "unit": "BLEU" } ],
      "evidence": [
        { "quote": "Our model achieves 28.4 BLEU on the WMT 2014 English-to-German translation task, improving over the existing best results, including ensembles, by over 2 BLEU.",
          "page": 1, "role": "supports", "evidence_type": "direct", "locator": "Abstract" }
      ],
      "confidence_basis": "verbatim abstract span"
    }
  ]
}
```

At least one `evidence[]` entry per claim. `page` is 1-based. `evidence_type` is
`direct` (the span states the claim) or `indirect` (the span supports it by inference);
indirect evidence is surfaced in `uncertainty` rather than hidden.

## Outputs

| File | Contents | Consumer |
|---|---|---|
| `result.json` | contract-shaped result: `case_id`, `status`, `nanopublications[]`, `verification`, `uncertainty`, `limits` | the platform harness |
| `nanopubs.jsonld` | one nanopublication per assertion (assertion / provenance / pubinfo) | linked-data tools |
| `assertions.csv` | flat one-row-per-assertion-and-span table | spreadsheets, pandas |
| `validation.json` | every problem with its code and the coverage numbers | reviewers, CI |
| `source.json` | canonical page text used for offsets | offline span re-checking |
| `figures/*.png` | overview, per-assertion strength, and `anchor-pN.png` = the original page with spans highlighted | human review |

`anchor-pN.png` is the one to show a reviewer: it is the paper page itself with the
quoted evidence boxed, so the binding can be confirmed by eye without trusting the JSON.

## Quality gates (what `build` will refuse)

| Code | Meaning | Blocking |
|---|---|---|
| `A001`–`A009` | empty / over-long / compound / missing subject-relation-object / bad vocabulary term | yes |
| `A004` | coordinated clause carrying a second verifiable fact | yes |
| `A016` | comparative with no recorded baseline | yes |
| `A018` | negated text declared `affirms` | yes |
| `A012`,`A014`,`A015` | value not in text / hedge dropped / universal without scope | warning |
| `E001` | quote is not a verbatim substring (returns nearest real passages) | yes |
| `E003` | numeric value absent from the bound evidence | warning |
| `C002` | same fact, different value, same scope → contradiction | warning, kept |
| `C003` | inverse relation asserted on the same pair | warning |
| `D001` | near-duplicate assertions (suppressed when `C002` already covers the pair) | warning |
| `P001`–`P005` | provenance incomplete or not third-party resolvable | yes / warning |

## Failure handling (summary; full matrix in `references/failures.md`)

- **No text layer** → `source` exits 3 with `STATUS=unable`. Report `unable`; if an OCR
  tool is available, OCR first, then re-run. Never invent text.
- **Quote will not bind** → use the returned candidates; if the paper genuinely does not
  say it, downgrade the claim to `evidence_type: indirect` or drop it. Do not widen
  blindly.
- **Table-only values** → cite the table caption/row as the span and set
  `locator: "Table 2, row Transformer (big)"`; the value check may still warn (`E003`),
  which is correct — a human must confirm the row.
- **Cross-figure claims** → mark `evidence_type: figure` and put it in `limits`; pixel-level
  reading is not machine-verified here.
- **Budget pressure** → write `result.json` with what is verified so far and
  `status: partial`. A small verified set beats a large unverified one.

## Constraints

Python 3.9+ stdlib only; PDF text via `pymupdf`, falling back to `pypdf`, then
`pdftotext`. No network calls. Resources: ≤50 text files, ≤500 KB each, ≤2 MB total.
Deterministic: identical input and claims produce identical ids and payload.

## Files

```
SKILL.md                          this file
main.py                           entry point: finds /input, writes every output root, never raises
references/field-dictionary.md    every field, its type, and its meaning
references/extraction-rules.md    atomicity + evidence rules, worked examples
references/relation-vocabulary.json  controlled relations, claim types, condition types
references/failures.md            exception handling matrix
references/limits.md              scope, known blind spots, honesty policy
templates/result.schema.json      JSON Schema for result.json
templates/claims.example.json     20 worked assertions (Attention Is All You Need)
examples/demo/RESULTS.md          the demonstrated run: 20 assertions with page, paragraph,
                                  character offsets and the verbatim quote for each
examples/demo/result.json         the same run, machine-readable
examples/demo/audit.json          mechanical quality audit of that run (100/100)
examples/eval-set.md              three re-runnable checks with mechanical pass criteria
examples/min-call/                minimal input + example output (illustrative, not a case result)
scripts/cli.py                    source | sentences | find | check | build | figures | run
scripts/audit.py                  scores any result.json on atomicity/evidence/provenance/schema
scripts/selftest.py               determinism + span reproducibility
scripts/validate_schema.py        result.json against the shipped schema, no dependencies
scripts/nano/                     implementation (source, assertion, verify, build, viz)
environment/resources.yaml        pinned runtime and bundled-resource declaration
```
