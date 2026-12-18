import re
import sys
from pathlib import Path

import yaml

RULES_DIR = Path("docs/rules")
TAXONOMY_FILE = Path("config/taxonomy.yaml")

REQUIRED_FIELDS = {"title", "rule_code", "department", "category", "tags", "document_type", "status", "source_url"}
US_SPELLING_WARN = re.compile(
    r"\b(program|color|honor|center|license|favor|authorization|regularization|scrutinize|canceled|traveled)\b",
    re.I,
)


def parse_frontmatter(path: Path):
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return None, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None, text
    return yaml.safe_load(parts[1]) or {}, parts[2]


def main():
    tax = yaml.safe_load(TAXONOMY_FILE.read_text(encoding="utf-8")) or {}
    valid_cats = {c["id"] for c in tax.get("categories", [])}
    valid_tags = set(tax.get("tags", []))

    errors, warnings, known_codes, amend_refs = [], [], set(), []
    files = sorted(p for p in RULES_DIR.rglob("*.md") if p.name != "_index.md") if RULES_DIR.exists() else []

    for f in files:
        meta, body = parse_frontmatter(f)
        if meta is None:
            errors.append(f"{f}: Missing or malformed YAML frontmatter")
            continue

        missing = REQUIRED_FIELDS - set(meta.keys())
        if missing:
            errors.append(f"{f}: Missing frontmatter fields: {sorted(missing)}")

        if meta.get("category") not in valid_cats:
            errors.append(f"{f}: Unapproved category '{meta.get('category')}'")

        for t in meta.get("tags") or []:
            if t not in valid_tags:
                errors.append(f"{f}: Unapproved tag '{t}'")

        if meta.get("rule_code"):
            known_codes.add(str(meta["rule_code"]))
        if str(meta.get("document_type", "")).lower() == "amendment" and meta.get("amends"):
            amend_refs.append((f, str(meta["amends"])))

        if body.count("<details>") != body.count("</details>"):
            errors.append(f"{f}: Unclosed <details> tag")

        us_hits = sorted(set(m.group(1).lower() for m in US_SPELLING_WARN.finditer(body)))
        if us_hits:
            warnings.append(f"{f}: Possible US spellings (verify British English): {us_hits}")

    for f, target in amend_refs:
        if target not in known_codes:
            warnings.append(f"{f}: Orphaned amendment — target rule_code '{target}' not found in archive")

    for w in warnings:
        print(f"[WARN] {w}")
    for e in errors:
        print(f"[ERROR] {e}")

    if errors:
        print(f"\nValidation failed with {len(errors)} error(s).")
        sys.exit(1)
    print(f"Validation passed ({len(files)} files checked, {len(warnings)} warning(s)).")


if __name__ == "__main__":
    main()
