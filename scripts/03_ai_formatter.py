"""
Stage 3: AI formatting of extracted rule text into verbatim Markdown.

Backends (auto-detected unless --backend is given):
  gemini : the google-genai SDK, when GEMINI_API_KEY is set.
  agy    : the Antigravity CLI (``agy -p <prompt>``) when it is on PATH and
           logged in via OAuth - Google model access without an API key.

Usage:
  python scripts/03_ai_formatter.py --dry-run
  python scripts/03_ai_formatter.py --backend agy --limit 1
  python scripts/03_ai_formatter.py --exclude "sg_establishmentrules,STA.docx"

Each document is chunked on line boundaries. Only the first chunk asks for the
YAML frontmatter; later chunks continue the body, so the assembled file has
exactly one frontmatter block. Output path comes from the frontmatter category.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import yaml

STATE_FILE = Path("raw_downloads/state.json")
PROMPT_FILE = Path("config/ai_prompts.md")
TAXONOMY_FILE = Path("config/taxonomy.yaml")
DOCS_RULES_DIR = Path("docs/rules")
GEMINI_CHUNK = 24000
AGY_CHUNK = 8000  # Windows command-line limit (~32k chars) leaves headroom for the system prompt


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-") or "untitled"


def split_on_lines(text: str, size: int) -> list[str]:
    """Chunk text near `size` chars without splitting a line (and so not a table row)."""
    chunks, buf, length = [], [], 0
    for line in text.splitlines(keepends=True):
        if length + len(line) > size and buf:
            chunks.append("".join(buf))
            buf, length = [], 0
        buf.append(line)
        length += len(line)
    if buf:
        chunks.append("".join(buf))
    return chunks


def call_gemini(prompt: str, model: str, retries: int = 5) -> str:
    import time

    from google import genai

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    last = None
    for attempt in range(retries):
        try:
            resp = client.models.generate_content(model=model, contents=[prompt])
            return resp.text or ""
        except Exception as e:  # transient capacity/quota errors: back off and retry
            last = e
            msg = str(e)
            if any(x in msg for x in ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED", "overloaded")):
                time.sleep(15 * (attempt + 1))
                continue
            raise
    raise last


def call_agy(prompt: str) -> str:
    exe = shutil.which("agy")
    if not exe:
        raise RuntimeError("agy CLI not found on PATH")
    proc = subprocess.run(
        [exe, "-p", prompt],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=900,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"agy failed ({proc.returncode}): {(proc.stderr or proc.stdout)[-500:]}")
    return proc.stdout.strip()


def strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:markdown|md)?\s*\n", "", text)
        text = re.sub(r"\n```\s*$", "", text)
    return text.strip()


def first_frontmatter(md: str) -> dict:
    if not md.startswith("---"):
        return {}
    parts = md.split("---", 2)
    if len(parts) < 3:
        return {}
    try:
        return yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError:
        return {}


def main() -> int:
    ap = argparse.ArgumentParser(description="AI-format extracted rule text into Markdown")
    ap.add_argument("--backend", choices=["gemini", "agy"], help="Force a backend (default: auto)")
    ap.add_argument("--exclude", default="", help="Comma-separated link_text substrings to skip")
    ap.add_argument("--only", default="", help="Comma-separated link_text substrings to process")
    ap.add_argument("--limit", type=int, default=0, help="Stop after N documents (0 = all)")
    ap.add_argument("--max-chars", type=int, default=0, help="Skip documents whose extracted text is longer than this")
    ap.add_argument("--min-chars", type=int, default=0, help="Skip documents whose extracted text is shorter than this")
    ap.add_argument("--model", default="gemini-2.5-flash", help="Model for the gemini backend")
    ap.add_argument("--dry-run", action="store_true", help="List what would be processed")
    args = ap.parse_args()

    if args.backend == "gemini":
        if not os.environ.get("GEMINI_API_KEY"):
            print("GEMINI_API_KEY is not set; .env files on this machine contain no Gemini/Google key.")
            return 1
        call, chunk = call_gemini, GEMINI_CHUNK
    elif args.backend == "agy":
        call, chunk = call_agy, AGY_CHUNK
    elif os.environ.get("GEMINI_API_KEY"):
        call, chunk = call_gemini, GEMINI_CHUNK
    elif shutil.which("agy"):
        print("No GEMINI_API_KEY found; using the Antigravity CLI (agy, OAuth login).")
        call, chunk = call_agy, AGY_CHUNK
    else:
        print("No backend available: set GEMINI_API_KEY or install the agy CLI.")
        return 1

    if not STATE_FILE.exists():
        print("No state.json found. Run 01_scraper.py / 01_drive_ingest.py / 02_extractor.py first.")
        return 1

    system_prompt = PROMPT_FILE.read_text(encoding="utf-8")
    taxonomy = TAXONOMY_FILE.read_text(encoding="utf-8")
    state = json.loads(STATE_FILE.read_text(encoding="utf-8"))

    excludes = [x.strip().lower() for x in args.exclude.split(",") if x.strip()]
    only = [x.strip().lower() for x in args.only.split(",") if x.strip()]
    processed = 0
    today = date.today().isoformat()

    for url, meta in state["files"].items():
        if meta.get("status") != "pending_ai":
            continue
        name = (meta.get("link_text") or "").lower()
        if excludes and any(x in name for x in excludes):
            continue
        if only and not any(x in name for x in only):
            continue
        if args.limit and processed >= args.limit:
            break

        ext_path = Path(meta["extracted_path"])
        raw_text = ext_path.read_text(encoding="utf-8")
        if args.max_chars and len(raw_text) > args.max_chars:
            continue
        if args.min_chars and len(raw_text) < args.min_chars:
            continue
        chunks = split_on_lines(raw_text, chunk)
        print(f"[{processed + 1}] {meta.get('link_text')}  ({len(raw_text)} chars, {len(chunks)} chunk(s))")
        if args.dry_run:
            processed += 1
            continue

        rendered = []
        try:
            for idx, part in enumerate(chunks, start=1):
                user_prompt = (
                    f"Taxonomy:\n{taxonomy}\n\n"
                    f"Metadata:\n- source_url: {url}\n- jurisdiction: {meta.get('jurisdiction', 'Sikkim')}\n"
                    f"- department: {meta.get('department')}\n- link_text: {meta.get('link_text', '')}\n"
                    f"- ocr_applied: {meta.get('ocr_applied', False)}\n- last_verified: {meta.get('last_seen', today)}\n"
                    f"- part: {idx} of {len(chunks)}\n\nRaw Text:\n{part}"
                )
                if idx > 1:
                    user_prompt += (
                        "\n\nCONTINUATION: this is part "
                        f"{idx} of {len(chunks)} of the same document. Output ONLY the continuation body. "
                        "Do NOT output YAML frontmatter, do NOT repeat the title or metadata table, and do "
                        "not repeat text already formatted in earlier parts."
                    )
                rendered.append(strip_fences(call(system_prompt + "\n\n" + user_prompt, args.model) if call is call_gemini else call(system_prompt + "\n\n" + user_prompt)))
        except Exception as e:
            print(f"  FAILED: {e}")
            continue

        md = "\n\n".join(rendered) + "\n"
        if len(md.strip()) < 100:
            print("  FAILED: model returned (almost) nothing; leaving the document pending.")
            continue
        fm = first_frontmatter(md)
        if not fm:
            print("  FAILED: model output has no valid YAML frontmatter; leaving the document pending.")
            continue
        category = fm.get("category")
        if not category or category == "uncategorized":
            print("  FAILED: model output has no category; leaving the document pending.")
            continue
        code = fm.get("rule_code") or ext_path.stem.split("__", 1)[-1]
        title = fm.get("title") or code
        out_dir = DOCS_RULES_DIR / str(category)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f"{slugify(code)}-{slugify(title)[:60]}.md"
        out_file.write_text(md, encoding="utf-8")
        # post-process the fresh document (TOC page numbers, inline enumerations, notes)
        subprocess.run(
            [sys.executable, str(Path(__file__).with_name("08_postprocess.py")), "--fix", str(out_file)],
            check=False,
        )

        meta["md_path"] = str(out_file).replace("\\", "/")
        meta["status"] = "done"
        state["changes"].append(
            {"date": today, "action": "formatted", "source_id": meta.get("source_id", "-"), "url": url,
             "file": out_file.name, "note": f"AI formatted ({'agy' if call is call_agy else 'gemini'}): {out_file.name}"}
        )
        STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
        print(f"  saved {out_file}")
        processed += 1

    print(f"Done. {processed} document(s) processed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
