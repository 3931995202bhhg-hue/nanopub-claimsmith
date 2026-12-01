# Demo — 20 assertions from *Attention Is All You Need*

Fully reproducible from the public paper. No prepared answers: `claims.json` is an
extraction, and every quote in it is checked against the PDF at build time.

## Run it

```bash
cd <submission root>

# 1. fetch the exact version the offsets were verified against (fails loudly on drift)
python examples/demo/fetch_paper.py

# 2. copy the claims next to the PDF (reproduce.py reads a directory)
cp examples/demo/claims.json examples/demo/paper.pdf .   # or point --input at examples/demo

# 3. full pipeline: source -> build -> selftest -> schema -> figures
python src/reproduce.py --input examples/demo --out results
```

Expected: `STATUS=success assertions=20 errors=0 warnings=1`, `ALL CHECKS PASSED`,
`SCHEMA VALID`, and `results/figures/anchor-p8.png` showing the 41.0/41.8 sentences boxed
on the original page.

## What the one warning is

`C002`: the abstract and Table 2 give **41.8** BLEU for WMT 2014 English→French, while
§6.1 gives **41.0** for the same configuration. Both spans are verbatim, so both
assertions are kept and the contradiction is reported. This is an authentic property of
the paper, not an extraction artefact — open `results/figures/anchor-p1.png` and
`anchor-p8.png` and read the two sentences.

## Files

| File | Role |
|---|---|
| `fetch_paper.py` | downloads `1706.03762v7`, verifies sha256 `bdfaa68d…2df697` |
| `claims.json` | 20 authored assertions (also shipped as `templates/claims.example.json`) |
| `paper.pdf` | not redistributed; created by step 1 |

## Why the PDF is not bundled

Redistributing the preprint is a licence question we do not need to raise: the fetch step
pins the exact bytes by hash, which is a stronger guarantee than shipping a copy — it
proves the demo ran against the published version.
