# Failure handling matrix

Every row names how the condition is **detected** (a machine signal, not a feeling), what
the skill does automatically, and what the agent must still decide. The governing rule:
a partial, honestly-labelled result beats a complete-looking one built on guessed text.

| # | Condition | Detected by | Automatic behaviour | Agent action | Reported as |
|---|---|---|---|---|---|
| F1 | Scanned PDF, no text layer | all extract backends return <40 chars/page → `NoTextLayer` | `source` exits 3, writes nothing | OCR first if an OCR tool exists, then re-run `source`; else stop | `status: unable`; reason "no text layer" |
| F2 | PDF missing / unreadable | `run` finds no `*.pdf`, or all backends raise | writes a minimal `result.json` with empty nanopublications | Report the missing input; never substitute another paper | `status: unable` |
| F3 | Paper accessible but text garbled (bad encoding, two-column bleed) | huge single paragraph, many non-word tokens, `low_text` pages | keeps the page, adds an extraction warning to `source.warnings` and `limits` | Do not force claims from garbled regions; cite only clean spans | `partial` + warning |
| F4 | Quote does not bind (`E001`) | `page_text.find(quote) < 0` | returns the 3 closest real passages with offsets and scores | Re-quote verbatim from a candidate, or mark `indirect`, or drop | `partial` until fixed |
| F5 | Quote binds but is too short/long | length gate (25–600) | `E001` with the measured length | Choose the sentence that entails the claim on its own | `partial` until fixed |
| F6 | Value only in a table | `E003`: number absent from span | keeps the claim, warns | Cite the table row/caption, set `locator`, set `evidence_type: table`; leave the warning visible | `success` with warning + `uncertainty` |
| F7 | Value only in a figure | agent marks `evidence_type: figure` | not machine-verifiable; echoed to `uncertainty` | Say the value was read off a plot and cannot be pixel-verified; add to `limits` | `partial` if the claim depends on it |
| F8 | Evidence for one claim spans a page break | quote not found on declared page; found on neighbour | `E001` naming the page where it was found | Quote the part on one page; or emit two evidence entries, one per page | resolved or `partial` |
| F9 | No supporting span exists at all | zero bindings after repair attempts | claim kept with `pubinfo.status: unverified`, `uncertainty.kind: no_evidence` | Either downgrade to `indirect` with the nearest contextual span, or delete the claim and say so | `partial` |
| F10 | Assertion conflicts with its own evidence | relation/polarity disagrees with the span wording | linter `A018`/`C001`; conflict detector `C002` | Fix the direction/polarity, or keep both and report the contradiction | `partial` (error-level) |
| F11 | Two spans in the paper disagree (internal contradiction) | `C002` same subject+relation+object+scope, different values | keeps both, warns, does not pick a winner | Report both in `task.answers`/`uncertainty` with both locators | `success` + `uncertainty` |
| F12 | Required contract field missing | `build` echoes `output_contract`; missing keys appear in `contract` | result still written | Fill from the material; if the material does not state it, write `null` and add a `limits` line | `partial` |
| F13 | Provenance incomplete (`P001`–`P005`) | title/authors/year/identifier gate | blocking for the missing mandatory three | Get them from page 1; if truly absent, say so in `limits` rather than inventing | `partial` |
| F14 | Vocabulary gap — no relation fits (`A007`) | relation not in vocabulary | error names the allowed set | Usually a sign the assertion still contains two facts — split it first, then pick | `partial` until fixed |
| F15 | Run ends under budget pressure | `status` not `success` when time/requests run out | `result.json` written with what is verified | Save early, label `partial`, list which claims are unbound | `partial` |
| F16 | Task asks for something outside the material | question not answerable from cited spans | no fabricated answer | Return `refused` with the reason, or answer only the supported part | `refused` / `partial` |
| F17 | Duplicate assertion emitted twice | `D001` jaccard ≥ 0.85 (suppressed if `C002` covers the pair) | warns | Merge spans into one assertion | `success` + warning |
| F18 | Non-UTF-8 / broken resource files | `read_json` raises | CLI fails loudly, non-zero exit | Fix the encoding; the skill will not silently skip a malformed file | hard failure |

## Status decision table

| Situation | `status` |
|---|---|
| every assertion bound + no error-level problem | `success` |
| some assertions unbound, or any error-level problem | `partial` |
| material unreadable (F1, F2, F18 upstream) | `unable` |
| out-of-scope request (F16) | `refused` |

`status` is a promise about verifiability, not about effort. `success` with an unbound
assertion is a false statement, so the build downgrades it automatically.

## Budget policy

The platform budget is 64 model requests / 900 s / 16k tokens per response. Priority
order when it runs short:

1. write `source.json` (cheap, enables everything else);
2. 6–10 high-value assertions with verified spans;
3. `result.json` + `assertions.csv`;
4. figures;
5. extra assertions.

Stopping after step 3 is a legitimate, honest `partial`. Stopping after step 1 is
`unable` with the source attached.
