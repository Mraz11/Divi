# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The report as one HTML file: no links to the internet, pictures and font inside, A4 when printed.

Open it in any browser; "Print, or save as PDF" makes the PDF. Every text from a record is escaped.
The look is Dīvi's light palette and monospace type, so the report reads as part of the program.
"""

from __future__ import annotations

import base64
import time
from html import escape
from importlib.resources import files
from pathlib import Path

from avispria.app.corrections import describe as describe_corrections
from avispria.app.engines import EXPORT_FILE
from avispria.app.report_data import ReportData
from avispria.app.report_maps import ReportMap
from avispria.app.ui.theme import LIGHT
from avispria.core import report_tables as tables
from avispria.core.citation import REQUEST, citation
from avispria.core.pipeline import diagram
from avispria.core.report_accuracy import accuracy_numbers
from avispria.core.report_change import change_methods, change_numbers
from avispria.core.report_text import LIMITS, findings, key_numbers, methods, num, references
from avispria.core.version import __version__

FONTS = (  # (family, weight, file): Plex Sans for text, Plex Mono for numbers, as in the program
    ("IBM Plex Sans", "100 700", "plex-sans-latin.woff2"),
    ("IBM Plex Sans", "100 700", "plex-sans-latin-ext.woff2"),
    ("IBM Plex Mono", "400", "plex-mono-latin-400.woff2"),
    ("IBM Plex Mono", "600", "plex-mono-latin-600.woff2"),
    ("IBM Plex Mono", "400", "plex-mono-latin-ext-400.woff2"),
    ("IBM Plex Mono", "600", "plex-mono-latin-ext-600.woff2"),
)


def _font_faces() -> str:
    folder = files("avispria.app.ui") / "assets" / "fonts"
    faces = []
    for family, weight, name in FONTS:
        try:
            data = base64.b64encode((folder / name).read_bytes()).decode("ascii")
        except OSError:
            continue
        faces.append(
            f"@font-face{{font-family:'{family}';font-weight:{weight};"
            f"src:url(data:font/woff2;base64,{data}) format('woff2')}}"
        )
    return "".join(faces)


def _style() -> str:
    p = LIGHT
    return (
        _font_faces()
        + f"""
