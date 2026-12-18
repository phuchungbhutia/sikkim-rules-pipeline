# Formatting Brief — Sikkim Rules Archive (for agent workers)

Project root / workdir: `D:\Projects\Default Project\sikkim-rules-pipeline` (Windows, PowerShell).
Read this whole file first. Then do exactly the assigned documents.

## Where the sources are

`raw_downloads/state.json` is the registry. Each entry is keyed by the Drive URL and has:
`link_text` (file name), `extracted_path` (extracted text to format), `status`, `drive_folder`, `hash`.
Find your assigned document by `link_text`, read its `extracted_path` text file (use the read tool,
in slices if long), and note its URL key for the state update.

Do NOT re-download or modify anything under `raw_downloads/drive/` or `raw_downloads/extracted/`.

## What to produce

One Markdown file per assigned document, at:
`docs/rules/<category>/<rule_code-slug>-<title-slug>.md` (lowercase, hyphens; keep it readable, no truncation).
`<category>` must be one approved category id from `config/taxonomy.yaml`.

Template (see `templates/rule-page.md`):

```markdown
---
title: "<Exact Official Title>"
rule_code: "<SHORT-CODE>"
jurisdiction: "Sikkim"            # or "Central-India"
department: "<issuing department>"
category: "<approved category id>"
tags: [<approved tags only>]
document_type: "<Base Rule|Amendment|Gazette|Manual|Code|Circular|Office Memo|Act>"
status: "<Active|Amended|Superseded|Repealed>"   # "Draft" is only for partially formatted docs
notification_no: "<no or null>"
notification_date: "<YYYY-MM-DD or null>"
effective_date: "<YYYY-MM-DD or null>"
supersedes: "<code or null>"
superseded_by: null
amends: null
source_url: "<the Drive URL key>"
ocr_applied: false
last_verified: "2026-12-17"
review_notes: "<what you normalised, what stayed as printed, any source truncation>"
---

# <Title>

| Metadata | Details |
| :--- | :--- |
| **Rule Code** | `<code>` |
| **Department** | <department> |
| **Notification No.** | <...> |
| **Effective Date** | <...> |
| **Status** | `<Active>` |
| **Official Source** | [Download Official Copy](<source_url>) |

---

<verbatim body>

---

## References & Source Attribution
- **Issuing Authority:** <...>
- **Official URL:** <<source_url>>
- **Last Verified:** 2026-12-17 (OCR applied: `false`)
- **Disclaimer:** Unofficial Markdown archive. The official printed Gazette or authoritative departmental copy remains final.
```

## Non-negotiable content rules

1. **Full verbatim text.** Never summarise, truncate or drop annexures/schedules/forms/signatures/imprint lines.
2. **British English as printed.** Do not convert spellings. Fix only unmistakable OCR character errors
   (e.g. `Ru1e`->`Rule`, `sub-ru1e`->`sub-rule`, `re liable`->`be liable`). Record normalisations in `review_notes`.
3. **Strip repeating page artifacts** (standalone page numbers, running headers/footers repeated on most pages),
   but keep Gazette issue headers (date, issue no.) in the metadata table/body once.
4. **Tables:** every schedule/fee table as a valid Markdown table. Merge multi-page tables; drop repeated
   page-break header rows. Where the PDF's multi-column layout fragmented a form's header, reconstruct
   the columns in likely reading order and say so in `review_notes`; never invent content.
5. **Rule anchors:** `### Rule N: Heading {#rule-N}` (use `{#section-N}`, `{#regulation-N}`, `{#article ...}`
   for acts/regulations). Keep the source's own numbering quirks as printed (`. `, `0.`, `a.`, `i.` markers);
   if numbering is irregular, preserve it and use title-based anchors to stay unique.
5a. **Block structure:** every enumeration marker (`(i)`, `(ii)`, `(1)`, `(2)`, `(a)`, `(b)`, `Note 1 :-`,
   `Note 2 :`) starts its own block/line - never glue numbered sentences into one paragraph. Nested markers
   stay inside their parent item. `scripts/08_postprocess.py` enforces this after formatting.
5b. **Tables for tabular matter:** schedules, registers, forms, rate/life tables and any grid of values must
   be valid Markdown tables even when the extraction flattened them; keep printed reading order when columns
   are uncertain. **Contents/TOC:** page numbers are irrelevant - drop dot leaders and page numbers.
6. **Amendments:** an amendment is its own file (`document_type: Amendment`, `amends: <BASE-CODE>`).
   In the base rule, prefix amended headings with `★`, add `> **★ [Amended]:** ...` and wrap replaced text
   in `<details><summary>Previous text before amendment</summary>...</details>`.
7. **Never touch other files.** Only write the files you were assigned. Do not run git commands.

## Old-print quirks you will meet

- Defined terms were bold in the original and land on their own lines (e.g. `average emoluments`) — inline them.
- `0.`/`1.`/`2.` often stand for `(1)`/`(2)`/`(3)`; `a.`/`b.` for `(a)`/`(b)`. **Keep as printed.**
- Backticks before amounts often stand for the ₹ glyph: replace `` `5,000/- `` with `₹5,000/-` and note it.
- `s` at end of words is often lost (`Government Servant s` = `Government Servant's`) and `„x‟` quotes are
  German-style OCR of “x”. Fix only when unmistakable; note in `review_notes`.

## Duplicate policy

The Drive has many duplicates in different guises. Before formatting, compare the first ~300 characters of your
source with already-formatted files in `docs/rules/` (`grep` for a distinctive phrase) and with other registry entries.
If it is the same document as an existing formatted file, do NOT format it again:
`python scripts/mark_document.py duplicate "<source_url>" "<canonical_source_url>"` and stop.

## QA and state update (mandatory, per document)

1. `python scripts/05_validate.py` from the project root. Fix every `[ERROR]` in YOUR files.
   `[WARN]` about US spellings found in the official text are acceptable (leave the text verbatim).
2. `python scripts/mark_document.py done "<source_url>" "<relative path of md>"` (forward slashes are fine).
3. Never mark a document done unless its file is complete and validates.

## Taxonomy quick reference (full lists in config/taxonomy.yaml)

Categories: `finance-accounts`, `service-personnel`, `pension-benefits`, `works-procurement`,
`local-bodies-rti`, `central-govt-reference`.
Common tags: `sikkim`, `central-india`, `base-rule`, `amendment`, `gazette`, `office-memorandum`,
`circular`, `manual`, `code`, `act`, `financial-rules`, `audit`, `budget`, `procurement`, `works`,
`service-conditions`, `leave`, `discipline-appeal`, `conduct`, `pension`, `gpf`, `travelling-allowance`,
`medical-attendance`, `rti`, `local-bodies`, `active`, `amended`, `superseded`, `repealed`,
`ocr-processed`, `contains-tables`. Use only tags from the whitelist.
