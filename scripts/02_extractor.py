import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import fitz  # PyMuPDF
from bs4 import BeautifulSoup
from docx import Document
from markdownify import markdownify as md

STATE_FILE = Path("raw_downloads/state.json")
EXTRACTED_DIR = Path("raw_downloads/extracted")
PAGE_NUM_RE = re.compile(r"^\s*(page\s+\d+(\s+of\s+\d+)?|[-–—]?\s*\d+\s*[-–—]?)\s*$", re.I)


def strip_headers_footers(pages: list[str]) -> str:
    if len(pages) < 3:
        return "\n\n".join(pages)
    edge_counts = Counter()
    split_pages = []
    for p in pages:
        lines = [ln for ln in p.splitlines() if ln.strip()]
        split_pages.append(lines)
        if lines:
            edge_counts[lines[0].strip()] += 1
            if len(lines) > 1:
                edge_counts[lines[-1].strip()] += 1

    threshold = max(2, int(len(pages) * 0.4))
    repeating = {ln for ln, c in edge_counts.items() if c >= threshold}

    cleaned_pages = []
    for lines in split_pages:
        kept = [ln for ln in lines if ln.strip() not in repeating and not PAGE_NUM_RE.match(ln)]
        cleaned_pages.append("\n".join(kept))
    return "\n\n".join(cleaned_pages).strip()


TESSERACT_CANDIDATES = [
    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
]


def tesseract_cmd() -> str | None:
    exe = shutil.which("tesseract")
    if exe:
        return exe
    for cand in TESSERACT_CANDIDATES:
        if cand.exists():
            return str(cand)
    return None


def ocr_pdf_pages(pdf_path: Path, max_pages: int = 0) -> str:
    """OCR a scanned PDF by rendering pages at 300 dpi and running Tesseract.

    Lightweight fallback for when ocrmypdf (which also needs Ghostscript) is
    unavailable. Returns '' when pytesseract/Pillow or Tesseract are missing.
    """
    try:
        import pytesseract
        from PIL import Image
    except ImportError:
        return ""
    cmd = tesseract_cmd()
    if not cmd:
        return ""
    pytesseract.pytesseract.tesseract_cmd = cmd
    doc = fitz.open(pdf_path)
    texts = []
    for i, page in enumerate(doc):
        if max_pages and i >= max_pages:
            break
        try:
            pix = page.get_pixmap(dpi=300)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            texts.append(pytesseract.image_to_string(img))
        except Exception as e:  # one bad page must not kill the whole document
            print(f"  page {i + 1} OCR failed: {e}")
            texts.append("")
    return strip_headers_footers(texts)


def extract_pdf(pdf_path: Path) -> tuple[str, bool]:
    doc = fitz.open(pdf_path)
    pages = [page.get_text("text") for page in doc]
    joined = strip_headers_footers(pages)
    ocr_used = False

    if len(joined) < 100 * max(1, len(doc)):
        ocr_path = pdf_path.with_suffix(".ocr.pdf")
        try:
            subprocess.run(
                ["ocrmypdf", "--skip-text", "--deskew", str(pdf_path), str(ocr_path)],
                check=True,
                capture_output=True,
            )
            doc_ocr = fitz.open(ocr_path)
            joined = strip_headers_footers([page.get_text("text") for page in doc_ocr])
            ocr_used = True
        except Exception as e:
            print(f"  ocrmypdf not usable on {pdf_path.name} ({e}); trying Tesseract OCR")
            ocr_text = ocr_pdf_pages(pdf_path)
            if ocr_text.strip():
                joined = ocr_text
                ocr_used = True
            else:
                print(f"  OCR failed on {pdf_path.name}: no OCR engine available")

    return joined, ocr_used


def docx_tables_markdown(doc) -> list[str]:
    tables = []
    for table in doc.tables:
        rows = []
        for row in table.rows:
            cells = [" ".join(c.text.split()) for c in row.cells]
            rows.append("| " + " | ".join(cells) + " |")
        if rows:
            width = max(r.count("|") - 1 for r in rows)
            sep = "| " + " | ".join(["---"] * width) + " |"
            tables.append("\n".join([rows[0], sep] + rows[1:]))
    return tables


def extract_docx(path: Path) -> str:
    doc = Document(path)
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    parts.extend(docx_tables_markdown(doc))  # schedules/fees live in tables — never drop them
    return "\n\n".join(parts)


def docx_embedded_image_count(path: Path) -> int:
    import zipfile

    try:
        with zipfile.ZipFile(path) as zf:
            return sum(1 for n in zf.namelist() if n.startswith("word/media/"))
    except Exception:
        return 0


def extract_doc_legacy(path: Path) -> str:
    return subprocess.run(
        ["pandoc", str(path), "-t", "markdown"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def extract_html(path: Path) -> str:
    soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="ignore"), "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    return md(str(soup))


def main():
    if not STATE_FILE.exists():
        print("No state.json found. Run 01_scraper.py first.")
        return

    EXTRACTED_DIR.mkdir(parents=True, exist_ok=True)
    state = json.loads(STATE_FILE.read_text(encoding="utf-8"))

    for url, meta in state["files"].items():
        if meta.get("status") != "pending_extract":
            continue
        local_path = Path(meta["local_path"])
        if not local_path.exists():
            print(f"  Missing local file for {url}: {local_path}")
            meta["status"] = "needs_review"
            meta["review_notes"] = f"Local file missing: {local_path}"
            continue

        ext = local_path.suffix.lower()
        ocr_used = False
        print(f"Extracting {local_path.name}...")
        try:
            if ext == ".pdf":
                text, ocr_used = extract_pdf(local_path)
            elif ext == ".docx":
                text = extract_docx(local_path)
            elif ext == ".doc":
                text = extract_doc_legacy(local_path)
            elif ext in (".htm", ".html"):
                text = extract_html(local_path)
            else:
                continue
        except Exception as e:
            meta["status"] = "needs_review"
            meta["review_notes"] = f"Extraction failed: {e}"
            continue

        if len(text.strip()) < 50:
            meta["status"] = "needs_review"
            meta["review_notes"] = "Extracted text is nearly empty; requires manual OCR check."
            continue

        if ext == ".docx" and docx_embedded_image_count(local_path) >= 1 and len(text.strip()) < 1000:
            meta["status"] = "needs_review"
            meta["review_notes"] = (
                "DOCX is image-based (embedded scanned image(s), sparse selectable text); "
                "route via Docling MCP / OCR instead of the AI formatter."
            )
            continue

        out_path = EXTRACTED_DIR / f"{meta['source_id']}__{local_path.stem}.txt"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        meta["extracted_path"] = str(out_path)
        meta["ocr_applied"] = ocr_used
        meta["status"] = "pending_ai"

    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print("Extraction complete.")


if __name__ == "__main__":
    main()
