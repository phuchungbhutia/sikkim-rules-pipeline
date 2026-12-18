import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

import fitz  # PyMuPDF
import gradio as gr
import requests
import yaml
from bs4 import BeautifulSoup
from docx import Document
from google import genai
from markdownify import markdownify as md

ROOT = Path(__file__).resolve().parent.parent
TAXONOMY_FILE = ROOT / "config/taxonomy.yaml"
PROMPT_FILE = ROOT / "config/ai_prompts.md"
DOCS_RULES_DIR = ROOT / "docs/rules"
STATE_FILE = ROOT / "raw_downloads/state.json"

PAGE_NUM_RE = re.compile(r"^\s*(page\s+\d+(\s+of\s+\d+)?|[-–—]?\s*\d+\s*[-–—]?)\s*$", re.I)
US_SPELLING_WARN = re.compile(
    r"\b(program|color|honor|center|license|favor|authorization|regularization|scrutinize|canceled|traveled)\b",
    re.I,
)


def load_taxonomy():
    if not TAXONOMY_FILE.exists():
        return [("Finance, Accounts & Audit", "finance-accounts")], []
    data = yaml.safe_load(TAXONOMY_FILE.read_text(encoding="utf-8")) or {}
    return [(c["label"], c["id"]) for c in data.get("categories", [])], data.get("tags", [])


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-") or "untitled-rule"


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"files": {}, "changes": []}


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def extract_from_file(file_path: Path) -> tuple[str, bool]:
    ext = file_path.suffix.lower()
    ocr_used = False

    if ext == ".pdf":
        doc = fitz.open(file_path)
        joined = "\n\n".join(p.get_text("text") for p in doc).strip()
        if len(joined) < 100 * max(1, len(doc)):
            ocr_path = file_path.with_suffix(".ocr.pdf")
            subprocess.run(
                ["ocrmypdf", "--skip-text", "--deskew", str(file_path), str(ocr_path)],
                check=True,
                capture_output=True,
            )
            doc_ocr = fitz.open(ocr_path)
            joined = "\n\n".join(p.get_text("text") for p in doc_ocr).strip()
            ocr_used = True
        return "\n".join(ln for ln in joined.splitlines() if not PAGE_NUM_RE.match(ln)), ocr_used

    if ext == ".docx":
        doc = Document(file_path)
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:  # schedules/fees live in tables — never drop them
            rows = ["| " + " | ".join(" ".join(c.text.split()) for c in row.cells) + " |" for row in table.rows]
            if rows:
                width = max(r.count("|") - 1 for r in rows)
                sep = "| " + " | ".join(["---"] * width) + " |"
                parts.append("\n".join([rows[0], sep] + rows[1:]))
        return "\n\n".join(parts), False

    if ext == ".doc":
        return subprocess.run(
            ["pandoc", str(file_path), "-t", "markdown"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout, False

    if ext in (".htm", ".html"):
        soup = BeautifulSoup(file_path.read_text(encoding="utf-8", errors="ignore"), "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header"]):
            tag.decompose()
        return md(str(soup)), False

    if ext in (".png", ".jpg", ".jpeg", ".webp", ".tiff"):
        ocr_pdf = file_path.with_suffix(".ocr.pdf")
        subprocess.run(
            ["ocrmypdf", "--image-dpi", "300", str(file_path), str(ocr_pdf)],
            check=True,
            capture_output=True,
        )
        doc_ocr = fitz.open(ocr_pdf)
        return "\n\n".join(p.get_text("text") for p in doc_ocr).strip(), True

    return file_path.read_text(encoding="utf-8", errors="ignore"), False


def fetch_url_content(url: str) -> tuple[str, str, bool]:
    requests.packages.urllib3.disable_warnings()
    resp = requests.get(url, timeout=45, verify=False, headers={"User-Agent": "SikkimGovRulesArchive/2.0"})
    resp.raise_for_status()
    content_type = resp.headers.get("Content-Type", "").lower()
    ext = Path(urlparse(url).path).suffix.lower()

    if "pdf" in content_type or ext == ".pdf":
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(resp.content)
            tmp_path = Path(tmp.name)
        text, ocr_used = extract_from_file(tmp_path)
        tmp_path.unlink(missing_ok=True)
        return text, hashlib.sha256(resp.content).hexdigest(), ocr_used

    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    return md(str(soup)), hashlib.sha256(resp.content).hexdigest(), False


def dry_run_validate(markdown_text: str) -> tuple[dict, list[str], list[str]]:
    errors, warnings, meta = [], [], {}
    if not markdown_text.strip().startswith("---"):
        return meta, ["Missing YAML frontmatter block (`---`)."], warnings

    parts = markdown_text.split("---", 2)
    if len(parts) < 3:
        return meta, ["Malformed YAML frontmatter (closing `---` missing)."], warnings

    try:
        meta = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError as e:
        return meta, [f"YAML parse error: {e}"], warnings

    body = parts[2]
    required = {"title", "rule_code", "department", "category", "tags", "document_type", "status", "source_url"}
    missing = required - set(meta.keys())
    if missing:
        errors.append(f"Missing frontmatter fields: {sorted(missing)}")

    if TAXONOMY_FILE.exists():
        tax = yaml.safe_load(TAXONOMY_FILE.read_text(encoding="utf-8")) or {}
        valid_cats = {c["id"] for c in tax.get("categories", [])}
        valid_tags = set(tax.get("tags", []))
        if meta.get("category") not in valid_cats:
            errors.append(f"Unapproved category: '{meta.get('category')}'")
        for t in meta.get("tags") or []:
            if t not in valid_tags:
                errors.append(f"Unapproved tag: '{t}'")

    if body.count("<details>") != body.count("</details>"):
        errors.append("Unclosed `<details>` tag in body.")

    us_hits = sorted(set(m.group(1).lower() for m in US_SPELLING_WARN.finditer(body)))
    if us_hits:
        warnings.append(f"Possible US spellings (verify British English): {us_hits}")

    return meta, errors, warnings


def step1_scan_and_preview(
    input_mode, raw_text, uploaded_file, source_url, auto_mode,
    title, rule_code, jurisdiction, department, category, selected_tags,
    doc_type, status, notification_no, notification_date, effective_date,
    amends, supersedes,
):
    ocr_applied, file_hash = False, ""
    effective_url = source_url.strip() if source_url else "manual-input"

    try:
        if input_mode == "Paste Text":
            if not raw_text or not raw_text.strip():
                return "Error: Paste some text first.", "", "", {}
            extracted = raw_text.strip()
            file_hash = hashlib.sha256(extracted.encode("utf-8")).hexdigest()
        elif input_mode == "Upload File":
            if not uploaded_file:
                return "Error: Upload a file first.", "", "", {}
            fpath = Path(uploaded_file)
            extracted, ocr_applied = extract_from_file(fpath)
            file_hash = hashlib.sha256(fpath.read_bytes()).hexdigest()
            if effective_url == "manual-input":
                effective_url = f"file://{fpath.name}"
        else:
            if not source_url or not source_url.strip().startswith("http"):
                return "Error: Enter a valid http(s) URL.", "", "", {}
            extracted, file_hash, ocr_applied = fetch_url_content(source_url.strip())
    except Exception as e:
        return f"Extraction failed: {e}", "", "", {}

    if len(extracted.strip()) < 20:
        return "Error: Extracted text is too short/empty. Check OCR or source.", "", "", {}

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return (
            "GEMINI_API_KEY not set — showing raw extracted text only.",
            extracted,
            extracted,
            {"source_url": effective_url, "hash": file_hash, "ocr_applied": ocr_applied, "jurisdiction": jurisdiction},
        )

    client = genai.Client(api_key=api_key)
    system_prompt = PROMPT_FILE.read_text(encoding="utf-8") if PROMPT_FILE.exists() else "Convert to verbatim British English Markdown with YAML frontmatter."
    taxonomy = TAXONOMY_FILE.read_text(encoding="utf-8") if TAXONOMY_FILE.exists() else ""
    today = date.today().isoformat()

    if auto_mode:
        meta_instructions = (
            "AUTO MODE: Infer title, rule_code, jurisdiction (Sikkim or Central-India), department, "
            "category (from taxonomy), tags (from taxonomy), document_type, status, notification_no, "
            "notification_date, effective_date, amends, and supersedes directly from the text. "
            f"User hints (use if non-empty): title={title!r}, rule_code={rule_code!r}, "
            f"jurisdiction={jurisdiction!r}, department={department!r}, category={category!r}."
        )
    else:
        meta_instructions = (
            "MANUAL METADATA (use verbatim in YAML frontmatter):\n"
            f"- title: {title or 'Untitled Rule'}\n- rule_code: {rule_code or 'UNSPECIFIED'}\n"
            f"- jurisdiction: {jurisdiction}\n- department: {department or 'Unspecified'}\n"
            f"- category: {category}\n- tags: {selected_tags}\n- document_type: {doc_type}\n"
            f"- status: {status}\n- notification_no: {notification_no or None}\n"
            f"- notification_date: {notification_date or None}\n- effective_date: {effective_date or None}\n"
            f"- amends: {amends or None}\n- supersedes: {supersedes or None}"
        )

    user_prompt = (
        f"Taxonomy:\n{taxonomy}\n\n{meta_instructions}\n"
        f"- source_url: {effective_url}\n- ocr_applied: {ocr_applied}\n- last_verified: {today}\n\n"
        f"Raw Text:\n{extracted}"
    )

    try:
        resp = client.models.generate_content(model="gemini-2.5-flash", contents=[system_prompt, user_prompt])
        md_out = resp.text.strip()
        if md_out.startswith("```"):
            md_out = re.sub(r"^```(?:markdown|md)?\s*\n", "", md_out)
            md_out = re.sub(r"\n```\s*$", "", md_out)
    except Exception as e:
        return f"AI formatting failed: {e}", extracted, extracted, {}

    meta, errors, warnings = dry_run_validate(md_out)
    summary = [
        "PREVIEW READY — Nothing has been saved yet.",
        f"OCR applied: {ocr_applied} | SHA-256: {file_hash[:12]}...",
        f"Detected: {meta.get('rule_code', '?')} | {meta.get('category', '?')} | {meta.get('status', '?')}",
    ]
    if errors:
        summary.append("\n[ERRORS TO FIX BEFORE SAVING]:\n- " + "\n- ".join(errors))
    if warnings:
        summary.append("\n[WARNINGS]:\n- " + "\n- ".join(warnings))
    if not errors:
        summary.append("\nDry-run check passed! Review the Markdown, then click 'Approve & Save'.")

    return (
        "\n".join(summary),
        md_out,
        md_out,
        {"source_url": effective_url, "hash": file_hash, "ocr_applied": ocr_applied, "jurisdiction": jurisdiction},
    )


def step2_approve_and_save(edited_md, session_meta, changelog_note, rebuild_index):
    if not edited_md or not edited_md.strip():
        return "Nothing to save. Run 'Scan & Preview' first.", ""

    meta, errors, warnings = dry_run_validate(edited_md)
    if errors:
        return "SAVE BLOCKED — Fix these errors in the editor first:\n- " + "\n- ".join(errors), ""

    out_cat = meta.get("category") or "finance-accounts"
    out_code = meta.get("rule_code") or "rule"
    out_title = meta.get("title") or "untitled"
    today = date.today().isoformat()
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")

    target_dir = DOCS_RULES_DIR / out_cat
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{slugify(out_code)}-{slugify(out_title)[:45]}.md"
    target_file = target_dir / filename
    action = "updated" if target_file.exists() else "added"
    target_file.write_text(edited_md.strip() + "\n", encoding="utf-8")
    # post-process the saved document (TOC page numbers, inline enumerations, notes)
    subprocess.run(
        [sys.executable, str(ROOT / "scripts/08_postprocess.py"), "--fix", str(target_file)],
        check=False,
        cwd=ROOT,
    )

    state = load_state()
    src_url = (session_meta or {}).get("source_url") or meta.get("source_url") or "manual-input"
    state["files"][src_url] = {
        "source_id": out_cat,
        "jurisdiction": meta.get("jurisdiction", "Sikkim"),
        "department": meta.get("department", "auto-inferred"),
        "local_path": str(target_file),
        "md_path": str(target_file),
        "hash": (session_meta or {}).get("hash") or hashlib.sha256(edited_md.encode("utf-8")).hexdigest(),
        "last_seen": today,
        "ocr_applied": (session_meta or {}).get("ocr_applied", False),
        "status": "done",
    }
    state["changes"].append(
        {
            "date": timestamp,
            "action": action,
            "source_id": out_cat,
            "url": src_url,
            "file": filename,
            "note": changelog_note.strip() if changelog_note else f"{out_code}: {out_title}",
        }
    )
    save_state(state)

    logs = [f"SAVED ({action.upper()}): {target_file.relative_to(ROOT)}"]
    if warnings:
        logs.append("Warnings:\n- " + "\n- ".join(warnings))

    val = subprocess.run([sys.executable, str(ROOT / "scripts/05_validate.py")], capture_output=True, text=True, cwd=ROOT)
    logs.append("\n--- 05_validate.py ---\n" + (val.stdout + val.stderr).strip())

    if rebuild_index:
        idx = subprocess.run([sys.executable, str(ROOT / "scripts/04_build_index.py")], capture_output=True, text=True, cwd=ROOT)
        logs.append("\n--- 04_build_index.py ---\n" + (idx.stdout + idx.stderr).strip())

    return "\n".join(logs), str(target_file)


def build_ui():
    cats, tags = load_taxonomy()
    with gr.Blocks(title="Sikkim & Central Rules Ingestor") as demo:
        session_meta = gr.State({})
        gr.Markdown(
            "# Sikkim & Central Government Rules — Ingestion Portal\n"
            "**Step 1:** Scan, OCR & Preview (nothing is saved yet).  \n"
            "**Step 2:** Review/edit Markdown, add a changelog note, and click **Approve & Save**."
        )

        with gr.Row():
            with gr.Column(scale=1):
                input_mode = gr.Radio(["Paste Text", "Upload File", "Scrape URL"], value="Upload File", label="Input Source")
                raw_text = gr.Textbox(label="Paste Raw Rule Text", lines=6)
                uploaded_file = gr.File(
                    label="Upload PDF, DOC, DOCX, HTM, or Image",
                    file_types=[".pdf", ".doc", ".docx", ".htm", ".html", ".png", ".jpg", ".jpeg", ".webp"],
                )
                source_url = gr.Textbox(label="Source URL (to scrape or cite)", placeholder="https://www.sikkimfred.gov.in/...")
                auto_mode = gr.Checkbox(label="Auto-generate metadata with AI", value=True)

                with gr.Accordion("Manual Metadata Overrides (Optional in Auto Mode)", open=False):
                    title = gr.Textbox(label="Title")
                    rule_code = gr.Textbox(label="Rule Code")
                    jurisdiction = gr.Radio(["Sikkim", "Central-India"], value="Sikkim", label="Jurisdiction")
                    department = gr.Textbox(label="Department")
                    category = gr.Dropdown(choices=cats, value="finance-accounts", label="Category")
                    selected_tags = gr.CheckboxGroup(choices=tags, label="Tags")
                    doc_type = gr.Dropdown(
                        ["Base Rule", "Amendment", "Gazette", "Manual", "Code", "Circular", "Office Memo", "Act"],
                        value="Base Rule",
                        label="Document Type",
                    )
                    status = gr.Dropdown(["Active", "Amended", "Superseded", "Repealed"], value="Active", label="Status")
                    notification_no = gr.Textbox(label="Notification / Memo No.")
                    notification_date = gr.Textbox(label="Notification Date (YYYY-MM-DD)")
                    effective_date = gr.Textbox(label="Effective Date (YYYY-MM-DD)")
                    amends = gr.Textbox(label="Amends (Parent Rule Code)")
                    supersedes = gr.Textbox(label="Supersedes (Old Rule Code)")

                scan_btn = gr.Button("1. Scan, Parse & Preview", variant="secondary")
                gr.Markdown("---")
                changelog_note = gr.Textbox(label="Changelog Note", placeholder="e.g., Added SFR 2025 Gazette No. 66 verbatim")
                rebuild_index = gr.Checkbox(label="Rebuild Index, Categories, Tags, Matrix & llms.txt on save", value=True)
                save_btn = gr.Button("2. Approve & Save to Archive", variant="primary")

            with gr.Column(scale=1):
                status_log = gr.Textbox(label="Preview / Validation / Save Log", lines=8)
                saved_path = gr.Textbox(label="Saved Markdown Path")
                with gr.Tabs():
                    with gr.Tab("Edit Markdown"):
                        md_editor = gr.Code(label="Review & Edit before saving", language="markdown", lines=22, interactive=True)
                    with gr.Tab("Rendered Preview"):
                        md_render = gr.Markdown()

        scan_btn.click(
            fn=step1_scan_and_preview,
            inputs=[
                input_mode, raw_text, uploaded_file, source_url, auto_mode,
                title, rule_code, jurisdiction, department, category, selected_tags,
                doc_type, status, notification_no, notification_date, effective_date,
                amends, supersedes,
            ],
            outputs=[status_log, md_editor, md_render, session_meta],
        )
        md_editor.change(fn=lambda x: x, inputs=md_editor, outputs=md_render)

        save_btn.click(
            fn=step2_approve_and_save,
            inputs=[md_editor, session_meta, changelog_note, rebuild_index],
            outputs=[status_log, saved_path],
        )

    return demo


if __name__ == "__main__":
    build_ui().launch()
