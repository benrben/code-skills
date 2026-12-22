"""Render the self-contained HTML architecture report from JSON data."""

from __future__ import annotations

import html
import json
import pathlib
import re

DATA_SCRIPT_RE = re.compile(
    r'(<script id="report-data" type="application/json">)(.*?)(</script>)',
    re.DOTALL,
)
DEFAULT_TEMPLATE = (
    pathlib.Path(__file__).resolve().parent.parent / "assets" / "report-template.html"
)


def add_verdicts(report: dict[str, object], field: str, entries: list[str]) -> None:
    """Put the reviewer's words on a cut. Its ID and the score stay as scanned."""
    cuts = report["cuts"]
    assert isinstance(cuts, list)
    by_id = {cut["id"]: cut for cut in cuts}
    for entry in entries:
        cut_id, _, text = entry.partition("=")
        if not text.strip():
            raise ValueError(f"write ID=text, not {entry!r}")
        if cut_id not in by_id:
            raise ValueError(f"{cut_id} is not a cut in this scan")
        by_id[cut_id][field] = text.strip()


def render_html_report(
    report_data: dict[str, object],
    template_path: pathlib.Path = DEFAULT_TEMPLATE,
) -> str:
    """Inject report JSON into the standalone HTML template safely."""
    if report_data.get("status") == "UNSUPPORTED":
        scope = html.escape(str(report_data["scope"]))
        return (
            '<!doctype html><html lang="en"><meta charset="utf-8">'
            "<title>Architecture analysis unavailable</title>"
            '<main style="max-width:42rem;margin:10vh auto;font:18px/1.6 system-ui">'
            f"<h1>UNSUPPORTED</h1><p>{scope}</p>"
            "<p>No usable files. Check the source directory and Python syntax. "
            "Supported languages include Python, JavaScript, TypeScript and Go.</p>"
            "</main></html>"
        )
    template = template_path.read_text(encoding="utf-8")
    # "</script>" ends the block, and "<!--<script>" keeps it open.
    payload = json.dumps(report_data, indent=2).replace("</", "<\\/")
    payload = payload.replace("<!--", "\\u003c!--").replace("<script", "\\u003cscript")

    def _replace(match: re.Match[str]) -> str:
        return f"{match.group(1)}\n{payload}\n{match.group(3)}"

    rendered, count = DATA_SCRIPT_RE.subn(_replace, template, count=1)
    if count != 1:
        raise ValueError("Template is missing the report-data JSON script block.")
    return rendered
