import hashlib
import json
import os
import time
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
import yaml
from bs4 import BeautifulSoup

SOURCES_FILE = Path("config/sources.yaml")
DOWNLOAD_DIR = Path("raw_downloads")
STATE_FILE = DOWNLOAD_DIR / "state.json"
ALLOWED_EXTS = (".pdf", ".doc", ".docx", ".htm", ".html")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"files": {}, "changes": []}


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def main():
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    sources = yaml.safe_load(SOURCES_FILE.read_text(encoding="utf-8")).get("sources", [])
    state = load_state()
    hash_index = {v["hash"]: k for k, v in state["files"].items() if "hash" in v}

    session = requests.Session()
    session.headers.update({"User-Agent": "SikkimGovRulesArchive/2.0"})

    for src in sources:
        src_id = src["id"]
        base_url = src["base_url"]
        print(f"Scanning [{src_id}] {base_url}")
        try:
            resp = session.get(base_url, timeout=30, verify=False)
            resp.raise_for_status()
        except Exception as e:
            print(f"  Error fetching {base_url}: {e}")
            continue

        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.find_all("a", href=True):
            full_url = urljoin(base_url, a["href"])
            if not urlparse(full_url).path.lower().endswith(ALLOWED_EXTS):
                continue

            time.sleep(1.0)
            filename = os.path.basename(urlparse(full_url).path).replace("%20", "_") or "document.pdf"
            target_dir = DOWNLOAD_DIR / src_id
            target_dir.mkdir(parents=True, exist_ok=True)
            target_path = target_dir / filename

            try:
                file_resp = session.get(full_url, timeout=45, verify=False)
                file_resp.raise_for_status()
            except Exception as e:
                print(f"  Skipped {full_url}: {e}")
                continue

            file_hash = sha256_bytes(file_resp.content)
            today = date.today().isoformat()

            if file_hash in hash_index:
                existing_url = hash_index[file_hash]
                if existing_url != full_url:
                    prev_urls = state["files"][existing_url].setdefault("previous_urls", [])
                    if existing_url not in prev_urls:
                        prev_urls.append(existing_url)
                continue

            prev = state["files"].get(full_url)
            target_path.write_bytes(file_resp.content)
            action = "updated" if prev else "added"

            state["files"][full_url] = {
                "source_id": src_id,
                "jurisdiction": src.get("jurisdiction", "Sikkim"),
                "department": src["department"],
                "local_path": str(target_path),
                "hash": file_hash,
                "link_text": a.get_text(strip=True),
                "last_seen": today,
                "previous_urls": [],
                "status": "pending_extract",
            }
            hash_index[file_hash] = full_url
            state["changes"].append(
                {
                    "date": today,
                    "action": action,
                    "source_id": src_id,
                    "url": full_url,
                    "file": filename,
                    "note": f"Scraped from {src_id}",
                }
            )
            print(f"  [{action.upper()}] {filename}")

    save_state(state)
    print("Scrape complete.")


if __name__ == "__main__":
    requests.packages.urllib3.disable_warnings()
    main()
