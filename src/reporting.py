"""Helpers for writing Markdown reports and converting them to PDF/DOCX."""
import shutil
import subprocess
from pathlib import Path

import pandas as pd

import config as C


def md_table(df: pd.DataFrame, floatfmt="{:,.2f}") -> str:
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_float_dtype(df[c]):
            df[c] = df[c].map(lambda v: "" if pd.isna(v) else floatfmt.format(v))
        elif pd.api.types.is_integer_dtype(df[c]):
            df[c] = df[c].map(lambda v: "" if pd.isna(v) else f"{v:,}")
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for row in df.astype(str).values:
        lines.append("| " + " | ".join(v.replace("|", "\\|").replace("\n", " ") for v in row) + " |")
    return "\n".join(lines)


def publish(md_path: Path, formats=("pdf", "docx")):
    """Convert a Markdown file to PDF (via HTML + headless Chrome) and DOCX next to it."""
    try:
        _convert(md_path, formats)
    except (ImportError, OSError, RuntimeError, subprocess.CalledProcessError) as e:
        print(f"[reporting] skipped PDF/DOCX export of {Path(md_path).name}: {e}")


def _convert(md_path, formats):
    import pypandoc
    md_path = Path(md_path)
    css = C.ROOT / "docs" / "style.css"
    res = f"{md_path.parent}:{C.ROOT / 'docs'}"
    if "docx" in formats:
        pypandoc.convert_file(str(md_path), "docx", outputfile=str(md_path.with_suffix(".docx")),
                              extra_args=[f"--resource-path={res}"])
    if "pdf" in formats:
        html = md_path.with_suffix(".html")
        pypandoc.convert_file(str(md_path), "html", outputfile=str(html),
                              extra_args=["--standalone", "--embed-resources", f"--css={css}", f"--resource-path={res}"])
        chrome = _find_chrome()
        pdf = md_path.with_suffix(".pdf").resolve()
        html_url = "file:///" + html.resolve().as_posix()
        if chrome is None:
            html.unlink(missing_ok=True)
            raise RuntimeError("no Chrome/Chromium/Edge found for PDF export")
        subprocess.run([chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                        f"--print-to-pdf={pdf}", html_url],
                       check=True, capture_output=True)
        html.unlink(missing_ok=True)
        if not pdf.exists():
            raise RuntimeError("Chrome finished but no PDF was written")


def _find_chrome():
    for name in ("google-chrome", "chrome", "chromium", "chrome.exe"):
        p = shutil.which(name)
        if p:
            return p
    for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
        if Path(p).exists():
            return p
    return None
