"""
Stage the Markdown archive for the Hugo/Geekdoc site.

Copies docs/**/*.md into hugo/content/ (the Hugo contentDir), adds minimal
front matter when a page has none (title from the first H1 or the filename),
and rewrites relative '.md' links to Hugo pretty URLs (strip the extension,
keep the path, append a trailing slash) so cross-page links keep working.

Usage: python scripts/07_hugo_stage.py
"""
import re
import shutil
from pathlib import Path

SRC = Path("docs")
OUT = Path("hugo/content")
STATIC_OUT = Path("hugo/static")

# ](relative/path.md#anchor) -> ](relative/path/#anchor) ; skips absolute URLs
LINK_RE = re.compile(r"\]\((?!https?://|mailto:|#|/)([^)\s]+?)\.md(#[^)\s]*)?\)")


def stage_text(text: str, stem: str) -> str:
    text = LINK_RE.sub(lambda m: f"]({m.group(1)}/{m.group(2) or ''})", text)
    if not text.lstrip().startswith("---"):
        m = re.search(r"(?m)^#\s+(.+)$", text)
        title = m.group(1).strip() if m else stem.replace("-", " ").replace("_", " ").title()
        title = title.replace('"', "'")
        text = f'---\ntitle: "{title}"\n---\n\n{text}'
    return text


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    count = 0
    for src in sorted(SRC.rglob("*.md")):
        rel = src.relative_to(SRC)
        if rel.as_posix() == "index.md":
            rel = Path("_index.md")  # the archive index is the Hugo home page
        dst = OUT / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(stage_text(src.read_text(encoding="utf-8", errors="ignore"), src.stem), encoding="utf-8")
        count += 1
    llms = SRC / "llms.txt"
    if llms.exists():
        STATIC_OUT.mkdir(parents=True, exist_ok=True)
        shutil.copy2(llms, STATIC_OUT / "llms.txt")
    print(f"staged {count} page(s) -> {OUT}")


if __name__ == "__main__":
    main()
