# Troubleshooting

Problems that cost more than 15 minutes to diagnose while building this archive, with their fixes.
Grouped by area. Add an entry whenever a problem costs more than 15 minutes.

## Setup & environment

### 1.1 `ocrmypdf`/OCR fails with `WinError 2`
**Problem:** `02_extractor.py` prints `OCR failed on <file>: [WinError 2] The system cannot find the file specified` for every scanned PDF.
**Cause:** `ocrmypdf` is not installed, and Tesseract (which OCR needs) is not on `PATH` on this machine.
**Fix:** Tesseract was already installed at `C:\Program Files\Tesseract-OCR\tesseract.exe`. Instead of installing `ocrmypdf` + Ghostscript, the extractor now falls back to rendering pages with PyMuPDF at 300 dpi and OCR-ing them with `pytesseract` (`pip install pytesseract`), resolving the Tesseract binary from `PATH` or the standard install location.

### 1.2 One crashing page kills a whole OCR run
**Problem:** OCR of a scanned PDF aborted with `TesseractError: (3221225477, '')` (0xC0000005 access violation).
**Cause:** Tesseract crashed on a single bad page, and the exception propagated.
**Fix:** `ocr_pdf_pages()` wraps each page in `try/except`, records an empty string for a failed page and continues. Verify the affected page manually afterwards.

## Dependencies & models

### 2.1 No `GEMINI_API_KEY` in any `.env`
**Problem:** `03_ai_formatter.py` refused to run: no Gemini key in the environment or any `.env` file.
**Cause:** The key lives in the user's exported provider configuration (`apis_config.json` under `Downloads`), not in the env files (which hold OpenRouter/Groq/NVIDIA/Cloudflare keys instead).
**Fix:** Load it at run time without persisting it: `$cfg = Get-Content apis_config.json -Raw | ConvertFrom-Json; $env:GEMINI_API_KEY = $cfg.llm_providers.gemini_google_ai_studio.api_key`. Never write the key into the repo; `.env` is git-ignored.

### 2.2 Gemini returns `503 UNAVAILABLE`
**Problem:** Many documents failed with `503 UNAVAILABLE ... This model is currently experiencing high demand`.
**Cause:** Transient capacity on `gemini-2.5-flash` (it also 503s on newer models at peak times).
**Fix:** Retry with exponential backoff in `call_gemini()` (5 attempts, 15/30/45/60s waits), run the batch with a newer model (`--model gemini-3.8-flash`), and rerun; documents that still fail stay `pending_ai` and are retried on the next run.

### 2.3 `agy` CLI silently returns nothing
**Problem:** The Antigravity CLI (`agy -p "<long prompt>"`) exited 0 but produced an empty file for a 7k-char formatting prompt.
**Cause:** Long prompts are not handled reliably; short prompts ("Reply with exactly: OK") worked. Stdin is not accepted as a prompt.
**Fix:** Abandoned the `agy` backend for long prompts. The formatter now rejects output shorter than 100 chars (and output without frontmatter/category) instead of saving it.

## Build & typecheck

### 3.1 DOCX tables silently dropped
**Problem:** The Vehicle Rules DOCX lost all 16 tables in extraction (18,482 chars instead of 25,710).
**Cause:** `python-docx` returns paragraphs and tables separately; the extractor only read paragraphs.
**Fix:** Render `doc.tables` as Markdown tables and append them after the paragraphs; interleave at the right rule references when formatting.

### 3.2 Image-based DOCX sent to the AI formatter
**Problem:** A Google Doc export was one scanned image (98 chars of text) but went to the formatter as if it were text.
**Cause:** No check for embedded images vs selectable text.
**Fix:** Count `word/media/*` entries in the DOCX zip; when there are images and the text is sparse (< 1000 chars), quarantine the document as `needs_review`.

### 3.3 MkDocs `--strict` aborts on configuration
**Problem:** `mkdocs build --strict` failed on the Material tags plugin (`tags_file` deprecated) and then on a nav entry pointing to `index.md#amendment-matrix`.
**Cause:** Newer MkDocs/Material versions validate deprecated options and nav anchors.
**Fix:** Drop `tags_file` from the plugin config and remove section-anchor nav entries (the section is still on the page).

### 3.4 Hugo: home page treated as a leaf bundle
**Problem:** `WARN Using index.md in your content's root directory is usually incorrect for your home page`.
**Cause:** `docs/index.md` was staged as `content/index.md`.
**Fix:** Stage it as `content/_index.md`.

## Runtime & pipeline

### 4.1 Google Drive inventory misses legacy folders (401)
**Problem:** Folders whose IDs start with `0B-` returned `401 Unauthorized`.
**Cause:** Legacy shared folders require the `resourcekey` parameter from the share link.
**Fix:** Parse `resourcekey` from each entry's href and pass it when recursing (`00_drive_inventory.py`).

### 4.2 Duplicates everywhere
**Problem:** The Drive has many copies: exact byte copies, the same document as PDF + DOCX + Google Doc, and same-content files with different names.
**Cause:** Years of ad-hoc uploads.
**Fix:** Three layers: SHA-256 exact dedup (`previous_urls`), format-duplicate grouping by normalized title stem, and manual content comparison (similarity of extracted text) for differently-named copies. The registry records duplicates with `duplicate_of` instead of formatting them twice.

