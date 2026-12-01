# Field dictionary

Two schemas matter: the **claims** file you author, and the **result** file the
platform reads. Every field below is defined once, with its type and the rule that
governs it. Fields marked *derived* are computed by `build` and must not be hand-written.

## A. `claims.json`

| Field | Type | Required | Meaning / rule |
|---|---|---|---|
| `paper.title` | string | yes | Title as printed on the paper. A reviewer must be able to find the work by this string. |
| `paper.authors` | string[] | yes | Author list, in printed order. |
| `paper.year` | int | yes | Publication year (1800–2100). |
| `paper.venue` | string\|null | no | Journal/conference, as printed. |
| `paper.version` | string\|null | no | Version/preprint tag, e.g. `v7`. Distinguishes versions of the same paper. |
| `paper.identifiers` | object | recommended | `{arxiv, doi, url, pmid, isbn, …}`. At least one identifier **or** a venue is required for third-party resolvability (`P005`). |
| `task.question` | string\|null | no | The case's question, verbatim, if the case asks one. |
| `task.answers` | object[] | no | Answers pinned to evidence: `{answer, assertion_ids[], note}`. |
| `claims[].cid` | string | yes | Local handle, unique in the file. Every diagnostic names it. |
| `claims[].text` | string | yes | The assertion, ≤320 chars, one fact, no hedges dropped, no `and`-joined predicates. |
| `claims[].claim_type` | enum | yes | One of the seven types in `relation-vocabulary.json`. Drives which gates apply. |
| `claims[].subject.name` | string | yes | The measured/described entity. Must appear in `text`. |
| `claims[].subject.type` | enum | no | One of `entity_types`; helps downstream grouping. |
| `claims[].relation` | enum | yes | Must be in the controlled vocabulary (`A007` otherwise). Direction is subject → object. |
| `claims[].object.name` | string | yes | What the subject relates to. Not the same string as subject (`A019`). |
| `claims[].object.value` | number\|null | no | Machine-readable value when the object *is* a quantity. |
| `claims[].object.unit` | string\|null | no | Unit string, as printed where possible (`BLEU`, `GPU`, `days`). |
| `claims[].object.role` | enum | no | `metric_value`, `margin`, `count`, `duration`, `hyperparameter`, `complexity`, `outcome`, `behaviour`, `definition`, `structure`. |
| `claims[].polarity` | enum | yes | `affirms` \| `negates`. Must agree with the wording (`A018`). |
| `claims[].hedge` | bool | no | True when the paper itself hedges. Keep the hedge in `text`. |
| `claims[].conditions[]` | object[] | recommended | `{type, text}`. Everything that limits the claim's scope. A claim without conditions is a claim about everything. |
| `claims[].quantities[]` | object[] | conditional | `{name, value, unit}`. Required for `empirical_numeric`; each value must be stated in `text` (`A012`) and be present in the evidence (`E003`). |
| `claims[].evidence[]` | object[] | yes | At least one. `{quote, page, role, evidence_type, locator}`. |
| `claims[].evidence[].quote` | string | yes | Verbatim from canonical page text, 25–600 chars. Checked as an exact substring (`E001`). |
| `claims[].evidence[].page` | int | yes | 1-based page number. Neighbouring-page hits are reported as page errors. |
| `claims[].evidence[].role` | enum | no | `supports` (default) \| `contradicts` \| `context`. |
| `claims[].evidence[].evidence_type` | enum | no | `direct` \| `indirect` \| `figure` \| `table`. Non-direct types are echoed into `uncertainty`. |
| `claims[].evidence[].locator` | string | no | Human locator inside the page: `Section 6.1`, `Table 2 row 9`, `Figure 3 caption`. |
| `claims[].confidence` | enum | no | `high` \| `medium` \| `low`. Defaults from evidence state. |
| `claims[].confidence_basis` | string | no | *Why* the confidence is what it is (e.g. "two independent verbatim spans agree"). Prose only, never a score. |

## B. `result.json`

### Identity and status

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | Echo of the case identifier given on the command line / in `/input/case.json`. Required by the platform. |
| `skill.name`, `skill.version`, `skill.schema_version` | string | Provenance of the producer. |
| `status` | enum | `success` \| `partial` \| `unable` \| `refused`. See “status rules”. |
| `status_reasons` | string[] | One line per reason the status is not `success`. |
| `task` | object | `{question, answers[]}` — the case's question and answers pinned to `assertion_id`s. |
| `contract.declared_fields` | object | Echo of the case's `output_contract`, so a reviewer can see which fields the producer thought it had to satisfy. |

Status rules — mechanical, not editorial:

