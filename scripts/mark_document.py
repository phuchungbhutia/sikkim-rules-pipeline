"""
Mark a document in raw_downloads/state.json as formatted (done) or as a
content duplicate of another registered file. Keeps the changelog in sync.

Usage:
  python scripts/mark_document.py done <source_url> <md_path>
  python scripts/mark_document.py duplicate <source_url> <canonical_source_url>
  python scripts/mark_document.py skip <source_url> "<reason>"
"""
import json
import sys
from datetime import date
from pathlib import Path

STATE_FILE = Path("raw_downloads/state.json")


def main() -> int:
    if len(sys.argv) < 4:
        print(__doc__)
        return 2
    action, url, arg = sys.argv[1], sys.argv[2], sys.argv[3]
    state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    meta = state["files"].get(url)
    if not meta:
        print(f"URL not registered in state: {url}")
        return 1
    today = date.today().isoformat()
    if action == "done":
        meta["status"] = "done"
        meta["md_path"] = arg
        note = f"Formatted to Markdown: {Path(arg).name}"
    elif action == "duplicate":
        meta["status"] = "duplicate"
        meta["duplicate_of"] = arg
        note = f"Content duplicate of {arg} (not formatted separately)"
    elif action == "skip":
        meta["status"] = "skipped"
        meta["review_notes"] = arg
        note = f"Skipped: {arg}"
    else:
        print(f"Unknown action: {action}")
        return 2
    state["changes"].append(
        {"date": today, "action": action, "source_id": meta.get("source_id", "-"), "url": url,
         "file": meta.get("link_text", "-"), "note": note}
    )
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(f"{action}: {meta.get('link_text')} -> {arg}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
