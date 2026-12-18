"""
Stage 1b (Drive source): download inventory files from the shared Google
Drive folder into ``raw_downloads/drive/`` and register new files in
``raw_downloads/state.json`` as ``pending_extract`` — mirroring
``01_scraper.py`` so the extractor / formatter / UI all stay in sync.

Duplicate handling (the Drive contains many):
  1. Exact duplicates  — same SHA-256 bytes as an existing state entry:
     download is discarded, the Drive URL is appended to ``previous_urls``.
  2. Format duplicates — same normalized title stem but different format
     (e.g. SFR 2025 Gazette No. 66 as .pdf + .docx + Google Doc): only the
     canonical copy is downloaded (preference: uploaded .pdf, then .docx,
     .doc, .htm/.html, Google-Doc export, .md/.txt). The rest are listed in
     ``raw_downloads/drive_duplicates.json``. Use --include-format-duplicates
     to download them anyway (e.g. if the PDF is a poor scan and the DOCX
     text is cleaner).
  Text-identical duplicates in different guises (same content, different
  title) are caught later, after extraction — see SKILL.md.

Usage:
  python scripts/00_drive_inventory.py            # refresh inventory first
  python scripts/01_drive_ingest.py --dry-run     # plan only, no downloads
  python scripts/01_drive_ingest.py --folder "SFR 2025"   # pilot one folder
  python scripts/01_drive_ingest.py --folder GAZETTES --limit 20
  python scripts/01_drive_ingest.py               # all supported files
"""
import argparse
import hashlib
import json
import re
import time
from collections import defaultdict
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

INVENTORY_FILE = Path("raw_downloads/drive_inventory.json")
DOWNLOAD_DIR = Path("raw_downloads/drive")
STATE_FILE = Path("raw_downloads/state.json")
REPORT_FILE = Path("raw_downloads/drive_duplicates.json")
SUPPORTED_EXTS = {".pdf", ".doc", ".docx", ".htm", ".html", ".txt", ".md"}
SOURCE_ID = "google_drive"


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-") or "untitled"


KNOWN_EXTS_RE = re.compile(r"\.(pdf|docx?|pptx?|xlsx?|zip|mht|html?|txt|md|png|jpe?g|gif|css|js|xml)$", re.I)


def title_slug(title: str) -> str:
    """Normalized stem used for format-duplicate grouping.

    Only known document extensions are stripped — ``Path.stem`` would also
    eat a trailing ``. 66`` in names like "Gazette No. 66" (no extension).
    """
    stem = KNOWN_EXTS_RE.sub("", title).lower()
    stem = re.sub(r"^copy of\s+", "", stem)
    stem = re.sub(r"[^a-z0-9]+", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    stem = re.sub(r"\s+(1|2|copy|final|new)$", "", stem)
    return stem.strip()


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"files": {}, "changes": []}


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def canonical_rank(f: dict) -> int:
    ext = Path(f["title"]).suffix.lower()
    if f.get("is_google_doc"):
        return 4
    return {".pdf": 0, ".docx": 1, ".doc": 2, ".htm": 3, ".html": 3, ".md": 5, ".txt": 6}.get(ext, 9)


def drive_view_url(f: dict) -> str:
    if f.get("is_google_doc"):
        return f"https://docs.google.com/document/d/{f['id']}/edit"
    if f.get("is_google_slides"):
        return f"https://docs.google.com/presentation/d/{f['id']}/edit"
    return f"https://drive.google.com/file/d/{f['id']}/view"


def download_file(f: dict, target: Path, session: requests.Session) -> str:
    """Stream-download one Drive file to target; return its SHA-256 hex."""
    if f.get("is_google_doc"):
        url = f"https://docs.google.com/document/d/{f['id']}/export?format=docx"
    elif f.get("is_google_slides") or f.get("is_google_sheet"):
        raise ValueError("Google Slides/Sheets are not supported by the extractor; skipping")
    else:
        url = f"https://drive.google.com/uc?export=download&id={f['id']}"
        if f.get("resourcekey"):
            url += f"&resourcekey={f['resourcekey']}"
    target.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    with session.get(url, timeout=120, stream=True) as resp:
        resp.raise_for_status()
        # Drive interstitial (virus-scan warning for large files): resubmit confirm form.
        if "text/html" in resp.headers.get("Content-Type", ""):
            soup = BeautifulSoup(resp.content, "html.parser")
            form = soup.find("form")
            if form:
                action = form.get("action", url)
                params = {i.get("name"): i.get("value", "") for i in form.find_all("input") if i.get("name")}
                resp = session.get(action, params=params, timeout=120, stream=True)
                resp.raise_for_status()
        with open(target, "wb") as fh:
            for chunk in resp.iter_content(chunk_size=1024 * 256):
                if chunk:
                    h.update(chunk)
                    fh.write(chunk)
    return h.hexdigest()


