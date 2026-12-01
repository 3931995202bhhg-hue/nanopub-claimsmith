# Example output — ILLUSTRATIVE ONLY, NOT A CASE RESULT

> This file demonstrates the **shape** of `result.json` for the two-claim example in
> this directory. It is abbreviated (fields elided with `...`) and must not be read as
> a result for any official case. Run the commands below on a real PDF to produce a
> real result.

## Commands

```bash
# 1. canonical text
python scripts/cli.py source --pdf examples/min-call/paper.pdf --out /app/work/source.json

# 2. bind + build
python scripts/cli.py build --source /app/work/source.json \
    --claims examples/min-call/claims.json --out /app/output \
    --case-id example-min-001

# 3. prove it
python scripts/selftest.py examples/min-call/claims.json /app/output
python scripts/validate_schema.py /app/output/result.json
```

## Expected output (excerpt)

```json
{
  "case_id": "example-min-001",
  "skill": { "name": "nanopub-claimsmith", "version": "1.0.0", "schema_version": "1.0.0" },
  "status": "success",
  "status_reasons": ["all assertions verified"],
  "task": { "question": "What BLEU score does the Transformer (big) reach …", "answers": [] },
  "nanopublications": [
    {
      "nanopub_id": "nanopub:sha256:…",
      "assertion": {
        "assertion_id": "assertion:sha256:…",
        "text": "The Transformer (big) achieves 28.4 BLEU on the WMT 2014 English-to-German translation task.",
        "claim_type": "empirical_numeric",
        "subject": { "name": "Transformer (big)", "type": "model" },
        "relation": "achieves",
        "object": { "name": "BLEU score", "value": 28.4, "unit": "BLEU", "role": "metric_value" },
        "polarity": "affirms",
        "hedge": false,
        "conditions": [{ "type": "dataset", "text": "WMT 2014 English-to-German" }],
        "quantities": [{ "name": "BLEU", "value": 28.4, "unit": "BLEU" }]
      },
      "provenance": {
        "paper": { "title": "Attention Is All You Need", "year": 2017,
                   "source": { "source_id": "sha256:…", "normalisation": "nfkc+vocab-dehyphen+ws-collapse@2" } },
        "evidence": [{
          "quote": "On the WMT 2014 English-to-German translation task, the big transformer model …",
          "page": 8,
          "paragraph": 5,
          "page_char_start": 1086,
          "page_char_end": 1477,
          "verified": true,
          "evidence_type": "direct",
          "locator": "Section 6.1"
        }]
      },
      "pubinfo": { "creator": "agent:deepseek-harness", "status": "supported",
                   "confidence": { "level": "high", "basis": "verbatim span", "n_evidence": 1,
                                   "all_spans_verified": true } }
    }
  ],
  "verification": {
    "counts": { "assertions": 2, "errors": 0, "warnings": 0 },
    "coverage": { "n_assertions": 2, "n_with_verified_evidence": 2, "evidence_rate": 1.0 }
  },
  "uncertainty": [],
  "limits": ["coverage is assertion-scoped, not paper-scoped …"],
  "run": { "created_at": "…", "inputs": { "case_id": "example-min-001" } }
}
```

The two claims share one sentence, so both assertions point at the same span — that is
expected when one sentence states a value and a margin. The claim texts differ, so the
assertion ids differ; if you instead emitted the same assertion twice, `D001` would warn.
