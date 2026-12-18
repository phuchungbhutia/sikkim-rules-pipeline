"""
Stage the Markdown archive for the Hugo/Geekdoc site.

Copies docs/**/*.md into hugo/content/ (the Hugo contentDir), adds minimal
front matter when a page has none (title from the first H1 or the filename),
and rewrites relative '.md' links to Hugo pretty URLs (strip the extension,
keep the path, append a trailing slash) so cross-page links keep working.

Usage: python scripts/07_hugo_stage.py
"""
import html
import re
import shutil
from pathlib import Path

import yaml

SRC = Path("docs")
OUT = Path("hugo/content")
STATIC_OUT = Path("hugo/static")
DATA_OUT = Path("hugo/data")
TAXONOMY = Path("config/taxonomy.yaml")

# ](relative/path.md#anchor) -> ](relative/path/#anchor) ; skips absolute URLs
LINK_RE = re.compile(r"\]\((?!https?://|mailto:|#|/)([^)\s]+?)\.md(#[^)\s]*)?\)")


def stage_text(text: str, stem: str) -> str:
    text = LINK_RE.sub(lambda m: f"]({m.group(1)}/{m.group(2) or ''})", text)
    if text.lstrip().startswith("---"):
        # Hugo feeds a taxonomy from the PLURAL front matter key only; the
        # archive contract uses `category:` (singular), so mirror it here.
        parts = text.split("---", 2)
        if len(parts) >= 3:
            fm, body = parts[1], parts[2]
            m = re.search(r'(?m)^category:\s*"?([^"\n]+?)"?\s*$', fm)
            if m and "categories:" not in fm:
                fm = fm.rstrip("\n") + f'\ncategories: ["{m.group(1).strip()}"]\n'
            text = "---" + fm + "---" + body
    else:
        m = re.search(r"(?m)^#\s+(.+)$", text)
        title = m.group(1).strip() if m else stem.replace("-", " ").replace("_", " ").title()
        title = title.replace('"', "'")
        text = f'---\ntitle: "{title}"\n---\n\n{text}'
    return text


def page_title(path: Path) -> str:
    """Title from the staged page's YAML frontmatter (or the filename)."""
    m = re.search(r'(?m)^title:\s*"?(.*?)"?\s*$', path.read_text(encoding="utf-8", errors="ignore")[:2000])
    return m.group(1) if m else path.stem.replace("-", " ").title()


def write_section_indexes(labels: dict) -> int:
    """Give every content directory an _index.md so Hugo renders a landing page."""
    made = 0
    for directory in sorted(p for p in OUT.rglob("*") if p.is_dir()):
        idx = directory / "_index.md"
        if idx.exists():
            continue
        name = directory.name
        title = labels.get(name, name.replace("-", " ").replace("_", " ").title())
        items = []
        for child in sorted(directory.iterdir()):
            if child.is_dir():
                items.append(f"- [{child.name.replace('-', ' ').title()}]({child.name}/)")
            elif child.suffix == ".md" and child.name != "_index.md":
                items.append(f"- [{page_title(child)}]({child.stem}/)")
        body = "Documents in this category:\n\n" + "\n".join(items) + "\n" if items else ""
        idx.write_text(f'---\ntitle: "{title}"\n---\n\n{body}', encoding="utf-8")
        made += 1
    return made


def index_tree() -> str:
    """Collapsible <details> tree of links for the home page, from the staged pages."""
    rules_dir = OUT / "rules"
    if not rules_dir.exists():
        return ""
    parts = ['<details class="book-index-tree">', "<summary>Index of rules</summary>"]
    for cat in sorted(p for p in rules_dir.iterdir() if p.is_dir()):
        docs = sorted(f for f in cat.glob("*.md") if f.name != "_index.md")
        subdirs = sorted(p for p in cat.iterdir() if p.is_dir())
        if not docs and not subdirs:
            continue
        label = html.escape(cat.name.replace("-", " ").title())
        parts.append(f"<details><summary>{label} ({len(docs)})</summary><ul>")
        for f in docs:
            parts.append(f'<li><a href="rules/{cat.name}/{f.stem}/">{html.escape(page_title(f))}</a></li>')
        for sd in subdirs:
            sdocs = sorted(x for x in sd.glob("*.md") if x.name != "_index.md")
            if sdocs:
                parts.append(f"<li>{html.escape(sd.name.replace('-', ' ').title())}<ul>")
                for f in sdocs:
                    parts.append(f'<li><a href="rules/{cat.name}/{sd.name}/{f.stem}/">{html.escape(page_title(f))}</a></li>')
                parts.append("</ul></li>")
        parts.append("</ul></details>")
    parts.append("</details>")
    return "\n".join(parts)


def inject_index_tree(tree: str) -> None:
    """Insert the tree below the home page's intro paragraph."""
    home = OUT / "_index.md"
    if not tree or not home.exists():
        return
    lines = home.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if "Consolidated, searchable Markdown archive" in line:
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            lines[j:j] = ["", tree, ""]
            break
    home.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    labels = {}
    if TAXONOMY.exists():
        tax = yaml.safe_load(TAXONOMY.read_text(encoding="utf-8")) or {}
        labels = {c["id"]: c["label"] for c in tax.get("categories", [])}
        DATA_OUT.mkdir(parents=True, exist_ok=True)
        (DATA_OUT / "categories.yaml").write_text(yaml.safe_dump(labels, allow_unicode=True), encoding="utf-8")

    count = 0
    for src in sorted(SRC.rglob("*.md")):
        rel = src.relative_to(SRC)
        if rel.as_posix() == "index.md":
            rel = Path("_index.md")  # the archive index is the Hugo home page
        dst = OUT / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(stage_text(src.read_text(encoding="utf-8", errors="ignore"), src.stem), encoding="utf-8")
        # keep the original Markdown downloadable at /original/<same path>
        original = STATIC_OUT / "original" / rel
        original.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, original)
        count += 1
    sections = write_section_indexes(labels)
    inject_index_tree(index_tree())
    llms = SRC / "llms.txt"
    if llms.exists():
        STATIC_OUT.mkdir(parents=True, exist_ok=True)
        shutil.copy2(llms, STATIC_OUT / "llms.txt")
    print(f"staged {count} page(s) + {sections} section index(es) -> {OUT}")


if __name__ == "__main__":
    main()
