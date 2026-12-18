import json
from collections import defaultdict
from pathlib import Path

import yaml

DOCS_DIR = Path("docs")
RULES_DIR = DOCS_DIR / "rules"
TAXONOMY_FILE = Path("config/taxonomy.yaml")
STATE_FILE = Path("raw_downloads/state.json")


def load_taxonomy() -> dict:
    if not TAXONOMY_FILE.exists():
        return {}
    data = yaml.safe_load(TAXONOMY_FILE.read_text(encoding="utf-8")) or {}
    return {c["id"]: c["label"] for c in data.get("categories", [])}


def parse_frontmatter(md_path: Path) -> dict:
    text = md_path.read_text(encoding="utf-8")
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            try:
                return yaml.safe_load(parts[1]) or {}
            except yaml.YAMLError:
                pass
    return {"title": md_path.stem, "department": md_path.parent.name, "tags": []}


def build_tree(root: Path, prefix: str = "") -> list[str]:
    lines = []
    entries = sorted(p for p in root.iterdir() if not p.name.startswith("."))
    for i, entry in enumerate(entries):
        connector = "└── " if i == len(entries) - 1 else "├── "
        lines.append(f"{prefix}{connector}{entry.name}")
        if entry.is_dir():
            ext = "    " if i == len(entries) - 1 else "│   "
            lines.extend(build_tree(entry, prefix + ext))
    return lines


