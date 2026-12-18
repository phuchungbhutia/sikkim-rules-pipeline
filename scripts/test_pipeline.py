import py_compile
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = [
    "scripts/00_drive_inventory.py",
    "scripts/01_drive_ingest.py",
    "scripts/01_scraper.py",
    "scripts/02_extractor.py",
    "scripts/03_ai_formatter.py",
    "scripts/04_build_index.py",
    "scripts/05_validate.py",
    "scripts/app_ingest.py",
]
REQUIRED_FILES = [
    "config/sources.yaml",
    "config/taxonomy.yaml",
    "config/ai_prompts.md",
]


def main():
    failed = False
    print("1. Checking required config files...")
    for rel in REQUIRED_FILES:
        p = ROOT / rel
        if not p.exists():
            print(f"  [MISSING] {rel}")
            failed = True
        else:
            print(f"  [OK] {rel}")

    print("\n2. Checking Python syntax across all scripts...")
    for rel in SCRIPTS:
        p = ROOT / rel
        if not p.exists():
            print(f"  [MISSING] {rel}")
            failed = True
            continue
        try:
            py_compile.compile(str(p), doraise=True)
            print(f"  [OK] {rel}")
        except py_compile.PyCompileError as e:
            print(f"  [SYNTAX ERROR] {rel}: {e}")
            failed = True

    print("\n3. Running validator (05_validate.py)...")
    res = subprocess.run([sys.executable, str(ROOT / "scripts/05_validate.py")], cwd=ROOT)
    if res.returncode != 0:
        failed = True

    print("\n4. Running index builder (04_build_index.py)...")
    res = subprocess.run([sys.executable, str(ROOT / "scripts/04_build_index.py")], cwd=ROOT)
    if res.returncode != 0:
        failed = True

    if failed:
        print("\nSelf-check finished WITH ERRORS.")
        sys.exit(1)
    print("\nAll checks passed — pipeline is ready!")


if __name__ == "__main__":
    main()
