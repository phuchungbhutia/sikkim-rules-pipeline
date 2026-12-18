"""
Post-process (and lint) formatted rule Markdown.

Runs automatically after a document is written by 03_ai_formatter.py or saved
by app_ingest.py, and can be run by hand over the whole archive.

Fixes (safe, conservative, body only - never the YAML frontmatter):
  * TOC page numbers: dot-leader lines ending in a page number or range lose
    both the leader and the page number ("SECTION 1 : ... ....... 1-5").
  * Inline enumerations: runs of >= 3 consecutive Roman ((i),(ii),(iii)...) or
    letter ((a),(b),(c)... starting at a) markers each followed by a
    capitalised sentence are split onto their own lines. Citations such as
    "section 5(i)" or "clauses (i) and (ii)" are left untouched, and nested
    markers inside a parent item stay inline.
  * Inline notes: "Note 1 :-", "Note 2 :" occurring mid-paragraph are split
    into separate blocks.

Lints (reported, never auto-changed):
  * possible flattened tables (long lines dense with numbers)
  * paragraphs still containing 2 inline Roman markers

Usage:
  python scripts/08_postprocess.py --lint [paths...]     # report only
  python scripts/08_postprocess.py --fix  [paths...]     # rewrite files
Paths may be files or directories (default docs/rules).
"""
import argparse
import re
import sys
from pathlib import Path

ROMAN = ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii"]
ROMAN_RE = re.compile(r"(?<![\w.])\((i|ii|iii|iv|v|vi|vii|viii|ix|x|xi|xii)\)\s+(?=[A-Z(‘“\"])")
LETTER_RE = re.compile(r"(?<![\w.])\(([a-h])\)\s+(?=[A-Z(‘“\"])")
TOC_TAIL = re.compile(r"\d{1,4}(?:\s*[-–]\s*\d{1,4})?\s*$")
TOC_LEADER = re.compile(r"(?:\.{4,}|…{2,}|(?:\.\s){5,})\s*$")


def strip_toc_page(line: str) -> tuple[str, bool]:
    """Remove a dot leader + trailing page number from a TOC-like line.

    Done procedurally (regex only on the short tail) to avoid catastrophic
    backtracking on long lines.
    """
    if len(line) > 400 or line.lstrip().startswith("|"):
        return line, False
    m = TOC_TAIL.search(line)
    if not m:
        return line, False
    head = line[: m.start()]
    if not TOC_LEADER.search(head):
        return line, False
    return re.sub(r"[\s.…]+$", "", head).rstrip(), True
NOTE_RE = re.compile(r"(?<=\S)[ \t]+(?=Note\s*\d+\s*:[–-]?)")
NUM_TOKEN = re.compile(r"\b\d+(?:[.,]\d+)?\b")

FENCE = re.compile(r"^(```|~~~)")
HEADING_BODY = re.compile(r"^(#{1,6}\s+.*?\{#[\w.-]+\})[ \t]+(\S.*)$")


def split_body(text: str) -> tuple[str, str]:
    """Return (frontmatter, body). Frontmatter is '' when absent."""
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            return "---" + parts[1] + "---", parts[2]
    return "", text


def longest_consecutive(values: list[int]) -> list[int]:
    best, cur = [], []
    for idx, v in enumerate(values):
        if cur and v == values[cur[-1]] + 1:
            cur.append(idx)
        else:
            if len(cur) > len(best):
                best = cur
            cur = [idx]
    return cur if len(cur) > len(best) else best


def split_runs(par: str) -> list[str]:
    """Split one paragraph at consecutive marker runs (Roman, then letters)."""
    out = [par]
    for regex, index in ((ROMAN_RE, ROMAN), (LETTER_RE, [chr(c) for c in range(ord("a"), ord("i"))])):
        new_out = []
        for piece in out:
            matches = list(regex.finditer(piece))
            if len(matches) < 3:
                new_out.append(piece)
                continue
            vals = [index.index(m.group(1)) for m in matches]
            run = longest_consecutive(vals)
            if len(run) < 3 or (regex is LETTER_RE and vals[run[0]] != 0):
                new_out.append(piece)
                continue
            cuts = [matches[i].start() for i in run]
            prev = 0
            for c in cuts:
                if c > prev:
                    new_out.append(piece[prev:c].rstrip())
                prev = c
            new_out.append(piece[prev:].strip())
        out = new_out
    return [p for p in out if p.strip()]


FOOTER = "## References & Source Attribution"


