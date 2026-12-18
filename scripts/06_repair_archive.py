"""
Repair pass for the rules archive: quarantine Markdown files whose YAML
frontmatter is missing/malformed (typically produced by an automated
formatting run that could not parse the model output), and reset their
registry entries to pending_ai so they can be re-formatted.

Run when nothing else is writing raw_downloads/state.json.

Usage:
  python scripts/06_repair_archive.py --dry-run
  python scripts/06_repair_archive.py
"""
import argparse
import json
import shutil
from pathlib import Path

import yaml

RULES_DIR = Path("docs/rules")
STATE_FILE = Path("raw_downloads/state.json")
QUARANTINE = Path("raw_downloads/quarantine")


def bad_frontmatter(path: Path) -> bool:
    text = path.read_text(encoding="utf-8", errors="ignore")
    if not text.startswith("---"):
        return True
    parts = text.split("---", 2)
    if len(parts) < 3:
        return True
    try:
        meta = yaml.safe_load(parts[1])
    except yaml.YAMLError:
        return True
    return not isinstance(meta, dict) or not meta.get("title")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    bad = [p for p in sorted(RULES_DIR.rglob("*.md")) if bad_frontmatter(p)]
    if not bad:
        print("No malformed rule files found.")
        return 0

    state = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {"files": {}, "changes": []}
    by_md = {str(v.get("md_path", "")).replace("\\", "/"): u for u, v in state.get("files", {}).items() if v.get("md_path")}

    for p in bad:
        rel = p.relative_to(RULES_DIR.parent.parent).as_posix() if str(p).startswith(str(RULES_DIR.parent.parent)) else p.as_posix()
        rel = p.as_posix().replace("\\", "/")
        url = next((u for md, u in by_md.items() if md.endswith(p.name)), None)
        print(f"{'WOULD QUARANTINE' if args.dry_run else 'QUARANTINE'}: {p}" + (f"  (registry entry -> pending_ai)" if url else ""))
        if args.dry_run:
            continue
        QUARANTINE.mkdir(parents=True, exist_ok=True)
        shutil.move(str(p), QUARANTINE / p.name)
        if url:
            state["files"][url]["status"] = "pending_ai"
            state["files"][url].pop("md_path", None)

    if not args.dry_run:
        STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
        print(f"\nQuarantined {len(bad)} file(s) -> {QUARANTINE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
