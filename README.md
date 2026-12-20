# Sikkim Government Rules Archive

A version-controlled, searchable Markdown archive of Government of Sikkim rules and core Central Government of India reference rules, with a reproducible ingestion, formatting and validation pipeline.

The archive collects statutory rules, codes, manuals, gazettes and amendments (SFR, SGSR, SPWD Code & Manual, LFA Act & Rules, GFR, FR & SR, CCS Rules, CGA manuals and more) as verbatim British English Markdown with strict YAML frontmatter, controlled taxonomy, inline amendment markers and automated index generation. The same source tree is published as a Hugo site (pure `hugo-book` base theme) on GitHub Pages; a MkDocs Material configuration is retained as an alternate static build.

[![Validate archive](https://github.com/phuchungbhutia/sikkim-rules-pipeline/actions/workflows/validate.yml/badge.svg)](https://github.com/phuchungbhutia/sikkim-rules-pipeline/actions/workflows/validate.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)

**Repository:** <https://github.com/phuchungbhutia/sikkim-rules-pipeline>
**Live site (GitHub Pages):** <https://phuchungbhutia.github.io/sikkim-rules-pipeline/>

## Table of contents

- [Overview](#overview)
- [Features](#features)
- [Tech stack](#tech-stack)
- [Project file structure](#project-file-structure)
- [Prerequisites](#prerequisites)
- [Quick start](#quick-start)
- [Deployment workflow](#deployment-workflow)
- [Scripts reference](#scripts-reference)
- [Git commit commands](#git-commit-commands)
- [Tutorials & use cases](#tutorials--use-cases)
- [Resources](#resources)
- [GitHub stats](#github-stats)
- [Contributing](#contributing)
- [License](#license)
- [Contact & support](#contact--support)
- [Acknowledgments](#acknowledgments)
- [Self-assessment](#self-assessment)

## Overview

Government rules are scattered across Drive folders, gazette scans and department websites, in formats ranging from clean DOCX to multi-column scanned PDFs, often with several copies of the same document. This project turns that pile into a single auditable archive:

- **Ingest** every file from the shared Google Drive folder or from government portals, deduplicated by SHA-256 and by format.
- **Extract** text from PDF (digital or scanned), DOC/DOCX, HTML and images, stripping page numbers and running headers, quarantining unusable scans.
- **Format** each document verbatim into British English Markdown with frontmatter, a metadata citation table, canonical rule anchors and amendment links.
- **Validate** deterministically (frontmatter, taxonomy whitelist, `<details>` balance, orphaned amendments, US-spelling warnings).
- **Index** the result into a master index, amendment matrix, category/tag indexes, changelog and `llms.txt`, and **publish** it as a static site.

The archive currently holds 73 formatted rule documents across six categories (plus duplicates and skipped fragments recorded in the registry).

## Features

- **Six-stage pipeline** (`scripts/00`–`08`) from Drive inventory to published site.
- **Deterministic post-processing** (`scripts/08_postprocess.py`, run automatically after every format/save and sweepable over the archive): strips TOC page numbers (dot-leader tails, trailing dash numbers, and whole page columns in Contents tables — Contents regions only, so rule/para ranges and dates in headings are preserved), splits inline enumerations and notes onto their own blocks, splits headings merged with body text, and removes duplicate mid-document attribution footers left by chunked formatting. Flattened-table and residual-enumeration lints are reported for follow-up.
- **Content deduplication** at three levels: exact bytes (`previous_urls`), same title in another format (`drive_duplicates.json`), and same document under a different name (`duplicate_of` in `state.json`).
- **Verbatim formatting contract** (`config/ai_prompts.md`, `FORMATTING_BRIEF.md`): no summarising, no truncation, British spellings preserved, tables preserved and stitched across pages, only unmistakable OCR errors fixed.
- **Dual amendment handling**: amendments are separate files linked via `amends`; the base rule gets `★` markers and `<details>` blocks with the previous text.
- **Controlled taxonomy** (`config/taxonomy.yaml`): 6 categories and ~40 tags; the validator hard-fails on anything outside the whitelist.
- **Deterministic QA gate** (`scripts/05_validate.py`) and **deterministic indexing** (`scripts/04_build_index.py`).
- **Interactive ingestion UI** (`scripts/app_ingest.py`, Gradio): Scan → Preview → Edit → Approve & Save.
- **Two static sites from one source**: Hugo + `hugo-book` (`hugo.yaml`, the live GitHub Pages site) and MkDocs Material (`mkdocs.yml`, alternate build).
- **CI/CD**: validation on every push, Hugo deployment to GitHub Pages on `main`.

## Tech stack

| Layer | Technology |
| --- | --- |
| Language | Python 3.11+ |
| Scraping | `requests`, `BeautifulSoup4` (Drive embedded folder view, government portals) |
| Extraction | PyMuPDF, `python-docx`, Pandoc (legacy `.doc`), `markdownify`, Tesseract via `pytesseract` (scanned PDFs) |
| Formatting | Any agent/LLM following `config/ai_prompts.md`, or `google-genai` (Gemini) via `scripts/03_ai_formatter.py` |
| Validation | `PyYAML` + regex checks (`scripts/05_validate.py`) |
| Indexing | Python → `index.md`, `categories.md`, `tags.md`, `changelog.md`, `llms.txt` |
| Sites | Hugo 0.172 + `hugo-book` theme (live); MkDocs Material 9.x (alternate) |
| UI | Gradio |
| CI/CD | GitHub Actions → GitHub Pages |

## Project file structure

```text
sikkim-rules-pipeline/
├── .github/workflows/          # CI: validate.yml, pages.yml (Hugo deploy), scrape-and-build.yml
├── config/
│   ├── sources.yaml            # Government portals + the shared Google Drive folder
│   ├── taxonomy.yaml           # Controlled categories and tags (the validator's whitelist)
│   ├── ai_prompts.md           # Verbatim formatting system prompt
│   └── mcp.json                # Playwright / Docling / Filesystem / Fetch MCP servers
├── docs/                       # THE ARCHIVE (source for both sites)
│   ├── rules/<category>/*.md   # Formatted rule documents with YAML frontmatter
│   ├── index.md               # Master Index + Amendment Matrix + directory tree (generated)
│   ├── categories.md          # Category index (generated)
│   ├── tags.md                # Tag index (generated)
│   ├── changelog.md           # Audit log from state.json (generated)
│   ├── llms.txt               # AI catalog for RAG (generated)
│   └── credits.md             # Sources and disclaimer
├── scripts/
│   ├── 00_drive_inventory.py  # Crawl the shared Drive folder -> drive_inventory.json
│   ├── 01_drive_ingest.py      # Download + dedup Drive files -> state.json (pending_extract)
│   ├── 01_scraper.py          # Scrape government portals -> state.json (pending_extract)
│   ├── 02_extractor.py        # PDF/OCR/DOCX/DOC/HTML -> raw_downloads/extracted/*.txt
│   ├── 03_ai_formatter.py     # Extracted text -> docs/rules/<category>/*.md (Gemini or agy)
│   ├── 04_build_index.py      # Rebuild index.md, categories.md, tags.md, changelog.md, llms.txt
│   ├── 05_validate.py         # Deterministic QA gate (hard-fails on errors)
│   ├── 06_repair_archive.py   # Quarantine malformed rule files, reset their registry entries
│   ├── 07_hugo_stage.py       # Stage docs/ into hugo/content/ with rewritten links
│   ├── 08_postprocess.py      # Deterministic cleanup/lint of formatted Markdown (auto-run after formatting)
│   ├── app_ingest.py          # Gradio UI: Scan -> Preview -> Edit -> Approve & Save
│   ├── mark_document.py       # Mark a document done/duplicate/skipped in state.json
│   └── test_pipeline.py       # Self-check: config, syntax, validator, index builder
├── templates/                  # rule-page.md, credits.md, mkdocs.yml, civic.css
├── themes/hugo-book/           # hugo-book theme (vendored in-tree, no submodule)
├── raw_downloads/              # Git-ignored binaries; state.json IS tracked
├── hugo.yaml                   # Hugo/hugo-book configuration
├── mkdocs.yml                  # MkDocs Material configuration
├── FORMATTING_BRIEF.md         # The formatting contract for human/agent workers
├── SKILL.md                    # Operating contract of the pipeline
├── requirements.txt
├── troubleshoot.md
└── CHANGELOG.md
```

## Prerequisites

- **Python 3.11+** (tested on 3.12).
- **Hugo 0.172** (standard build; the `hugo-book` theme is vendored under `themes/`, so a plain clone works — no submodules).
- Optional, only for scanned/legacy sources: **Tesseract OCR** (`pytesseract`), **Pandoc** (legacy `.doc`).
- One of the two site stacks if you want to publish: Hugo (GitHub Pages workflow) or MkDocs Material.

> On Windows use PowerShell 7+; paths with spaces work for Python but keep clones used for CI verification in a spaceless directory.

## Quick start

```powershell
# 1. Clone (with the theme submodule) and install
git clone --recurse-submodules https://github.com/phuchungbhutia/sikkim-rules-pipeline.git
cd sikkim-rules-pipeline
pip install -r requirements.txt

# 2. Self-check the pipeline
python scripts/test_pipeline.py

# 3. Rebuild the index, then build a site
python scripts/04_build_index.py
python scripts/07_hugo_stage.py
hugo --minify            # -> public/     (or: mkdocs build --strict -> site/)

# 4. Interactive ingestion UI (optional)
python scripts/app_ingest.py    # http://127.0.0.1:7860
```

## Deployment workflow

1. **Sources are registered** in `config/sources.yaml` (portals + the shared Drive folder).
2. **Discover & download** (Drive or portals):
   ```powershell
   python scripts/00_drive_inventory.py
   python scripts/01_drive_ingest.py --folder "SFR 2025"   # or without --folder for everything
   ```
3. **Extract** (`raw_downloads/state.json` → `pending_extract` → `pending_ai`):
   ```powershell
   python scripts/02_extractor.py
   ```
4. **Format** with an agent following `FORMATTING_BRIEF.md`, the Gradio UI (`app_ingest.py`), or the bulk formatter:
   ```powershell
   $env:GEMINI_API_KEY = "<your key>"
   python scripts/03_ai_formatter.py --backend gemini --max-chars 120000
   ```
5. **Post-process, validate** (hard gate) and rebuild the index:
   ```powershell
   python scripts/08_postprocess.py --fix
   python scripts/05_validate.py
   python scripts/04_build_index.py
   ```
   (`08_postprocess.py` already runs automatically on each newly formatted document; the manual sweep applies its fixes archive-wide.)
6. **Publish**: push to `main`; the `pages.yml` workflow stages the content, builds Hugo and deploys to GitHub Pages.

## Scripts reference

| Script | Purpose | Inputs | Outputs |
| --- | --- | --- | --- |
| `00_drive_inventory.py` | Recursively inventory the shared Drive folder | Drive folder id (`sources.yaml`) | `raw_downloads/drive_inventory.json` |
| `01_drive_ingest.py` | Download and deduplicate Drive files | inventory, flags (`--folder`, `--dry-run`, `--include-format-duplicates`) | files in `raw_downloads/drive/`, `state.json`, `drive_duplicates.json` |
| `01_scraper.py` | Scrape registered portals | `config/sources.yaml` | files in `raw_downloads/<source>/`, `state.json` |
| `02_extractor.py` | Extract text from PDF/OCR/DOCX/DOC/HTML | `state.json` entries | `raw_downloads/extracted/*.txt`, updated statuses |
| `03_ai_formatter.py` | Format extracted text into rule Markdown | extracted text, `config/ai_prompts.md`, `taxonomy.yaml` | `docs/rules/<category>/*.md`, `state.json` |
| `04_build_index.py` | Rebuild all index pages | `docs/rules/**`, `state.json` | `docs/index.md`, `categories.md`, `tags.md`, `changelog.md`, `llms.txt` |
| `05_validate.py` | QA gate | `docs/rules/**`, `taxonomy.yaml` | exit code 1 on any error |
| `06_repair_archive.py` | Quarantine malformed outputs | `docs/rules/**`, `state.json` | moved files in `raw_downloads/quarantine/`, reset entries |
| `07_hugo_stage.py` | Stage content for Hugo | `docs/**/*.md` | `hugo/content/**`, `hugo/static/llms.txt` |
| `08_postprocess.py` | Deterministic cleanup + lint of formatted Markdown | `docs/rules/**/*.md` | rewritten files (`--fix`) or lint report |
| `app_ingest.py` | Interactive preview UI | pasted text / uploaded file / URL | approved rule files, `state.json` |
| `mark_document.py` | Registry helper | action + URL + path | updated `state.json` + changelog entry |
| `test_pipeline.py` | Self-check | repo | pass/fail report |

## Git commit commands

```powershell
git add -A
git commit -m "docs: add formatted rule"
git push
```

Commit convention: `feat:`, `fix:`, `docs:`, `chore:`, imperative subject, one logical change per commit.

## Tutorials & use cases

- **Add one rule from Drive**: `01_drive_ingest.py --folder "LFA Act & Rules"` → `02_extractor.py` → format with `app_ingest.py` → `05_validate.py` → `04_build_index.py`.
- **Audit a new amendment**: format the amendment as its own file with `amends: <BASE-CODE>`; the Amendment Matrix groups it under the parent automatically.
- **Check for duplicates before formatting**: inspect `raw_downloads/drive_duplicates.json` and compare the first 300 characters of a candidate with `docs/rules/`.
- **Publish the site**: push to `main`; the Pages workflow deploys the Hugo (hugo-book) site.

## Resources

- Sikkim Government: <https://www.sikkim.gov.in/> · Finance (FRED): <http://www.sikkimfred.gov.in/>
- Central reference: GFR 2017 (DoE) <https://doe.gov.in/>, CGA <https://cga.nic.in/>, DoPT <https://dopt.gov.in/>
- MkDocs Material: <https://squidfunk.github.io/mkdocs-material/> · Hugo: <https://gohugo.io/> · hugo-book theme: <https://github.com/alex-shpak/hugo-book>
- Troubleshooting notes: [troubleshoot.md](troubleshoot.md)

## GitHub stats

[![Commit activity](https://img.shields.io/github/commit-activity/m/phuchungbhutia/sikkim-rules-pipeline)](https://github.com/phuchungbhutia/sikkim-rules-pipeline/graphs/commit-activity)
[![Contributors](https://img.shields.io/github/contributors/phuchungbhutia/sikkim-rules-pipeline)](https://github.com/phuchungbhutia/sikkim-rules-pipeline/graphs/contributors)
[![Last commit](https://img.shields.io/github/last-commit/phuchungbhutia/sikkim-rules-pipeline)](https://github.com/phuchungbhutia/sikkim-rules-pipeline/commits/main)

## Contributing

1. Fork the repo and branch (`feat/<topic>` or `fix/<topic>`).
2. Follow the formatting contract in `FORMATTING_BRIEF.md` and the taxonomy in `config/taxonomy.yaml`.
3. Quality gate before a PR: `python scripts/05_validate.py` must exit 0 (warnings about US spellings inside official text are acceptable) and `hugo --minify` (or `mkdocs build --strict`) must succeed.
4. Check [troubleshoot.md](troubleshoot.md) first if a tool misbehaves; add an entry if you spend more than 15 minutes on a problem.
5. One logical change per PR; describe which documents were added or changed.

## License

[MIT](LICENSE) for the pipeline code and the archive formatting. The statutory texts themselves are official Government publications (Government of Sikkim / Government of India) and remain in the public domain as government works; the official printed Gazette remains authoritative.

## Contact & support

Maintainer: [@phuchungbhutia](https://github.com/phuchungbhutia) · Open an [issue](https://github.com/phuchungbhutia/sikkim-rules-pipeline/issues) for problems or corrections.

## Acknowledgments

- Government of Sikkim departments (Finance, Law, Establishment, Local Fund Audit, Roads & Bridges) whose published rules form the archive.
- Central Government of India sources (GFR, CGA, DoPT manuals).
- MkDocs Material, Hugo and the hugo-book theme by alex-shpak.

## Self-assessment

<details>
<summary>Meta-prompt checklist and assumptions</summary>

- [x] Title, tagline and description
- [x] Resolving badges (CI workflow exists; MIT license; Python 3.11+)
- [x] Repo URL and live Pages URL
- [x] Table of contents with anchor links
- [x] Overview (problem → approach)
- [x] Features naming the implementing scripts
- [x] Tech stack table
- [x] Annotated project tree (generated dirs marked)
- [x] Prerequisites (Python, Hugo with vendored hugo-book theme, optional Tesseract/Pandoc)
- [x] Quick start with real commands
- [x] Numbered deployment workflow
- [x] Scripts reference table
- [x] Git commit commands + convention
- [x] Tutorials/use cases
- [x] Resources
- [x] GitHub stats badges
- [x] Contributing (fork, contract, quality gate)
- [x] License with third-party exception
- [x] Contact/support
- [x] Acknowledgments
- [x] Assumptions: MIT licence and public visibility were applied as defaults; the live URL assumes the repo is published as `sikkim-rules-pipeline` under `phuchungbhutia`; the Pages workflow requires Pages to be enabled with "GitHub Actions" as the source.
</details>
