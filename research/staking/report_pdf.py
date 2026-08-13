"""Render REPORT.md to a printable HTML, then to PDF via headless Chrome.

Usage: python3 report_pdf.py [output.pdf]
Needs `markdown` and a Chrome/Chromium binary (see CHROME_CANDIDATES).
"""
import glob
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

import markdown

HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE / "REPORT.md"
HTML = HERE / "REPORT.html"

CHROME_CANDIDATES = [
    "google-chrome",
    "chromium",
    "chromium-browser",
    *glob.glob("/opt/.devin/chrome/chrome/*/chrome-linux64/chrome"),
]

CSS = """
@page { size: A4; margin: 16mm 14mm; }
body { font-family: "DejaVu Sans", sans-serif; font-size: 10pt; line-height: 1.45;
       color: #111; }
h1 { font-size: 19pt; border-bottom: 2px solid #333; padding-bottom: 4px; }
h2 { font-size: 14pt; margin-top: 20px; border-bottom: 1px solid #bbb; }
h3 { font-size: 11.5pt; margin-top: 14px; }
code, pre { font-family: "DejaVu Sans Mono", monospace; font-size: 8.5pt;
            background: #f4f4f4; }
pre { padding: 7px; border: 1px solid #ddd; white-space: pre-wrap; }
table { border-collapse: collapse; width: 100%; font-size: 7.5pt; margin: 8px 0;
        page-break-inside: avoid; }
th, td { border: 1px solid #ccc; padding: 2px 4px; text-align: right; }
th { background: #eee; }
td:first-child, th:first-child { text-align: left; }
img { max-width: 100%; page-break-inside: avoid; }
blockquote { border-left: 3px solid #ccc; margin-left: 0; padding-left: 10px;
             color: #444; }
h2 { page-break-after: avoid; }
"""

text = SRC.read_text(encoding="utf-8")
# Point relative image links at the on-disk files so Chrome can load them.
text = re.sub(
    r"\]\((results/[^)]+)\)",
    lambda m: "](%s)" % (SRC.parent / m.group(1)).as_uri(),
    text,
)

html = markdown.markdown(text, extensions=["tables", "fenced_code", "toc", "sane_lists"])
HTML.write_text(
    "<!doctype html><html lang='uk'><head><meta charset='utf-8'>"
    f"<style>{CSS}</style></head><body>{html}</body></html>",
    encoding="utf-8",
)
print("saved", HTML)

pdf = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else HERE / "REPORT.pdf").resolve()
chrome = next((c for c in CHROME_CANDIDATES if shutil.which(c) or pathlib.Path(c).exists()), None)
if chrome is None:
    sys.exit("no Chrome binary found; open %s and print it manually" % HTML)

with tempfile.TemporaryDirectory() as profile:
    subprocess.run(
        [
            chrome,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            f"--user-data-dir={profile}",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf}",
            HTML.as_uri(),
        ],
        check=True,
        capture_output=True,
    )
print("saved", pdf)
