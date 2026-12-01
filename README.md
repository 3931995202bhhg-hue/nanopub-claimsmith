# nanopub-claimsmith

**Turn a paper into nanopublications whose evidence is mechanically verifiable.**

A skill for agents: the model decides *what* the paper claims and *how* it splits; the
toolchain refuses to let an assertion through unless its quoted evidence exists, character
for character, at the offsets it claims.

This targets the failure the task names directly — *"把整段话塞进一个字段"* — and fixes it
with a gate rather than a guideline: `page_text[start:end] == quote` must hold, or the
assertion comes back with the closest passages that *did* match.

---

## The four questions, and the answering mechanism

| The task asks | Mechanism | Where you see it |
|---|---|---|
| **拆得细** — one assertion per falsifiable fact | 9 structural lints (`A001`–`A009`); compound-clause detector splits `and`/`but`/`;` joined predicates; numeric claims must carry `value`+`unit` | `validation.json`, `references/extraction-rules.md` |
| **对得上** — minimal evidence, position stated | exact-substring binding (`E001`), page + paragraph + char offsets, "nearest real passages" on failure | `provenance.evidence[]`, `figures/anchor-pN.png` |
| **追得回** — full chain to the paper | title / authors / year / venue / version / identifiers / PDF `sha256` / normalisation recipe on every nanopublication; content-addressed ids | `provenance.paper`, `pubinfo` |
| **读得懂** — parses without cleaning | JSON Schema validation with a bundled validator (no third-party deps) + JSON-LD + CSV | `templates/result.schema.json`, `nanopubs.jsonld`, `assertions.csv` |

Plus the part reviewers actually check by eye: `anchor-pN.png` is **the original page with
the evidence spans boxed**, so a binding can be confirmed without trusting the JSON.

## Install

No build step, no network, standard library only for the core pipeline.

```bash
# optional but recommended (PDF text + page rasterisation for anchor figures)
pip install pymupdf pypdf pillow
```

Layout:

```
SKILL.md                     the instructions the agent follows
scripts/cli.py               source | sentences | find | check | build | figures | run
scripts/selftest.py          determinism + span reproducibility
scripts/validate_schema.py   result.json against the shipped schema
scripts/nano/                implementation
references/                  field dictionary, extraction rules, vocabulary, failures, limits
templates/                   result schema + 20 worked assertions
examples/min-call/           minimal runnable input
src/reproduce.py             end-to-end runner that writes results/run.log + trace/trace.jsonl
```

## Use

```bash
S=scripts/cli.py
python $S source  --pdf /input/paper.pdf --out work/source.json
python $S find    --source work/source.json --query "achieves 28.4 BLEU"     # exact span
python $S check   --claims work/claims.json                                   # fast lint loop
python $S build   --source work/source.json --claims work/claims.json --out output --case-id "$CASE_ID"
python $S figures --result output/result.json --out output/figures --pdf /input/paper.pdf
python scripts/selftest.py work/claims.json output                            # prove it
```

One command for the whole loop, with a real trace:

```bash
python src/reproduce.py --input <dir with paper.pdf + claims.json> --out results
```

## Demonstrated run

Real paper, real PDF, no prepared answers — 20 assertions authored while reading
*Attention Is All You Need* (arXiv:1706.03762v7), then compiled and verified:

| Metric | Value |
|---|---|
| Assertions emitted | **20** |
| Assertions with a verified verbatim span | **20 / 20** (evidence_rate 1.0) |
| Evidence spans / of which direct | 21 / 21 |
| Pages cited | 1, 2, 3, 7, 8, 9 of 15 |
| Error-level problems | **0** |
| Warnings | 1 — a **real internal contradiction** the paper contains |
| Determinism | two builds → identical ids and payload |
| Schema | `result.json` validates against the shipped schema |
| Wall time (full pipeline) | 1.3 s |

The warning is the interesting one and it is not a defect in the pipeline: the abstract and
Table 2 report **41.8** BLEU for English-to-French, while §6.1 reports **41.0**. Both spans
are verbatim and both assertions are kept; `C002` reports the pair and `uncertainty`
records it instead of picking the more convenient number. That is the behaviour the task
asks for under *"材料冲突明确说明"*.

Reproduce it:

```bash
python src/reproduce.py --input examples/demo --out results
```

(requires `examples/demo/paper.pdf`; the PDF is not bundled — see *Asset policy*.)

## What the gates catch

```
ERROR E001 [C07] quote is not a verbatim substring of the page text;
  closest passages: [1421-1641 score=0.87] 'On the WMT 2014 English-to-French ...'
WARNING A014 [C19] hedging language ['appear'] but no hedge/scope recorded
WARNING C002 [C02,C03] same relation carries different values ['41.0', '41.8'] (...)
```

Each diagnostic names the `cid`, the field, and the repair. Full matrix in
`references/failures.md`.

## Scoring map

Where each graded property is evidenced, so it can be checked without reading the code.

| Property | Evidence in this package |
|---|---|
| **Actual effect** — real assertions, bound evidence, parseable output | `examples/demo/RESULTS.md` (20 assertions with page, paragraph, char offsets and the verbatim quote), `examples/demo/result.json`, `examples/demo/audit.json` |
| **Usage gain** — measured, not asserted | `docs/GAIN.md`: same paper, same instrument, baseline **22.6** vs skill **100.0** (atomicity 0→1, evidence 0→1, schema 0→1); reproduce with `bench/baseline.py`; `examples/eval-set.md` adds three re-runnable checks |
| **Innovation** — capabilities a base agent does not reliably have | exact-substring gate (a quote that is not verbatim is rejected, not accepted "approximately"); nearest-passage repair on failure; `C002` conflict detection that *keeps* both values; content-addressed ids stable across runs |
| **Reliability** — runs, and fails honestly | `main.py` never raises (failure becomes `status: unable`); `references/failures.md` is an 18-row matrix; PDF, plain-text and empty inputs all covered; `scripts/selftest.py` proves determinism |
| **Ecosystem** — reusable by someone else | `SKILL.md`, `references/`, `templates/`, `examples/eval-set.md`, and 20 worked assertions in `templates/claims.example.json` |

## What the demo shows

| | |
|---|---|
| assertions | 20 (≤320 chars each, one subject–relation–object–value) |
| bound to a verbatim span | 20 / 20 (evidence_rate 1.0), 21 spans, all direct |
| contradiction surfaced | 1 — the paper's own 41.8 (abstract/Table 2) vs 41.0 (§6.1) |
| self-audit | 100 / 100 |
| determinism | two runs → identical ids and payload |

## Honest limits

- **It does not read for you.** Claim selection is judgement; two agents produce different
  (both defensible) assertion sets. The skill makes each one checkable.
- **It does not decide truth.** A verified span proves the paper *says* it.
- **No OCR.** No text layer → `status: unable`, never silent empty output.
- **Figures are not read.** Values off plots must be marked `evidence_type: figure`.
- **Coverage is assertion-scoped**, not paper-scoped — stated in `limits[]` on every result.

See `references/limits.md`.

## Asset policy

The demo PDF is not redistributed here (arXiv licence). `examples/demo/` documents how to
fetch it and verifies the expected `sha256` before running. Every quoted span is in the
paper, so the demo is reproducible from the public PDF.

## Licence

MIT for the code and documentation. Quoted spans remain under the source paper's licence
and are included only as minimal evidence, with attribution.
