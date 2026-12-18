"""
Stage 0 (Drive source): recursively inventory the shared Google Drive folder
"Act, Rules & Manuals" via Drive's embedded folder view.

No files are downloaded here. Output:
  raw_downloads/drive_inventory.json  (tree + flat file list with Drive IDs)
  stdout summary (folder/file counts, extension counts, filename collisions)

Legacy shared folders (IDs starting with ``0B-``) require the ``resourcekey``
from the share href; this script preserves it per-entry and passes it on
recursive fetches. Re-run any time the Drive folder changes.
"""
import json
import re
import time
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup

ROOT_ID = "1WFikN4k7GVZCjR5VYlYk1IJ6d5v1oJqd"
ROOT_URL = f"https://drive.google.com/drive/folders/{ROOT_ID}?usp=sharing"
OUT = Path("raw_downloads/drive_inventory.json")

_session = requests.Session()
_session.headers.update({"User-Agent": "Mozilla/5.0 SikkimRulesDriveInventory/1.0"})


def _resourcekey(href: str) -> str:
    qs = parse_qs(urlparse(href).query)
    return (qs.get("resourcekey") or [""])[0]


def fetch_folder(folder_id: str, resourcekey: str = "") -> list[dict]:
    params = f"id={folder_id}"
    if resourcekey:
        params += f"&resourcekey={resourcekey}"
    url = f"https://drive.google.com/embeddedfolderview?{params}#list"
    resp = _session.get(url, timeout=45)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    entries = []
    for div in soup.select("div.flip-entry"):
        entry_id = re.sub(r"^entry-", "", div.get("id", ""))
        a = div.find("a", href=True)
        href = a["href"] if a else ""
        title_el = div.select_one(".flip-entry-title")
        title = title_el.get_text(strip=True) if title_el else ""
        entries.append(
            {
                "id": entry_id,
                "title": title,
                "href": href,
                "resourcekey": _resourcekey(href),
                "is_folder": "/drive/folders/" in href,
                "is_google_doc": "docs.google.com/document/d/" in href,
                "is_google_slides": "docs.google.com/presentation/d/" in href,
                "is_google_sheet": "docs.google.com/spreadsheets/d/" in href,
            }
        )
    return entries


def crawl(folder_id: str, path: str, resourcekey: str = "", depth: int = 0) -> dict:
    print("  " * depth + f"[{path or '/'}] {folder_id}")
    try:
        entries = fetch_folder(folder_id, resourcekey)
    except Exception as e:  # keep going; record the failure in the tree
        print("  " * depth + f"ERROR {e}")
        return {"path": path, "id": folder_id, "error": str(e), "children": [], "files": []}
    time.sleep(0.6)
    node = {"path": path, "id": folder_id, "children": [], "files": []}
    for e in entries:
        if e["is_folder"]:
            child_path = f"{path}/{e['title']}".strip("/")
            node["children"].append(crawl(e["id"], child_path, e.get("resourcekey", ""), depth + 1))
        else:
            node["files"].append(e)
    return node


def main():
    tree = crawl(ROOT_ID, "")
    files, folders, errors = [], [], []

    def walk(node):
        if node.get("error"):
            errors.append({"path": node["path"], "id": node["id"], "error": node["error"]})
        for f in node.get("files", []):
            files.append({**f, "folder_path": node["path"]})
        for c in node.get("children", []):
            folders.append({"id": c["id"], "path": c["path"], "resourcekey": c.get("resourcekey", "")})
            walk(c)

    walk(tree)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(
            {"root_id": ROOT_ID, "root_url": ROOT_URL, "tree": tree, "files": files, "folders": folders, "errors": errors},
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    exts = Counter()
    for f in files:
        suffix = Path(f["title"]).suffix.lower() or "(google-doc/no-ext)"
        exts[suffix] += 1
    by_name = defaultdict(list)
    for f in files:
        by_name[f["title"].lower().strip()].append(f)
    dup_names = {k: v for k, v in by_name.items() if len(v) > 1}
    print(f"\nFolders: {len(folders)}  Files: {len(files)}  Errors: {len(errors)}  -> {OUT}")
    print("By extension:", dict(exts.most_common()))
    print(f"Exact filename collisions (possible duplicates): {len(dup_names)} groups")
    for name, group in sorted(dup_names.items(), key=lambda kv: -len(kv[1])):
        print(f"  {name!r} x{len(group)}")
        for x in group:
            print(f"      {x['folder_path']}/{x['title']} [{x['id']}]")


if __name__ == "__main__":
    main()