def main():
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    RULES_DIR.mkdir(parents=True, exist_ok=True)
    cat_labels = load_taxonomy()
    rows, llms_lines = [], ["# Sikkim & Central Government Rules Archive\n"]
    by_category, by_tag, amendments_by_code = defaultdict(list), defaultdict(list), defaultdict(list)
    base_rules = {}

    if RULES_DIR.exists():
        for md_file in sorted(RULES_DIR.rglob("*.md")):
            if md_file.name == "_index.md":
                continue
            meta = parse_frontmatter(md_file)
            rel = md_file.relative_to(DOCS_DIR).as_posix()
            title = meta.get("title", md_file.stem)
            code = meta.get("rule_code") or "-"
            cat_id = meta.get("category") or "uncategorized"
            cat_label = cat_labels.get(cat_id, cat_id)
            doc_type = meta.get("document_type") or "-"
            status = meta.get("status") or "-"
            eff_date = meta.get("effective_date") or "-"
            tags = meta.get("tags") or []

            for t in tags:
                by_tag[t].append((title, rel, code, status))
            by_category[cat_id].append((title, rel, code, doc_type, status, eff_date))
            rows.append(
                f"| [{title}]({rel}) | `{code}` | {cat_label} | {doc_type} | `{status}` | {eff_date} | {' '.join(f'`{t}`' for t in tags[:4])} |"
            )
            llms_lines.append(
                f"- [{title}]({rel}) | Code: {code} | Category: {cat_id} | Status: {status} | Effective: {eff_date}"
            )

            if str(doc_type).lower() == "amendment" and meta.get("amends"):
                amendments_by_code[str(meta["amends"])].append(
                    {"title": title, "rel": rel, "date": eff_date, "notif": meta.get("notification_no") or "-"}
                )
            elif code != "-":
                base_rules[str(code)] = {"title": title, "rel": rel}

    matrix_lines = ["| Base Rule | Code | Amendments & Linked Notifications |", "| :--- | :--- | :--- |"]
    for code in sorted(set(base_rules) | set(amendments_by_code)):
        base = base_rules.get(code)
        base_cell = f"[{base['title']}]({base['rel']})" if base else "*(Base rule not yet indexed)*"
        amends_list = sorted(amendments_by_code.get(code, []), key=lambda x: str(x["date"]))
        amends_cell = (
            "<br>".join(f"[{a['title']}]({a['rel']}) (`{a['notif']}`, {a['date']})" for a in amends_list)
            if amends_list
            else "*(None recorded)*"
        )
        matrix_lines.append(f"| {base_cell} | `{code}` | {amends_cell} |")

    tree = "\n".join(build_tree(RULES_DIR)) if RULES_DIR.exists() and any(RULES_DIR.iterdir()) else "(empty)"

    index_md = (
        "# Sikkim & Central Government Rules Archive\n\n"
        "Consolidated, searchable Markdown archive of official rules, codes, manuals, and amendments.\n\n"
        "## Master Index\n\n"
        "| Rule / Document | Code | Category | Type | Status | Effective Date | Tags |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
        + "\n".join(rows)
        + "\n\n## Amendment Matrix\n\n"
        + "\n".join(matrix_lines)
        + "\n\n## Directory Tree\n\n```text\nrules/\n"
        + tree
        + "\n```\n"
        + "\n## Copyright & Disclaimer\n\n"
        + "- The archived texts are official Government publications: Government of Sikkim "
        + "notifications, gazettes, codes and manuals, and Central Government of India reference "
        + "manuals. Copyright in the original documents belongs to the respective Governments "
        + "(Government of Sikkim / Government of India) or their departments.\n"
        + "- They are reproduced here verbatim, including any copyright notice printed in them, "
        + "for public access to official rules. No ownership is claimed over the statutory texts.\n"
        + "- The [MIT licence](https://github.com/phuchungbhutia/sikkim-rules-pipeline/blob/main/LICENSE) applies only to the pipeline code and to the formatting of "
        + "this archive, not to the archived documents.\n"
        + "- This is an unofficial archive: the official printed Gazette or the authoritative "
        + "departmental copy remains final in case of any discrepancy.\n"
    )
    (DOCS_DIR / "index.md").write_text(index_md, encoding="utf-8")

    cat_md = ["# Browse Rules by Category\n"]
    if not by_category:
        cat_md.append("*(No rules indexed yet. Add files under `docs/rules/<category>/` and re-run this script.)*\n")
    for cid in sorted(by_category):
        cat_md.append(f"## {cat_labels.get(cid, cid)} (`{cid}`)\n")
        cat_md.append("| Document | Code | Type | Status | Effective Date |")
        cat_md.append("| :--- | :--- | :--- | :--- | :--- |")
        for title, rel, code, doc_type, status, eff_date in by_category[cid]:
            cat_md.append(f"| [{title}]({rel}) | `{code}` | {doc_type} | `{status}` | {eff_date} |")
        cat_md.append("")
    (DOCS_DIR / "categories.md").write_text("\n".join(cat_md), encoding="utf-8")

    tag_md = ["# Browse Rules by Tag\n"]
    if not by_tag:
        tag_md.append("*(No tags yet.)*\n")
    for t in sorted(by_tag):
        tag_md.append(f"### `{t}` ({len(by_tag[t])})\n")
        for title, rel, code, status in by_tag[t]:
            tag_md.append(f"- [{title}]({rel}) — `{code}` (`{status}`)")
        tag_md.append("")
    (DOCS_DIR / "tags.md").write_text("\n".join(tag_md), encoding="utf-8")

    (DOCS_DIR / "llms.txt").write_text("\n".join(llms_lines) + "\n", encoding="utf-8")

    if STATE_FILE.exists():
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        cl_lines = [
            "# Scraping & Amendment Changelog\n",
            "| Date | Action | Source | File | Note | URL |",
            "| :--- | :--- | :--- | :--- | :--- | :--- |",
        ]
        for c in reversed(state.get("changes", [])):
            note = c.get("note", "-")
            url = c.get("url", "")
            src = c.get("source_id", "-")
            fname = c.get("file", "-")
            cl_lines.append(
                f"| {c.get('date', '-')} | `{c.get('action', '-')}` | {src} | {fname} | {note} | [Source]({url}) |"
            )
        (DOCS_DIR / "changelog.md").write_text("\n".join(cl_lines) + "\n", encoding="utf-8")
    else:
        (DOCS_DIR / "changelog.md").write_text("# Scraping & Amendment Changelog\n\n*(No changelog recorded yet.)*\n", encoding="utf-8")

    print("Built index.md, categories.md, tags.md, changelog.md, and llms.txt.")


if __name__ == "__main__":
    main()
