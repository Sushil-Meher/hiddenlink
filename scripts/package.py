"""Build the submission zip: source, built dashboard, processed data and every evaluation result.

  python scripts/package.py

Left out: secrets (.env), the virtual environment and node_modules (rebuilt from the lock files), caches, and the
690 MB of source PDFs (re-downloadable with scripts/fetch_reports.py from data/reference/report_sources.csv).
"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "HiddenLink-ARH-EX-000019.zip"
TOP = ["README.md", "HiddenLink-Guide.pdf", "HiddenLink-Presentation.pptx", "pyproject.toml", "requirements.lock.txt", ".env.example", ".gitignore",
       "backend", "web", "scripts", "docs", "experiments", "data/reference", "data/processed"]
SKIP_DIRS = {"__pycache__", "node_modules", ".pytest_cache", ".ruff_cache", ".hypothesis", ".venv", "dist_old"}
SKIP_FILES = {".env"}


def files():
    for top in TOP:
        p = ROOT / top
        if p.is_file():
            yield p
            continue
        for f in sorted(p.rglob("*")):
            rel = f.relative_to(ROOT)
            if f.is_file() and not (set(rel.parts) & SKIP_DIRS) and f.name not in SKIP_FILES:
                yield f


def main() -> None:
    OUT.parent.mkdir(exist_ok=True)
    n = 0
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in files():
            z.write(f, Path("HiddenLink") / f.relative_to(ROOT))
            n += 1
    names = zipfile.ZipFile(OUT).namelist()
    assert not any(Path(x).name == ".env" for x in names), "secrets must not be packaged"
    assert not any("/personal/" in x for x in names), "personal notes must not be packaged"
    print(f"{OUT.relative_to(ROOT)}: {n} files, {OUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