:root{{--bg:{p.bg};--surface:{p.surface};--line:{p.border};--text:{p.text};--muted:{p.muted};
--accent:{p.primary};--accent-text:{p.primary_text};--caution:{p.caution_bg};--good:{p.good_bg}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--text);
font:15px/1.6 'IBM Plex Sans','Segoe UI',system-ui,sans-serif;font-variant-numeric:tabular-nums}}
td.value,td.num,.cite,.data{{font-family:'IBM Plex Mono',ui-monospace,Consolas,monospace;
font-size:13.5px}}
main{{max-width:960px;margin:0 auto;padding:24px 16px 48px}}
header{{border:1px solid var(--line);border-radius:3px 3px 0 0;background:var(--surface);
padding:22px 24px}}
.kicker{{font-size:14px;color:var(--muted)}}
h1{{font-size:26px;font-weight:600;letter-spacing:-.01em;line-height:1.2;
margin:4px 0 6px}}
h2{{font-size:18px;font-weight:600;margin:0 0 12px}}
h3{{font-size:15px;font-weight:600;margin:16px 0 4px}}
p,li{{max-width:78ch}}
section{{background:var(--surface);border:1px solid var(--line);border-top:0;padding:20px 24px}}
section:last-of-type{{border-radius:0 0 3px 3px}}
table{{border-collapse:collapse;width:100%;font-size:13px}}
th,td{{text-align:left;vertical-align:top;padding:6px 8px;border-bottom:1px solid var(--line)}}
th{{font-size:13px;color:var(--muted);font-weight:600}}
td{{overflow-wrap:anywhere}}
td.value{{font-weight:600}}
table.numbers td:first-child{{width:30%}}
table.numbers td.value{{width:38%}}
.muted{{color:var(--muted)}}
.pipe{{display:flex;flex-wrap:wrap;margin-top:16px}}
.pipe span{{position:relative;display:flex;flex-direction:column;align-items:center;gap:4px;
padding:0 10px;font-size:12.5px;color:var(--muted)}}
.pipe span::before{{content:"";width:12px;height:12px;border-radius:50%;
border:2px solid var(--line);background:var(--surface);z-index:1}}
.pipe span::after{{content:"";position:absolute;top:7px;left:0;right:0;height:2px;
background:var(--line)}}
.pipe span:first-child::after{{left:50%}}.pipe span:last-child::after{{right:50%}}
.pipe span.done{{color:var(--text)}}
.pipe span.done::before{{background:var(--accent);border-color:var(--accent)}}
figure{{margin:0;border:1px solid var(--line);border-radius:3px;overflow:hidden}}
.maps{{display:grid;gap:16px}}
figure img{{display:block;width:100%;height:auto;background:#fff}}
figcaption{{padding:8px 12px;font-size:13px;color:var(--muted);border-top:1px solid var(--line)}}
figcaption b{{color:var(--text)}}
figure table,figure h3,figure p{{margin-left:12px;margin-right:12px}}
figure table{{width:calc(100% - 24px)}}
figure table{{margin-bottom:8px}}figure p{{font-size:12px}}
ul{{margin:0;padding-left:20px}}
.note{{background:var(--caution);border:1px solid var(--line);border-radius:3px;padding:10px 14px}}
.cite{{background:var(--good);border:1px solid var(--line);border-radius:3px;padding:10px 14px;
word-break:break-word}}
.print{{float:right;font:inherit;font-size:14px;font-weight:600;padding:8px 14px;
border:1px solid var(--line);border-radius:3px;background:var(--surface);cursor:pointer}}
footer{{font-size:12px;color:var(--muted);margin-top:16px}}
img{{max-width:100%}}
@media (max-width:640px){{
body{{font-size:14px}}main{{padding:8px 8px 32px}}
header,section{{padding:14px 12px}}h1{{font-size:21px}}h2{{font-size:17px}}
.print{{float:none;display:block;width:100%;margin-bottom:12px}}
.pipe span{{padding:0 5px;font-size:11px}}.pipe span::after{{display:none}}
thead{{display:none}}
table,tbody,tr,td{{display:block;width:auto!important}}
tr{{padding:6px 0;border-bottom:1px solid var(--line)}}
td{{border:0;padding:1px 0}}
td:first-child{{font-weight:600}}
td:not(:first-child)[data-label]:not([data-label=""])::before{{content:attr(data-label) ": ";
font-family:'IBM Plex Sans','Segoe UI',system-ui,sans-serif;font-size:12px;font-weight:400;
color:var(--muted)}}
table.pair tr{{display:flex;justify-content:space-between;align-items:baseline;gap:10px}}
table.pair td:first-child{{font-weight:400}}
table.pair td.value{{text-align:right}}
table.pair td::before,td.value[data-label="Value"]::before{{content:none!important}}
figure table,figure h3,figure p{{margin-left:10px;margin-right:10px}}
figcaption{{padding:8px 10px}}
}}
@page{{size:A4;margin:14mm}}
@media print{{body{{background:#fff;font-size:11.5px}}main{{padding:0;max-width:none}}
.print{{display:none}}section,figure,tr{{break-inside:avoid}}}}
"""
    )


def _rows(cells: list[list[str]], head: list[str], first_value: int = -1, cls: str = "") -> str:
    cls = f"{cls} pair".strip() if len(head) == 2 else cls  # what and value: one line on a phone
    out = [
        f'<table class="{cls}"><thead><tr>',
        *(f"<th>{escape(h)}</th>" for h in head),
        "</tr></thead><tbody>",
    ]
    for row in cells:
        out.append("<tr>")
        for n, cell in enumerate(row):
            cls = ' class="value"' if n == first_value else ""
            label = escape(head[n]) if n < len(head) else ""
            out.append(f'<td{cls} data-label="{label}">{escape(cell)}</td>')
        out.append("</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def _section(title: str, body: str) -> str:
    return f"<section><h2>{escape(title)}</h2>{body}</section>"


def _list(items: list[str] | tuple[str, ...]) -> str:
    return "<ul>" + "".join(f"<li>{escape(i)}</li>" for i in items) + "</ul>"


def _header(data: ReportData) -> str:
    done = sum(s.done for s in data.states)
    steps = "".join(
        f'<span class="{"done" if s.done else ""}">{s.spec.number} {escape(s.spec.name)}</span>'
        for s in data.states
    )
    return (
        '<header><button class="print" onclick="window.print()">Print, or save as PDF</button>'
        '<div class="kicker">Dīvi project report</div>'
        f"<h1>{escape(data.name or 'Unnamed project')}</h1>"
        f'<div class="muted">Made {time.strftime("%Y-%m-%d %H:%M")} with Dīvi {__version__}.'
        f" {done} of {len(data.states)} steps done.</div>"
        f'<div class="pipe">{steps}</div></header>'
    )


def _results(data: ReportData) -> str:
    rows = key_numbers(data.canopy, data.surface, data.inventory)
    if not rows:
        return _section(
            "Results", '<p class="muted">Nothing has been measured yet (step 5, Analyse).</p>'
        )
    return _section(
        "Results", _rows([list(r) for r in rows], ["What", "Value", "Note"], 1, "numbers")
    )


def _change(data: ReportData) -> str:
    rows = change_numbers(data.surface)
    if not rows:
        return ""
    earlier = str((data.surface or {}).get("change", {}).get("earlier", ""))
    name = escape(Path(earlier).name)  # the folder's name only: no paths of this computer
    intro = f'<p class="muted">Compared with the flight in "{name}".</p>' if name else ""
    return _section(
        "Change since the earlier flight",
        intro + _rows([list(r) for r in rows], ["What", "Value", "Note"], 1, "numbers"),
    )


def _accuracy(data: ReportData) -> str:
    rows, notes = accuracy_numbers(data.surface)
    if not rows and not notes:
        return ""
    body = _rows([list(r) for r in rows], ["What", "Value", "Note"], 1, "numbers") if rows else ""
    return _section(
        "Accuracy against points measured on the ground",
        body + (f'<div class="note">{_list(notes)}</div>' if notes else ""),
    )


def _image(found: ReportMap) -> str:
    data = base64.b64encode(found.image).decode()
    return f'<img alt="{escape(found.title)}" src="data:{found.mime};base64,{data}">'


def _numbers(found: ReportMap) -> str:
    """The table(s) under one map."""
    kind = found.numbers.get("kind")
    if kind == "continuous":
        rows, note = tables.continuous(found.numbers, found.unit)
        body = _rows(rows, ["What", "Value"], 1, "numbers") if rows else ""
        if found.numbers.get("bands"):
            body += "<h3>Area by height</h3>" + _rows(
                tables.bands(found.numbers), ["Height above ground", "Area", "Share"], 1, "numbers"
            )
        return body + (f'<p class="muted">{escape(note)}</p>' if note else "")
    if kind == "classes":
        return _rows(tables.classes(found.numbers), ["Class", "Area", "Share"], 1, "numbers")
    if kind == "rgb":
        return _rows(tables.picture(found.numbers), ["What", "Value"], 1, "numbers")
    if kind == "outlines":
        return _rows(tables.outlines(found.numbers), ["What", "Value"], 1, "numbers")
    return ""


def _maps(data: ReportData) -> str:
    if not data.maps:
        return ""
    body = "".join(
        f"<figure>{_image(m)}<figcaption><b>{escape(m.title)}.</b> "
        f"{escape(m.about)}</figcaption>{_numbers(m)}</figure>"
        for m in data.maps
    )
    return _section("Maps", f'<div class="maps">{body}</div>')


def _corrections(data: ReportData) -> str:
    found = describe_corrections(data.canopy, data.surface, data.inventory)
    if not found:
        return ""
    note = (
        "These corrections were made by hand on the maps and applied before the numbers above "
        "were measured. The automatic results are kept; every correction is listed, with its "
        "place, in results/edits/ and summarised in results/analysis/corrections.json."
    )
    return _section("Corrected by hand", f"<p>{escape(note)}</p>{_list(found)}")


def _methods(data: ReportData) -> str:
    parts = methods(data.provenance, data.canopy, data.surface, data.inventory)
    compared = change_methods(data.surface)
    if compared:
        parts.append(("Change since an earlier flight", compared))
    if not parts:
        return ""
    body = "".join(
        f"<h3>{escape(h)}</h3>" + "".join(f"<p>{escape(p)}</p>" for p in ps) for h, ps in parts
    )
    return _section("Methods", body)


def _quality(data: ReportData) -> str:
    found = findings(data.canopy, data.surface, data.inventory)
    qa = (data.provenance or {}).get("capture_qa") or {}
    found += [
        f"{i.get('code', '')}: {i.get('message', '')}"
        for i in qa.get("issues") or []
        if isinstance(i, dict)
    ]
    found += [f"{name} could not be read and is left out of this report" for name in data.missing]
    if not found:
        return _section("Quality checks", '<p class="muted">No warnings were recorded.</p>')
    return _section("Quality checks", f'<div class="note">{_list(found)}</div>')


def _provenance(data: ReportData) -> str:
    rows = [
        [
            f"{s.spec.number} {s.spec.name}",
            s.label,
            s.detail,
            data.stamps.get(s.spec.key, {}).get("finished", ""),
            data.stamps.get(s.spec.key, {}).get("version", ""),
        ]
        for s in data.states
    ]
    body = f'<p class="muted">{escape(diagram())}</p>' + _rows(
        rows, ["Engine", "State", "What is there", "Finished", "Version"]
    )
    prov = data.provenance
    if prov:
        engine = prov.get("engine") or {}
        inputs, outputs = prov.get("inputs") or [], prov.get("outputs") or []
        facts = [
            f"Map engine: {engine.get('engine', '?')} {engine.get('engine_version', '')}",
            f"Options sent: {', '.join(map(str, prov.get('options_sent') or {})) or 'none'}",
            f"Processing time: {num((prov.get('task') or {}).get('processing_s'), 0)} s",
            f"{len(inputs)} input photos and {len(outputs)} outputs, each with a SHA-256 checksum "
            "in divi_provenance.json in the maps folder",
        ]
        body += "<h3>How the maps were made</h3>" + _list(facts)
    links = data.links
    where = [f"Missions: {', '.join(links.plan_files) or 'none recorded'}"]
    where += [f"Photos: {links.photo_folder or 'none recorded'}"]
    where += [f"Maps and measurements: {links.maps_folder or 'none recorded'}"]
    if links.maps_folder and (Path(links.maps_folder) / EXPORT_FILE).is_file():
        where += [f"Exported for QGIS: {Path(links.maps_folder) / 'export'} (see README.txt)"]
    return _section("Provenance", body + "<h3>Where the files are</h3>" + _list(where))


def render(data: ReportData) -> str:
    refs = references(data.provenance, data.inventory)
    tail = _section("Limits", _list(LIMITS)) + _section(
        "How to cite",
        f'<p>{escape(REQUEST)}</p><div class="cite">{escape(citation())}</div>'
        + (f"<h3>References</h3>{_list(refs)}" if refs else ""),
    )
    body = "".join(
        (
            _header(data),
            _results(data),
            _change(data),
            _accuracy(data),
            _corrections(data),
            _maps(data),
            _methods(data),
            _quality(data),
            _provenance(data),
            tail,
        )
    )
    title = escape(f"{data.name or 'Unnamed project'}: Dīvi report")
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{title}</title><style>{_style()}</style></head><body><main>{body}"
        f"<footer>Dīvi {__version__}. {escape(REQUEST)}</footer></main></body></html>"
    )
