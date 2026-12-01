"""
Assemble docs/analysis/*.md into a single Analysis.pdf.

MSDS 442 Final Project, Phase 1.

Concatenates the three analysis sections in order, prepends a title block, appends the
AI Tool Usage citation, and renders to PDF. Keeps the source in Markdown so the design
tables can be regenerated from AGENT_REGISTRY rather than hand-maintained.

Rendering pipeline: Markdown is converted to HTML with the python-markdown `tables`
extension, then a headless Chrome/Chromium prints the HTML to PDF. The Requirement 3
design tables are 11 columns wide and are placed on landscape pages (via a CSS named
page) at a reduced font size so no column is truncated; the prose sections stay portrait.

Usage:
    python code/build_analysis.py --out output/Analysis.pdf
"""

from __future__ import annotations

import argparse
import os
import signal
import shutil
import subprocess
import time
import tempfile
from pathlib import Path

import markdown

SECTIONS = [
    "docs/analysis/01_automation_assessment.md",
    "docs/analysis/02_user_stories.md",
    "docs/analysis/03_design_tables.md",
]

# The section whose tables must print landscape (index into SECTIONS).
LANDSCAPE_SECTION = "docs/analysis/03_design_tables.md"

TITLE_BLOCK = """\
# Automation with AI Agents for Velora Services
## Final Project, Phase 1: Requirements Analysis

**Course:** MSDS 442, AI Agent Design and Development
**Instructor:** Atef Bader, PhD
**Student:** Ahdithan Uthayakumar
"""

# Sourced from the Tool provenance section of CLAUDE.md. Required by the syllabus.
AI_TOOL_USAGE = """\
# AI Tool Usage

This project was produced with the assistance of two AI tools. Their contributions are
disclosed here as required by the course syllabus.

**Claude Code (Anthropic)** produced Requirements 1 through 3: the automation assessment,
the user stories, and the design and implementation tables. It also produced the schema
and contract code (`state_schema.py`, `agent_contracts.py`, and the five agent modules),
the data ingestion and validation code (`ingest_synthetic_data.py`, `validate_data.py`),
and the document renderers (`render_tables.py`, `export_gpt_context.py`,
`build_analysis.py`).

**ChatGPT (OpenAI)** produced the Requirement 4 data content: the per-agent knowledge
corpus records, the evaluation rows, and the router training and routing examples.

All AI-generated content was reviewed and edited by the author before inclusion. The
prose and tables were checked against the requirements specification and corrected where
needed; the tier classification, the schema decisions, and the ingested data were verified
by hand. Unedited AI output is not submitted.
"""

MD_EXTENSIONS = ["tables", "fenced_code", "sane_lists"]

CSS = """
@page { size: A4 portrait; margin: 1.6cm 1.8cm; }
@page landscapePage { size: A4 landscape; margin: 1cm 1.2cm; }

* { box-sizing: border-box; }
body {
  font-family: "Helvetica Neue", Arial, sans-serif;
  font-size: 10.5pt; line-height: 1.45; color: #111; margin: 0;
}
h1 { font-size: 19pt; margin: 0 0 0.3em; }
h2 { font-size: 14pt; margin: 1.1em 0 0.3em; }
h3 { font-size: 12pt; margin: 0.9em 0 0.25em; }
p  { margin: 0.5em 0; }
ul { margin: 0.4em 0 0.4em 1.2em; }
strong { font-weight: 600; }
code { font-family: "SFMono-Regular", Menlo, Consolas, monospace; font-size: 0.92em; }

.title { margin-bottom: 0.4em; }
.title h1 { border-bottom: 2px solid #222; padding-bottom: 0.2em; }
.title h2 { font-size: 13pt; color: #333; margin-top: 0.2em; }

.section { break-before: page; }

/* Portrait tables (none currently, but styled for safety). */
table { border-collapse: collapse; width: 100%; margin: 0.6em 0; }
th, td { border: 1px solid #999; padding: 4px 6px; vertical-align: top; text-align: left; }
th { background: #eee; }

/* Requirement 3 design tables: landscape page, small font, wrapping so nothing clips. */
.landscape { page: landscapePage; break-before: page; }
.landscape table { font-size: 6.4pt; table-layout: fixed; }
.landscape th, .landscape td {
  padding: 2px 3px; word-break: break-word; overflow-wrap: anywhere; hyphens: auto;
}
.landscape th { background: #e8e8e8; }
.landscape h1 { font-size: 16pt; }
.landscape h2 { font-size: 11.5pt; break-after: avoid; }
.landscape table, .landscape tr { break-inside: avoid; }
"""

_CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Google Chrome Canary.app/Contents/MacOS/Google Chrome Canary",
]
_CHROME_ON_PATH = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"]


def find_chrome() -> str:
    """Locate a Chrome/Chromium/Edge binary for headless PDF printing."""
    import os

    env = os.environ.get("CHROME_BIN")
    if env and Path(env).exists():
        return env
    for path in _CHROME_CANDIDATES:
        if Path(path).exists():
            return path
    for name in _CHROME_ON_PATH:
        found = shutil.which(name)
        if found:
            return found
    raise RuntimeError(
        "No Chrome/Chromium/Edge binary found for PDF rendering. Set CHROME_BIN to a "
        "Chromium-based browser executable, or install one."
    )


def md_to_html(text: str) -> str:
    return markdown.markdown(text, extensions=MD_EXTENSIONS)


def build_html() -> str:
    """Assemble the full document HTML: title, three sections, AI Tool Usage."""
    blocks: list[str] = []
    blocks.append(f'<div class="title">{md_to_html(TITLE_BLOCK)}</div>')

    for rel in SECTIONS:
        path = Path(rel)
        if not path.exists():
            raise FileNotFoundError(f"Missing analysis section: {rel}")
        html = md_to_html(path.read_text(encoding="utf-8"))
        css_class = "landscape" if rel == LANDSCAPE_SECTION else "section"
        blocks.append(f'<div class="{css_class}">{html}</div>')

    blocks.append(f'<div class="section">{md_to_html(AI_TOOL_USAGE)}</div>')

    body = "\n".join(blocks)
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<style>{CSS}</style></head><body>{body}</body></html>"
    )


def _terminate(proc: subprocess.Popen) -> None:
    """Terminate the Chrome process group. Headless Chrome does not always exit on its
    own after --print-to-pdf, so we stop it once the PDF is written."""
    if proc.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.terminate()
        except OSError:
            pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            proc.kill()


def _wait_for_pdf(proc: subprocess.Popen, out: Path, timeout: float) -> None:
    """Return once the PDF exists and its size is stable, or Chrome exits on its own."""
    deadline = time.time() + timeout
    last_size = -1
    stable = 0
    while time.time() < deadline:
        if proc.poll() is not None:
            return
        if out.exists():
            size = out.stat().st_size
            if size > 0 and size == last_size:
                stable += 1
                if stable >= 2:  # size held across two polls -> write finished
                    return
            else:
                stable = 0
            last_size = size
        time.sleep(0.4)
    if not (out.exists() and out.stat().st_size > 0):
        raise RuntimeError("Chrome did not produce a PDF within the timeout")


def render_pdf(html: str, out: Path) -> None:
    """Render HTML to PDF with headless Chrome, honoring the CSS @page rules."""
    chrome = find_chrome()
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()  # so a stale file is not mistaken for a fresh render
    with tempfile.TemporaryDirectory() as tmp:
        html_path = Path(tmp) / "analysis.html"
        html_path.write_text(html, encoding="utf-8")
        user_data = Path(tmp) / "chrome-profile"  # isolate from the user's real Chrome
        cmd = [
            chrome,
            "--headless",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--no-pdf-header-footer",
            f"--user-data-dir={user_data}",
            f"--print-to-pdf={out}",
            html_path.as_uri(),
        ]
        # start_new_session so the whole Chrome process group can be signaled together.
        proc = subprocess.Popen(
            cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True
        )
        try:
            _wait_for_pdf(proc, out, timeout=120)
        finally:
            _terminate(proc)
    if not out.exists() or out.stat().st_size == 0:
        raise RuntimeError("Chrome failed to produce a PDF")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("output/Analysis.pdf"))
    args = parser.parse_args()

    html = build_html()
    render_pdf(html, args.out)
    size_kb = args.out.stat().st_size / 1024
    print(f"Wrote {args.out} ({size_kb:.0f} KB)")


if __name__ == "__main__":
    main()
