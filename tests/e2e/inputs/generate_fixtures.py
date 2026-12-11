"""Deterministic synthetic PDF & Markdown mirror generator using PyMuPDF."""
from __future__ import annotations

import hashlib
import html
import json
from pathlib import Path
from typing import Any

import fitz
import yaml


INPUTS_DIR = Path(__file__).resolve().parent
SPECS_DIR = INPUTS_DIR / "specs"
PDFS_DIR = INPUTS_DIR / "pdfs"
DOCS_TEXT_DIR = INPUTS_DIR / "docs_text"
CODE_DIR = INPUTS_DIR / "code"
MANIFEST_PATH = INPUTS_DIR / "manifest.json"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _save_deterministic_pdf(doc: fitz.Document, out_path: Path) -> None:
    doc.set_metadata({
        "title": "KESTREL_SOC_X9 Synthetic Fixture",
        "author": "qrag-e2e",
        "subject": "Synthetic E2E Fixture",
        "creator": "qrag-generate-fixtures",
        "producer": "PyMuPDF",
        "creationDate": "D:20260101000000Z",
        "modDate": "D:20260101000000Z",
    })
    doc.xref_set_key(-1, "ID", "[<00000000000000000000000000000000><00000000000000000000000000000000>]")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    raw_bytes = doc.tobytes(garbage=4, deflate=True, no_new_id=True)
    out_path.write_bytes(raw_bytes)


def _render_html_pdf(html_body: str, out_path: Path) -> None:
    story = fitz.Story(html=html_body)
    writer = fitz.DocumentWriter(str(out_path))
    mediabox = fitz.paper_rect("letter")
    where = mediabox + (36, 36, -36, -36)
    more = 1
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev, None)
        writer.end_page()
    writer.close()
    # Re-open and re-save with scrubbed deterministic metadata
    doc = fitz.open(str(out_path))
    _save_deterministic_pdf(doc, out_path)
    doc.close()