def safe_filename(f: dict) -> str:
    name = Path(f["title"]).name
    name = re.sub(r'[\\/?%*:|"<>]', "_", name).strip()
    if f.get("is_google_doc"):
        # Google Docs are exported as .docx regardless of the Drive title,
        # so strip any existing extension and append .docx.
        name = KNOWN_EXTS_RE.sub("", name) + ".docx"
    return name or f"{f['id']}.pdf"


def infer_jurisdiction(folder_path: str) -> str:
    top = folder_path.split("/")[0].lower()
    if top in {"central govt rules", "cag", "gst", "itct", "ia", "dit"}:
        return "Central-India"
    return "Sikkim"


def write_report(format_dups: list, exact_dups: list) -> None:
    """Merge this run's duplicate findings into the cumulative report."""
    merged_fmt, merged_exact = {}, {}
    if REPORT_FILE.exists():
        try:
            old = json.loads(REPORT_FILE.read_text(encoding="utf-8"))
            for d in old.get("format_duplicates", []):
                merged_fmt[d.get("drive_id")] = d
            for d in old.get("exact_duplicates", []):
                merged_exact[d.get("drive_id")] = d
        except Exception:
            pass
    for d in format_dups:
        merged_fmt[d.get("drive_id")] = d
    for d in exact_dups:
        merged_exact[d.get("drive_id")] = d
    # A file that ended up registered (e.g. its canonical twin lives in a
    # folder outside this run's --folder scope) is not a held-back duplicate.
    if STATE_FILE.exists():
        try:
            registered_ids = {
                m.get("drive_id")
                for m in json.loads(STATE_FILE.read_text(encoding="utf-8")).get("files", {}).values()
                if m.get("drive_id")
            }
            merged_fmt = {k: v for k, v in merged_fmt.items() if k not in registered_ids}
        except Exception:
            pass
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text(
        json.dumps(
            {"format_duplicates": sorted(merged_fmt.values(), key=lambda x: str(x.get("drive_id"))),
             "exact_duplicates": sorted(merged_exact.values(), key=lambda x: str(x.get("drive_id")))},
            indent=2, ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def main():
    ap = argparse.ArgumentParser(description="Ingest the shared Google Drive folder into raw_downloads/state.json")
    ap.add_argument("--folder", default="", help="Only ingest files whose Drive folder path contains this text")
    ap.add_argument("--limit", type=int, default=0, help="Stop after N downloads (0 = no limit)")
    ap.add_argument("--dry-run", action="store_true", help="Print the plan; download and register nothing")
    ap.add_argument("--include-format-duplicates", action="store_true", help="Download format duplicates too")
    ap.add_argument("--include-all-types", action="store_true", help="Include unsupported types (ppt/xlsx/zip/...)")
    args = ap.parse_args()

    if not INVENTORY_FILE.exists():
        raise SystemExit(f"Missing {INVENTORY_FILE}. Run: python scripts/00_drive_inventory.py")
    inv = json.loads(INVENTORY_FILE.read_text(encoding="utf-8"))
    files = inv.get("files", [])
    if args.folder:
        files = [f for f in files if args.folder.lower() in f.get("folder_path", "").lower()]

    # --- filter to pipeline-supported types ---------------------------------
    def supported(f: dict) -> bool:
        if f.get("is_google_slides") or f.get("is_google_sheet"):
            return args.include_all_types
        if f.get("is_google_doc"):
            return True
        if f["title"].endswith("_files") or "/_files" in f.get("folder_path", ""):
            return False  # saved-webpage asset folders (js/css/png noise)
        return args.include_all_types or Path(f["title"]).suffix.lower() in SUPPORTED_EXTS

    candidates = [f for f in files if supported(f)]
    skipped_type = len(files) - len(candidates)

    # --- group format duplicates, pick canonical per normalized stem --------
    groups = defaultdict(list)
    for f in candidates:
        groups[title_slug(f["title"])].append(f)
    canonical_ids, format_dups = set(), []
    for slug_key, group in groups.items():
        ordered = sorted(group, key=lambda x: (canonical_rank(x), x.get("folder_path", ""), x["title"]))
        canonical_ids.add(ordered[0]["id"])
        for dup in ordered[1:]:
            format_dups.append(
                {
                    "title": dup["title"],
                    "folder_path": dup.get("folder_path", ""),
                    "drive_id": dup["id"],
                    "canonical_title": ordered[0]["title"],
                    "canonical_folder_path": ordered[0].get("folder_path", ""),
                    "canonical_drive_id": ordered[0]["id"],
                }
            )
    if not args.include_format_duplicates:
        candidates = [f for f in candidates if f["id"] in canonical_ids]

    # canonicals already registered in a previous run (by Drive slug)
    state = load_state()
    known_slugs = {m.get("drive_slug"): u for u, m in state["files"].items() if m.get("drive_slug")}
    hash_index = {v["hash"]: k for k, v in state["files"].items() if "hash" in v}

    print(f"Candidates: {len(candidates)} downloaded-to-be "
          f"({skipped_type} unsupported-type skipped, {len(format_dups)} format duplicates held back)")
    if args.dry_run:
        for f in candidates[:200]:
            print(f"  PLAN  {f.get('folder_path','')}/{f['title']}")
        if len(candidates) > 200:
            print(f"  ... and {len(candidates) - 200} more")
        write_report(format_dups, [])
        print(f"Dry run only. Format-duplicate report: {REPORT_FILE}")
        return

    session = requests.Session()
    session.headers.update({"User-Agent": "SikkimGovRulesArchive/2.0 (Drive ingest)"})
    requests.packages.urllib3.disable_warnings()
    exact_dups, downloaded = [], 0
    today = date.today().isoformat()

    for f in candidates:
        if args.limit and downloaded >= args.limit:
            print(f"Reached --limit {args.limit}; stopping.")
            break
        view_url = drive_view_url(f)
        slug_key = title_slug(f["title"])
        if view_url in state["files"] and state["files"][view_url].get("status") not in (None, "needs_review"):
            continue  # already ingested in an earlier run
        if slug_key in known_slugs and not args.include_format_duplicates:
            continue  # canonical copy already registered under a different Drive id

        folder_slug = slugify(f.get("folder_path") or "drive-root")
        target = DOWNLOAD_DIR / folder_slug / safe_filename(f)
        print(f"Downloading {f.get('folder_path','')}/{f['title']} ...")
        try:
            file_hash = download_file(f, target, session)
        except Exception as e:
            print(f"  FAILED: {e}")
            continue
        time.sleep(0.5)

        if file_hash in hash_index:  # exact byte duplicate of a known file
            existing_url = hash_index[file_hash]
            prev_urls = state["files"][existing_url].setdefault("previous_urls", [])
            if view_url not in prev_urls:
                prev_urls.append(view_url)
            target.unlink(missing_ok=True)
            exact_dups.append({"title": f["title"], "folder_path": f.get("folder_path", ""), "drive_id": f["id"], "duplicate_of_url": existing_url})
            print(f"  DUPLICATE (same SHA-256 as {existing_url}); discarded.")
            continue

        action = "updated" if view_url in state["files"] else "added"
        state["files"][view_url] = {
            "source_id": SOURCE_ID,
            "jurisdiction": infer_jurisdiction(f.get("folder_path", "")),
            "department": f.get("folder_path", "").split("/")[0] or "Google Drive (Act, Rules & Manuals)",
            "local_path": str(target),
            "hash": file_hash,
            "link_text": f["title"],
            "last_seen": today,
            "previous_urls": [],
            "status": "pending_extract",
            "drive_id": f["id"],
            "drive_folder": f.get("folder_path", ""),
            "drive_slug": slug_key,
        }
        known_slugs[slug_key] = view_url
        hash_index[file_hash] = view_url
        state["changes"].append(
            {"date": today, "action": action, "source_id": SOURCE_ID, "url": view_url, "file": target.name, "note": f"Drive: {f.get('folder_path','')}/{f['title']}"}
        )
        downloaded += 1
        print(f"  [{action.upper()}] {target}")

    save_state(state)
    write_report(format_dups, exact_dups)
    print(f"\nIngest complete: {downloaded} new file(s) pending_extract. "
          f"Exact duplicates discarded: {len(exact_dups)}. Report: {REPORT_FILE}")


if __name__ == "__main__":
    main()