def dedupe_footers(text: str) -> tuple[str, int]:
    """Keep only the final attribution footer; drop ones left mid-document by chunked formatting."""
    lines = text.splitlines()
    idxs = [i for i, ln in enumerate(lines) if ln.strip() == FOOTER]
    if len(idxs) < 2:
        return text, 0
    drop = set()
    for i in idxs[:-1]:
        j = i
        while j < len(lines):
            ln = lines[j]
            if j > i and ln.strip() and not ln.startswith(("- ", ">", " ", "\t")):
                break
            drop.add(j)
            j += 1
    return "\n".join(ln for k, ln in enumerate(lines) if k not in drop), len(idxs) - 1


def process_body(body: str) -> tuple[str, dict]:
    stats = {"toc": 0, "notes": 0, "enum": 0, "heading_body": 0, "footer_dupes": 0, "table_candidates": 0, "inline_roman_left": 0}
    lines = body.splitlines()
    cleaned = []
    for line in lines:
        line, stripped = strip_toc_page(line)
        if stripped:
            stats["toc"] += 1
        if (not line.lstrip().startswith(("|", "#", ">", "-", "*")) and len(line) > 120
                and len(NUM_TOKEN.findall(line)) >= 8):
            stats["table_candidates"] += 1
        cleaned.append(line)

    out, block, in_fence = [], [], False

    def flush():
        nonlocal block
        if not block:
            return
        text = "\n".join(block)
        block = []
        first = text.lstrip()
        if first.startswith(("#", "|", "```", "~~~")):
            out.append(text)
            return
        notes = len(NOTE_RE.findall(text))
        stats["notes"] += notes
        text = NOTE_RE.sub("\n\n", text)

        pieces, changed = [], notes > 0
        for par in re.split(r"(\n{2,})", text):
            if par.startswith("\n") or not par.strip():
                pieces.append(par)
                continue
            if par.startswith("    "):  # indented code block: leave untouched
                pieces.append(par)
                continue
            split = split_runs(par)
            if len(split) > 1:
                stats["enum"] += len(split) - 1
                changed = True
                pieces.append("\n\n".join(split))
            else:
                pieces.append(par)
        joined = "".join(pieces)
        if len(ROMAN_RE.findall(joined)) >= 2 and not changed:
            stats["inline_roman_left"] += 1
        out.append(joined)

    for line in cleaned:
        if FENCE.match(line.strip()):
            in_fence = not in_fence
            flush()
            out.append(line)
            continue
        if in_fence:
            out.append(line)
            continue
        if not line.strip():
            flush()
            out.append(line)
            continue
        m = HEADING_BODY.match(line)
        if m:  # heading merged with its body on one line
            flush()
            out.append(m.group(1))
            out.append("")
            block.append(m.group(2))
            stats["heading_body"] += 1
            continue
        block.append(line)
    flush()
    final, removed = dedupe_footers("\n".join(out))
    stats["footer_dupes"] += removed
    return final, stats


def process_file(path: Path, fix: bool) -> dict:
    original = path.read_text(encoding="utf-8", errors="ignore")
    fm, body = split_body(original)
    new_body, stats = process_body(body)
    if original.endswith("\n") and not new_body.endswith("\n"):
        new_body += "\n"
    changed = new_body != body
    if fix and changed:
        # newline="\n": never convert LF files to CRLF on Windows
        path.write_text(fm + new_body, encoding="utf-8", newline="\n")
    stats["changed"] = changed
    return stats


def collect(paths: list[str]) -> list[Path]:
    files = []
    for p in paths:
        path = Path(p)
        if path.is_dir():
            files.extend(sorted(path.rglob("*.md")))
        elif path.exists():
            files.append(path)
    return files


def main() -> int:
    ap = argparse.ArgumentParser(description="Post-process and lint formatted rule Markdown")
    ap.add_argument("paths", nargs="*", default=["docs/rules"], help="Files or directories (default docs/rules)")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--fix", action="store_true", help="Rewrite files with the safe fixes")
    group.add_argument("--lint", action="store_true", help="Report only (default)")
    args = ap.parse_args()

    totals = {"toc": 0, "notes": 0, "enum": 0, "heading_body": 0, "footer_dupes": 0, "table_candidates": 0, "inline_roman_left": 0, "changed": 0}
    for f in collect(args.paths):
        st = process_file(f, fix=args.fix)
        for k in totals:
            totals[k] += int(bool(st.get(k))) if k == "changed" else st.get(k, 0)
        flags = ", ".join(f"{k}={st[k]}" for k in ("toc", "notes", "enum", "heading_body", "footer_dupes", "table_candidates", "inline_roman_left") if st.get(k))
        if flags or st["changed"]:
            print(f"{f}: {flags}{'  (rewritten)' if args.fix and st['changed'] else ''}")
    print("\nTotals:", ", ".join(f"{k}={v}" for k, v in totals.items()))
    if not args.fix:
        print("Lint only. Re-run with --fix to apply the safe fixes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
