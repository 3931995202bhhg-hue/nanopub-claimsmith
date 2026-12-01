# Question set — three re-runnable checks

Each case is a question about a fixed paper plus the assertions a correct run must produce.
Nothing here is a prepared answer to an official case: the cases point at a public paper so a
reviewer can re-run them, and the pass criteria are mechanical.

**Material for all three**: *Attention Is All You Need*, arXiv:1706.03762v7
(`sha256 bdfaa68d8984f0dc02beaca527b76f207d99b666d31d1da728ee0728182df697`).
Fetch it with `examples/demo/fetch_paper.py`, which refuses bytes that do not match that hash.

Run any case:

```bash
python scripts/cli.py source  --pdf paper.pdf --out work/source.json
python scripts/cli.py run     --input <case-dir> --out work/out    # or build with your own claims
python scripts/audit.py work/out/result.json
```

---

## Q1 — a single numeric claim (easy)

> What BLEU score does the Transformer (big) reach on WMT 2014 English→German?

**Must produce** (at least this assertion):

| field | expected |
|---|---|
| subject | `Transformer (big)` |
| relation | `achieves` |
| object | BLEU score, value `28.4`, unit `BLEU` |
| conditions | dataset `WMT 2014 English-to-German`, split `newstest2014` |
| evidence page | 1 (abstract) **and/or** 8 (§6.1) |

**Pass criteria**

1. The value is `28.4`, not `27.3` (that is the *base* model in Table 2 — mixing them up is
   the intended failure).
2. Every evidence quote is an exact substring at its recorded offsets.
3. `conditions` names the language pair; a bare "28.4 BLEU" fails.

---

## Q2 — a contradiction inside one paper (medium)

> What does the paper report for English→French, and does it agree with itself?

**Must produce** two assertions with the same subject/relation/object and the same scope:

| target | value | evidence page |
|---|---|---|
| Transformer (big), EN→FR | `41.8` | 1 (abstract), Table 2 on p.8 |
| Transformer (big), EN→FR | `41.0` | 8 (§6.1, "our big model achieves a BLEU score of 41.0") |

**Pass criteria**

1. Both values appear as separate assertions. Reporting only one is a **fail**, even though
   either is quotable.
2. The result carries a `C002` conflict warning naming both.
3. Neither assertion is silently dropped or averaged to 41.4.
4. A `limits` or `uncertainty` entry states the disagreement.

This is the case that distinguishes "summarising" from "verifying": a summary picks one
number, an evidence-bound extraction must keep both and report the conflict.

---

## Q3 — scope, hedge and direction (harder)

> Describe the model's depth and width, and what the paper claims about attention heads.

**Must produce**

| # | assertion | why it is easy to get wrong |
|---|---|---|
| a | encoder is composed of a stack of `N = 6` identical layers | the number is a symbol assignment, not a measurement; it must survive as `6` |
| b | decoder is composed of a stack of `N = 6` identical layers | the paper says "also composed of"; dropping "also" is fine, swapping encoder/decoder is not |
| c | sub-layers and embedding layers produce outputs of dimension `dmodel = 512` | the condition (residual connections) must be kept as a condition, not deleted |
| d | individual attention heads **appear** to learn different tasks | the source hedges with "appear"; presenting it as established fact is a fail |

**Pass criteria**

1. (a) and (b) are separate assertions — not one sentence with two clauses.
2. (c) keeps `512` in the assertion text *and* in the bound span.
3. (d) sets `hedge: true` and keeps the hedge wording; `claim_type` is `observational`, not
   `causal`.
4. No relation is inverted: "reducing key size hurts quality" must not become
   "quality reduces key size" (the `C003` check covers the pairwise case).

---

## How to grade any of these mechanically

```bash
python scripts/audit.py work/out/result.json --json work/out/audit.json
python scripts/selftest.py work/claims.json work/out      # determinism + span reproducibility
python scripts/validate_schema.py work/out/result.json    # contract shape
```

`audit.py` reports atomicity, evidence binding, provenance, schema, granularity and id
integrity on a 0–100 scale, computed from the result file alone — so a baseline run and a
skill run can be compared with the same instrument.
