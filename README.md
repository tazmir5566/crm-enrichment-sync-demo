# CRM Enrichment Sync Demo

<!-- brand:cover -->
![Cover graphic for CRM Enrichment Sync Demo: navy background, the B2B Lead Warriors name in teal and a small network of connected points](docs/cover.svg)
<!-- /brand:cover -->


A **dry-run** planner that shows what would happen if enriched contact data were upserted into a CRM: which records would be created, updated, skipped, rejected, or held back as conflicts. It can apply the plan only to a **mock CRM file**.

> **Limits you should know**
> - **No real CRM is contacted or written to.** There is no HubSpot, Salesforce, GoHighLevel or Airtable client in this repository. `LiveCRM` exists only to refuse.
> - The mock CRM and incoming file are invented (`.example` domains). No client data.
> - Nothing here has been tested against a live CRM. Real systems have their own matching, validation and permission rules that this demo does not reproduce.
> - No network calls, no email sending, no credentials.

```mermaid
flowchart LR
  I[incoming.csv] --> M[Map columns<br/>mapping.json]
  M --> K{Match key<br/>email / domain}
  K -- none --> R[reject]
  K -- many CRM hits --> C[conflict<br/>never guess]
  K -- no hit --> CR[create<br/>if required fields present]
  K -- one hit --> D[Field diff + policy]
  D --> U[update<br/>blanks filled]
  D --> S[skip<br/>already current]
  D --> C2[conflict<br/>person decides]
  U --> P[(Plan)]
  CR --> P
  P -. optional .-> MK[Mock CRM copy]
```

## Quickstart

Python 3.10+, standard library only.

```bash
python -m crm_sync plan --incoming data/incoming.csv --crm data/mock_crm.json --mapping data/mapping.json
python -m crm_sync plan ... --policy newest_wins --json
python -m crm_sync apply-mock ... --out runs/mock_after.json     # writes a copy, never in place
python -m unittest discover -s tests -t . -v
```

## Conflict policies

| Policy | When values differ and the CRM field already has a value |
|---|---|
| `manual_review` (default) | Record is a `conflict`; nothing is changed |
| `crm_wins` | Keep the CRM value |
| `incoming_wins` | Take the incoming value |
| `newest_wins` | Take the incoming value only if its date is later; a missing date makes it a `conflict` |

Always true: blank CRM fields are filled; protected fields (`never_overwrite`, default `email`) are never overwritten; a match to more than one CRM record is a `conflict`, not a guess; duplicate incoming rows are skipped; conflicts, skips and rejects are never applied.

## Demo output (synthetic)

```
row  1 update   amira.khan@northwind-demo.example  fills blanks / allowed overwrites
row  2 conflict lee.park@harborworks.example       field conflicts need a person
row  3 skip     sam.ortiz@brightcart.example       already up to date
row  4 create   new.person@quietmeadow.example     no CRM match
row  5 conflict jo.nguyen@oakline-demo.example     matches several CRM records
row  6 skip     sam.ortiz@brightcart.example       duplicate of an earlier incoming row
row  7 reject   (none)                             no match key present
row  8 reject   only.name@missing.example          missing required fields for create
```

## Tests

39 tests (20 core + 13 sandbox tests in `tests/test_sandbox.py` + 6 branding and sample-output tests) cover a policy matrix with date edge cases, whitespace and Unicode values, domain-only matching, empty inputs, seeded random-input invariants (planning never mutates inputs; one decision per row; conflicts, skips and rejects write nothing; applying a row twice is a no-op), each policy, protected fields, ambiguous matches, no mutation of inputs during planning, idempotence (a second plan after applying to the mock has nothing to create or update), the refusal paths, and a check that the source contains no network or email libraries. One of them caught a real bug during development (`newest_wins` overwrote when the CRM date was blank); it is fixed and covered.

## Known limits

- Matching is exact on lower-cased email or domain. No fuzzy matching.
- Mapping is flat fields only: no lookups, picklists, associations or custom objects.

MIT licence. Part of the [B2B Lead Warriors portfolio](https://tazmir5566.github.io/tazmir5566/).

<!-- brand:start -->
## Business problem

Pushing enriched data straight into a CRM can overwrite good values, create duplicates or hide conflicts.

## Approach

Build a dry-run plan first: map fields, match records, show create, update, skip, conflict or reject for every row, and only ever apply to a mock CRM file.

## Sample output (demo)

![Demo output chart for CRM Enrichment Sync Demo on synthetic data: dry-run plan summary, with the figures listed in the table below](docs/sample-output.svg)

The same figures as text (demo, synthetic data; produced by this repository's code, mock CRM, manual_review policy):

| Measure | Value |
| --- | --- |
| Incoming rows | 8 |
| Would create | 1 |
| Would update | 1 |
| Held for a person | 2 |
| Planned action per incoming row (nothing written): create | 1 |
| Planned action per incoming row (nothing written): update | 1 |
| Planned action per incoming row (nothing written): skip | 2 |
| Planned action per incoming row (nothing written): conflict | 2 |
| Planned action per incoming row (nothing written): reject | 2 |

Regenerate the image with `python -m tools.make_sample_output`; a test fails if the committed image no longer matches what the code produces.

## Features

- Field mapping file
- Four conflict policies: manual_review, crm_wins, incoming_wins, newest_wins
- Protected fields and ambiguous-match handling
- Mock CRM adapter; the live adapter placeholder only refuses

## Test evidence

- Command: `python -m unittest discover -s tests -t . -v`
- 39 automated tests, all passing in a local run on December 8, 2026. The same command runs in GitHub Actions on every push.
- Included: tests that check the sample-output image is reproducible from the code, the cover is accessible, and the README keeps its business links.
- Limitation: Mock CRM only. Nothing here has been tested against a live CRM.

## Client benefits

- Review every proposed change before anything is written
- Conflicts go to a person, not to a guess
- Re-running the same plan is safe

These describe what the method provides on a sample, not results achieved for any client.

## Work with me

Need lead research, data cleaning or CRM-ready enrichment done carefully? [B2B Lead Warriors](https://www.b2bleadwarriors.com/) · [Contact](https://www.b2bleadwarriors.com/contact/) · [Upwork profile](https://www.upwork.com/freelancers/tazmirleadgenerationdatamining)

Upwork figures as of December 8, 2026, from an account screenshot provided by Tazmir Hossain: Top Rated Plus, 99% Job Success, $200K+ earned, 680+ total jobs (all contracts, not only completed ones), 17,500+ hours. This repository is a demonstration on synthetic data, not client work.
<!-- /brand:end -->
