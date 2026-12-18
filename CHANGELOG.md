# Changelog

All notable changes to this project are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Hugo + Geekdoc site generation (`hugo.yaml`, `scripts/07_hugo_stage.py`) alongside the MkDocs Material configuration.
- GitHub Pages deployment workflow (`pages.yml`) and archive validation CI (`validate.yml`).
- `scripts/00_drive_inventory.py` and `scripts/01_drive_ingest.py` to inventory and ingest the shared Google Drive folder, with SHA-256 exact dedup, format-duplicate grouping and a cumulative duplicate report.
- `scripts/mark_document.py` to mark documents `done` / `duplicate` / `skipped` in `state.json` with changelog entries.
- `scripts/06_repair_archive.py` to quarantine rule files with malformed frontmatter and reset their registry entries.
- OCR fallback in `02_extractor.py` (PyMuPDF render + Tesseract) for scanned PDFs when `ocrmypdf`/Ghostscript are unavailable.
- Retry-with-backoff and output guards in `03_ai_formatter.py` (empty output, missing frontmatter or category are rejected instead of saved); size filters `--max-chars` / `--min-chars`; `--exclude` / `--only` / `--limit`.

### Changed
- `03_ai_formatter.py` is backend-agnostic (Gemini SDK or the `agy` CLI) and stores output under the frontmatter category path.
- DOCX extraction now renders tables as Markdown (`02_extractor.py`, `app_ingest.py`) instead of dropping them.

### Fixed
- Duplicate filename/format handling in Drive ingest (Google Docs exported with the right extension; `Gazette No. 66` slug grouping).
- MkDocs `--strict` failures with current MkDocs (deprecated `tags_file`, nav anchor to a section).
- Hugo home page staged as `_index.md` (avoids the leaf-bundle warning).

### Archive
- 37+ rule documents formatted and validated (SFR 2025, LFA Act 2012, LFA Rules 2014, Vehicle Rules 2025, FRBM Act 2010, PSC Regulations 1986, Service Rules 1974, Conduct Rules 1981, Discipline & Appeal Rules 1985, Leave Rules 1982, Pension Rules 1990, Establishment Rules 1974 compilation, Revised Pay Rules 1998/2009, Allowances 2009, Confidential Roll Rules 1976, Advancement Grade Rules 1999, STA 1980, and more) plus the 2026 amendment to SFR 2025.
