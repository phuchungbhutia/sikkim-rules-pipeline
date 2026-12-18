# Sikkim Rules Pipeline

Version-controlled, searchable Markdown archive of Government of Sikkim rules
(SFR, SGSR, SPWD Code & Manual, LFA rules, Gazettes) and core Central
Government of India reference rules (GFR 2017, FR & SR, CCS Rules, CGA Manuals),
published via Material for MkDocs.

See [`SKILL.md`](SKILL.md) for the full operating contract, and
[`config/ai_prompts.md`](config/ai_prompts.md) for the verbatim parsing rules.

## Quick start

```bash
pip install -r requirements.txt
python scripts/test_pipeline.py
export GEMINI_API_KEY="your-key-here"   # Windows PowerShell: $env:GEMINI_API_KEY="..."
python scripts/app_ingest.py            # http://127.0.0.1:7860 — Scan → Preview → Approve & Save
```

Google Drive source (most material lives in the shared folder
“Act, Rules & Manuals”, incl. duplicates — SHA-256 + format-duplicate dedup):

```bash
python scripts/00_drive_inventory.py                    # recursive inventory (717 files at last crawl)
python scripts/01_drive_ingest.py --folder "SFR 2025"   # pilot one folder (--dry-run to plan only)
python scripts/01_drive_ingest.py                       # all pipeline-supported files
```

Unattended (CI / bulk):

```bash
python scripts/01_scraper.py      # discover + SHA-256 dedup → raw_downloads/state.json
python scripts/02_extractor.py    # PyMuPDF / OCR / python-docx / pandoc / markdownify
python scripts/03_ai_formatter.py # gemini-2.5-flash → docs/rules/<category>/*.md
python scripts/05_validate.py     # QA gate (hard-fail)
python scripts/04_build_index.py  # index.md, categories.md, tags.md, changelog.md, llms.txt
mkdocs build --strict
```

> `raw_downloads/*` binaries are git-ignored; only `raw_downloads/state.json` is tracked.
> OS tools for scanned PDFs / legacy `.doc`: `ocrmypdf`, `tesseract-ocr`, `pandoc`
> (e.g. `sudo apt install ocrmypdf tesseract-ocr pandoc` on Linux; on Windows use
> Tesseract + Pandoc installers and ensure they are on `PATH`).