def _build_standard_spec(spec: dict[str, Any]) -> tuple[str, str]:
    title = spec["title"]
    md_lines = [f"# {title}", ""]
    html_parts = [
        "<html><head><style>",
        "body { font-family: sans-serif; font-size: 9pt; }",
        "h1 { font-size: 14pt; } h2 { font-size: 11pt; margin-top: 10pt; }",
        "table { border-collapse: collapse; width: 100%; margin-top: 6pt; font-size: 8pt; }",
        "th, td { border: 1px solid #444; padding: 3pt 5pt; text-align: left; }",
        "th { background-color: #e8e8e8; }",
        "</style></head><body>",
        f"<h1>{html.escape(title)}</h1>",
    ]

    for sec in spec.get("sections", []):
        heading = sec["heading"]
        md_lines.append(f"## {heading}")
        md_lines.append("")
        html_parts.append(f"<h2>{html.escape(heading)}</h2>")
        for para in sec.get("paragraphs", []):
            md_lines.append(para)
            md_lines.append("")
            html_parts.append(f"<p>{html.escape(para)}</p>")
        tbl = sec.get("table")
        if tbl:
            headers = tbl["headers"]
            rows = tbl["rows"]
            md_lines.append("| " + " | ".join(headers) + " |")
            md_lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
            html_parts.append("<table><thead><tr>")
            for h in headers:
                html_parts.append(f"<th>{html.escape(str(h))}</th>")
            html_parts.append("</tr></thead><tbody>")
            for row in rows:
                md_lines.append("| " + " | ".join(str(c) for c in row) + " |")
                html_parts.append("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in row) + "</tr>")
            html_parts.append("</tbody></table>")
            md_lines.append("")

    html_parts.append("</body></html>")
    return "\n".join(html_parts), "\n".join(md_lines)


def _build_long_table_pdf(spec: dict[str, Any], out_pdf: Path, out_md: Path) -> None:
    title = spec["title"]
    intra_rows = int(spec.get("intra_page_rows", 64))
    cross_rows = int(spec.get("cross_page_rows", 120))

    doc = fitz.open()
    md_lines = [f"# {title}", "", "## 1. Intra-Page Pin Electrical Table (64 rows)", ""]
    md_lines.append("| Signal_ID | Ball | IO_Volt_mV | Drive_mA | Note |")
    md_lines.append("| --- | --- | --- | --- | --- |")

    # Page 1: 64-row intra-page table using direct draw calls for guaranteed single-page fit
    p1 = doc.new_page(width=612, height=792)
    p1.insert_text((36, 30), f"{title} - Section 1: Intra-Page Table ({intra_rows} rows)", fontsize=10, fontname="helv")
    y = 48.0
    row_h = 11.0
    cols = [36, 170, 230, 310, 385]
    headers = ["Signal_ID", "Ball", "IO_Volt_mV", "Drive_mA", "Note"]
    for cx, h in zip(cols, headers):
        p1.insert_text((cx, y), h, fontsize=7.5, fontname="hebo")
    y += row_h
    for i in range(1, intra_rows + 1):
        sig = f"KSL_INTRA_{i:03d}"
        ball = f"A{(i - 1) % 16 + 1:02d}"
        volt = str(1800 if i % 2 == 0 else 3300)
        drive = str(4 + (i % 4) * 4)
        note = f"Intra-row {i} slew-controlled"
        vals = [sig, ball, volt, drive, note]
        for cx, val in zip(cols, vals):
            p1.insert_text((cx, y), val, fontsize=7.0, fontname="helv")
        md_lines.append(f"| {sig} | {ball} | {volt} | {drive} | {note} |")
        y += row_h

    # Pages 2..5: 120-row cross-page table (30 rows per page)
    md_lines.extend(["", "## 2. Cross-Page Pin Multiplexer Table (120 rows)", ""])
    md_lines.append("| Pin_ID | Alt_Func | Domain | Reset_Pull | Footnote_Note |")
    md_lines.append("| --- | --- | --- | --- | --- |")

    rows_per_page = 30
    total_pages = (cross_rows + rows_per_page - 1) // rows_per_page
    for page_idx in range(total_pages):
        pg = doc.new_page(width=612, height=792)
        start_idx = page_idx * rows_per_page + 1
        end_idx = min(cross_rows, (page_idx + 1) * rows_per_page)
        pg.insert_text((36, 34), f"Section 2: Cross-Page Pin Mux (Rows {start_idx}-{end_idx})", fontsize=10, fontname="hebo")
        py = 56.0
        pcols = [36, 165, 255, 340, 420]
        pheaders = ["Pin_ID", "Alt_Func", "Domain", "Reset_Pull", "Footnote_Note"]
        # Page 0 (page 2) and Page 1 (page 3) show header; Page 2 (page 4) is headerless continuation!
        if page_idx != 2:
            for cx, h in zip(pcols, pheaders):
                pg.insert_text((cx, py), h, fontsize=8.0, fontname="hebo")
            py += 16.0
        for i in range(start_idx, end_idx + 1):
            pin_id = f"KSL_PIN_MUX_{i:03d}"
            alt = f"ALT_{(i % 6) + 1}_SPI{i % 3}"
            dom = "VDD_SOC_1V8" if i % 3 else "VDD_PMU_0V9"
            pull = "PULL_DOWN" if i % 2 else "PULL_UP"
            note = "Merged/wrapped cell [1]" if i in (64, 118, 120) else f"Mux entry {i}"
            for cx, val in zip(pcols, [pin_id, alt, dom, pull, note]):
                pg.insert_text((cx, py), val, fontsize=8.0, fontname="helv")
            md_lines.append(f"| {pin_id} | {alt} | {dom} | {pull} | {note} |")
            py += 20.0
        if page_idx == total_pages - 1:
            pg.insert_text((36, py + 12), "[1] Footnote: KSL_PIN_MUX_118 and KSL_PIN_MUX_120 require 10k external pull resistor.", fontsize=8.0, fontname="helv")
            md_lines.extend(["", "[1] Footnote: KSL_PIN_MUX_118 and KSL_PIN_MUX_120 require 10k external pull resistor."])

    _save_deterministic_pdf(doc, out_pdf)
    doc.close()
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(md_lines) + "\n", encoding="utf-8")


def generate_all() -> dict[str, Any]:
    """Generate all PDFs, Markdown mirrors, and inputs/manifest.json."""
    PDFS_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_TEXT_DIR.mkdir(parents=True, exist_ok=True)

    for spec_path in sorted(SPECS_DIR.glob("*.yaml")):
        spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
        doc_id = spec["doc_id"]
        out_pdf = PDFS_DIR / f"{doc_id}.pdf"
        out_md = DOCS_TEXT_DIR / f"{doc_id}.source.md"
        if spec.get("type") == "long_tables":
            _build_long_table_pdf(spec, out_pdf, out_md)
        else:
            html_body, md_text = _build_standard_spec(spec)
            _render_html_pdf(html_body, out_pdf)
            out_md.write_text(md_text.rstrip() + "\n", encoding="utf-8")

    files_manifest: dict[str, str] = {}
    for folder in (SPECS_DIR, PDFS_DIR, DOCS_TEXT_DIR, CODE_DIR):
        if not folder.exists():
            continue
        for p in sorted(folder.rglob("*")):
            if p.is_file():
                rel = p.relative_to(INPUTS_DIR).as_posix()
                files_manifest[rel] = _sha256_file(p)

    # Compute overall deterministic inputs hash
    aggregate_hash = hashlib.sha256(
        json.dumps(files_manifest, sort_keys=True).encode("utf-8")
    ).hexdigest()

    manifest = {
        "inputs_sha256": aggregate_hash,
        "files": files_manifest,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    m = generate_all()
    print(f"Generated {len(m['files'])} input files (inputs_sha256={m['inputs_sha256'][:12]})")