### 4.3 Long background runs time out with no output
**Problem:** A 4-hour formatter run was killed with no log output.
**Cause:** Python buffers stdout when redirected to a file, and large manuals take hours.
**Fix:** Run with `python -u`, cap batch size with `--max-chars`/`--limit`, and leave the giant manuals for dedicated runs.

### 4.4 PowerShell quoting mangles inline Python
**Problem:** `python -c "..."` failed with `SyntaxError: unterminated string literal` when the snippet contained nested quotes.
**Cause:** PowerShell consumes the inner quotes.
**Fix:** Put non-trivial snippets in a `.py` file and run the file.

### 4.5 CRLF churn on Windows
**Problem:** Every `git add` warns `LF will be replaced by CRLF`.
**Cause:** `core.autocrlf` on Windows.
**Fix:** Commit a `.gitattributes` normalizing text to LF (and `.ps1` to CRLF).

### 4.6 Chunk-assembled documents: duplicate footers, missing parts
**Problem:** The Sikkim Municipalities Act file was assembled from ~17 independently formatted chunks: 15 `## References & Source Attribution` footers mid-document, sections out of order, and only ~40% of the Act present (54 of 390 section starts).
**Cause:** Parallel workers each formatted a slice with its own footer, and the slices were concatenated without a coverage check.
**Fix:** (1) Safety net: `08_postprocess.py` `dedupe_footers()` keeps only the final attribution footer and drops earlier ones (16 removed archive-wide). (2) Real fix: rebuild in one coherent sequential pass from the clean extracted text and verify coverage (heading count per section number). Never assemble independently formatted chunks into one rule file.

### 4.7 PDF margin titles cropped at the page edge
**Problem:** From section ~163 on, the Act's margin section titles are physically cropped in the PDF (left column cut off): fragments like `tice of stoppage of water-` / `pply.`, `ovision for fire hydrants.`, and `ansitory provision.` precede the section-number line.
**Cause:** The Gazette PDF page crop truncates the left margin column; only suffixes of the titles survive in the text layer.
**Fix:** Reconstruct deterministically: Contents titles where available (sections 1–162); otherwise complete the fragment (suffix/fragment token matching against known title vocabulary, suffix-validation against titles from earlier drafts, then a reviewed manual-completion table). Verify ambiguous cases (e.g. `arge.` = *charge.* vs *charges.*) against rendered PDF pages and body context. Some titles are absent entirely in the source (section 216) — mark them explicitly instead of inventing text.

### 4.8 TOC page numbers vs rule/para ranges
**Problem:** Contents pages carried paging (`- Preface – 3`, page columns in TOC tables, CPWD lines ending `...works 144`), but naive trailing-number stripping would also eat legitimate endings (`Dated:28/04/97`, `Form II (see Rule 133`, SMFR's **Rules** column `1 - 4`, CSMOP's **Para No.** column `2-3`).
**Cause:** TOC entries, dates, clause references and rule ranges all end in numbers.
**Fix:** `strip_toc_pages()` in `08_postprocess.py` applies Contents-region-only rules: drop a table's last column only when its header is page-like or ≥80% of rows end in bare page numbers; strip dash-separated trailing numbers; strip plain trailing numbers only when ≥50 and not preceded by Rule/Para/Section/Clause/No./date fragments; drop dot-only leader lines. Contents-internal PART/CHAPTER headings do not end the region. Sweep removed 306 page numbers; rule/para ranges and dates verified intact afterwards.

## Registry & state

### 6.1 Concurrent writers lose `state.json` updates
**Problem:** Updating the registry while a formatter run was writing it risked lost entries.
**Cause:** Read-modify-write with no locking.
**Fix:** Serialize registry updates: never mark documents while a formatting run is active; do the marks after it finishes (or in a separate script the run does not use).

### 6.2 Hash-identical mirrors at other portals
**Problem:** The SFC portal PDF (`sfc.sikkim.gov.in/otherdoc/...pdf`) looked like a new download, but was byte-identical to the Drive copy of the Municipalities Act.
**Cause:** Government portals re-host the same Gazette PDFs that circulate on Drive.
**Fix:** Compare SHA-256 before extracting/formatting anything from a new URL. Equal hash ⇒ register as `duplicate_of` the canonical entry (with its own `local_path`/`extracted_path` kept for provenance); never reformat the same bytes twice.

### 6.3 Pseudo-edits that never executed
**Problem:** Several `08_postprocess.py` edits were drafted as text but never actually applied — the script silently lacked the new `dedupe_footers` logic while reports claimed otherwise.
**Cause:** Tool-call-shaped text in a message is not a tool call; nothing ran.
**Fix:** After every edit, verify it landed (`grep`/`Select-String` for the new symbol) before running the sweep. Treat unverified edits as not done.

---

*Last updated 2026-12-18. Add an entry whenever a problem costs more than 15 minutes to diagnose.*