- `success`: ≥1 assertion, every assertion has ≥1 verified span, zero error-level problems.
- `partial`: assertions exist but something is unbound or error-blocked; `status_reasons` names it.
- `unable`: the material could not be read (no text layer, unreadable PDF, no PDF at all).
- `refused`: the task asks for something this skill must not do (fabricate, guess a value
  the paper does not state, or answer from outside the supplied material).

### Nanopublications

| Field | Type | Meaning |
|---|---|---|
| `nanopublications[].nanopub_id` | string | `nanopub:sha256:<32>` — content-addressed over `assertion_id` + source id. Stable across runs and machines. |
| `.assertion.assertion_id` | string | `assertion:sha256:<32>` — content-addressed over the assertion core. Two claims with the same meaning get the same id, which is how duplicates are detected. |
| `.assertion.text` | string | The normalised assertion text. |
| `.assertion.claim_type` | enum | As authored. |
| `.assertion.subject` / `.object` | object | `{name, type/value, unit, role}`. |
| `.assertion.relation` | enum | Controlled relation. |
| `.assertion.polarity` | enum | `affirms` \| `negates`. |
| `.assertion.hedge` | bool | Whether the paper hedges. |
| `.assertion.conditions[]` | object[] | Scope. |
| `.assertion.quantities[]` | object[] | Machine-readable values. |
| `.provenance.paper` | object | `{title, authors, year, venue, version, identifiers, source{…}}`. |
| `.provenance.paper.source.source_id` | string | `sha256:<pdf hash>` — ties the assertion to one exact file. |
| `.provenance.paper.source.normalisation` | string | Normalisation recipe id; a change here invalidates old offsets. |
| `.provenance.evidence[]` | object[] | Derived binding — see below. |
| `.provenance.extraction` | object | Skill identity, timestamp, method description. |
| `.pubinfo.creator` | string | `agent:deepseek-harness` or an explicit id. |
| `.pubinfo.created_at` | string | ISO-8601 UTC. |
| `.pubinfo.confidence` | object | `{level, basis, n_evidence, all_spans_verified}`. |
| `.pubinfo.status` | enum | `supported` \| `unverified` \| `contradicted` (per assertion). |
| `.pubinfo.claim_cid` | string | Back-reference to the authored `cid`, for human cross-checking. |

### Evidence binding (derived — never authored)

| Field | Type | Meaning |
|---|---|---|
| `quote` | string | The normalised span. Equal to `page_text[page_char_start:page_char_end]` **by construction**. |
| `page` | int | 1-based page. |
| `paragraph` | int | 0-based paragraph index on that page, so a human can jump inside a dense page. |
| `page_char_start` / `page_char_end` | int | Offsets into `pages[page-1].text` of `source.json`. |
| `global_start` / `global_end` | int | Offsets into the concatenated document text. |
| `verified` | bool | True only when the substring check passed. |
| `source_id` | string | Must equal `provenance.paper.source.source_id`. |
| `match.method` | string | `exact_substring` — the only method that sets `verified: true`. |
| `match.normalisation` | string | Recipe used, so the check is reproducible. |

### Verification, uncertainty, limits

| Field | Type | Meaning |
|---|---|---|
| `verification.counts` | object | `{assertions, errors, warnings}`. |
| `verification.coverage` | object | `{n_assertions, n_with_verified_evidence, evidence_rate, n_evidence_spans, n_direct_spans, direct_span_rate, pages_cited[], pages_total, page_span, claim_type_mix}`. `evidence_rate` is the headline number: fraction of assertions with a verified span. |
| `verification.problems[]` | object[] | `{code, level, claim, message, hint}` — the full diagnostic list, same content as `validation.json`. |
| `uncertainty[]` | object[] | `{claim, kind, statement}`. `kind` ∈ `no_evidence`, `indirect_evidence`, `authored_hedge`, `conflict`, `table_only`, `figure_only`. |
| `limits[]` | string[] | Plain statements of what this run does **not** establish. Mandatory honesty field: an empty `limits` on a real paper is itself a red flag. |
| `run` | object | `{created_at, skill_version, inputs{case_id, source_sha256, n_claims}}` — enough to reproduce the run. |

## C. Invariants (checked by `scripts/selftest.py`)

1. `page_text[page_char_start:page_char_end] == quote` for every span.
2. `nanopub_id` and `assertion_id` are identical across repeated runs on the same input.
3. `result.json` on disk equals a fresh rebuild of the same claims (payload fields).
4. `verification.coverage.n_assertions == len(nanopublications)`.
5. Every nanopublication carries `title`, `authors`, `year`, and an identifier or venue.
