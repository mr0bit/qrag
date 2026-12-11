"""PDF and HTML document parsers that produce DocSection and DocPage records."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

MAX_TOKENS = 512
OVERLAP_TOKENS = 64

# Patterns like "2", "2.1", "2.1.3" at the start of a heading
_SEC_NUM = re.compile(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?")
# ALL-CAPS abbreviations 2-8 chars used as feature tags
_ABBREV = re.compile(r"\b([A-Z][A-Z0-9]{1,7})\b")
# Revision from filename: _rev3, _v2, _r1, _Rev1.2, -v3, v3 suffix before extension
_REV_RE = re.compile(r"[_\-\s](?:rev?|ver?|version)\.?\s*(\d+[\.\d]*)", re.I)
# Status keywords in filename
_STATUS_KEYWORDS = ("released", "approved", "final", "review", "draft", "obsolete")
# Figure/table references in body text
_FIG_TABLE_RE = re.compile(r"\b(?:Figure|Fig\.?|Table)\s+[\d]+(?:[.\-]\d+)*", re.I)
_TABLE_SEP_RE = re.compile(r"^\|\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?$")


@dataclass
class DocSection:
    source_path: str
    doc_type: str          # "pdf", "html"
    chapter: int
    section: int
    subsection: str
    title: str
    content: str
    page_range: str        # e.g. "42" or "42-45"
    feature_tags: str      # comma-separated
    doc_name: str = ""     # filename without directory
    doc_revision: str = "" # revision extracted from filename, e.g. "3" from "_rev3"
    doc_status: str = ""   # draft | review | released | final | approved | obsolete
    word_count: int = 0    # len(content.split())
    fig_table_refs: str = ""  # comma-separated Figure/Table references found in content


@dataclass
class DocPage:
    """Raw contiguous page text for windowed table and section reads."""

    source_path: str
    doc_name: str
    page_number: int
    content: str


def _extract_revision(filename: str) -> str:
    m = _REV_RE.search(filename)
    return m.group(1) if m else ""


def _extract_status(filename: str) -> str:
    lower = filename.lower()
    for kw in _STATUS_KEYWORDS:
        if kw in lower:
            return kw
    return ""


def _extract_fig_table_refs(content: str) -> str:
    refs = _FIG_TABLE_RE.findall(content[:3000])
    seen: set[str] = set()
    unique: list[str] = []
    for r in refs:
        r = r.strip()
        if r not in seen:
            seen.add(r)
            unique.append(r)
    return ",".join(unique[:20])


def _token_count(text: str) -> int:
    return len(text.split())


def _extract_tags(title: str, content: str) -> str:
    tags: set[str] = set()
    for m in _ABBREV.finditer(title + " " + content[:500]):
        t = m.group(1)
        if len(t) >= 2:
            tags.add(t)
    # Remove common English words that happen to be all caps (short stop words)
    stop = {"A", "I", "AN", "AT", "BY", "IN", "IS", "IT", "OF", "ON",
            "OR", "TO", "UP", "BE", "DO", "IF", "NO", "SO", "AS"}
    return ",".join(sorted(tags - stop))


def _format_markdown_table(rows: list[list[str | None]]) -> list[str]:
    """Convert extracted table cells into Markdown pipe-table lines."""
    cleaned: list[list[str]] = []
    max_cols = 0
    for row in rows:
        cells = [" ".join((c or "").split()).replace("|", "/") for c in row]
        if any(cells):
            cleaned.append(cells)
            max_cols = max(max_cols, len(cells))
    if not cleaned or max_cols == 0:
        return []

    padded = [r + [""] * (max_cols - len(r)) for r in cleaned]
    lines = ["| " + " | ".join(padded[0]) + " |"]
    lines.append("| " + " | ".join(["---"] * max_cols) + " |")
    for row in padded[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return lines


def _split_long_line(line: str) -> list[str]:
    words = line.split()
    if len(words) <= MAX_TOKENS:
        return [line]
    parts: list[str] = []
    i = 0
    while i < len(words):
        parts.append(" ".join(words[i : i + MAX_TOKENS]))
        if i + MAX_TOKENS >= len(words):
            break
        i += MAX_TOKENS - OVERLAP_TOKENS
    return parts


def _split_section(sec: DocSection) -> list[DocSection]:
    """Split a large section into overlapping line/table-aware sub-sections."""
    if _token_count(sec.content) <= MAX_TOKENS:
        sec.word_count = len(sec.content.split())
        sec.fig_table_refs = _extract_fig_table_refs(sec.content)
        return [sec]

    raw_lines = sec.content.splitlines()
    lines: list[str] = []
    for ln in raw_lines:
        if _token_count(ln) > MAX_TOKENS:
            lines.extend(_split_long_line(ln))
        else:
            lines.append(ln)

    subs: list[DocSection] = []
    i = 0
    idx = 0
    active_table_header: list[str] = []

    while i < len(lines):
        window: list[str] = []
        tok_count = 0
        j = i

        # If continuing inside a Markdown table, prepend the header + separator row
        if idx > 0 and active_table_header and lines[i].lstrip().startswith("|"):
            for hdr_ln in active_table_header:
                window.append(hdr_ln)
                tok_count += _token_count(hdr_ln)

        while j < len(lines):
            ln = lines[j]
            ln_toks = _token_count(ln)
            if window and tok_count + ln_toks > MAX_TOKENS:
                break
            window.append(ln)
            tok_count += ln_toks
            j += 1

        # Track if this chunk ended mid-table so the next chunk keeps the header
        next_table_header: list[str] = []
        if j < len(lines) and lines[j].lstrip().startswith("|"):
            # Scan backwards in window for table start
            k = len(window) - 1
            while k >= 0 and window[k].lstrip().startswith("|"):
                k -= 1
            t_start = k + 1
            if t_start + 1 < len(window) and _TABLE_SEP_RE.match(window[t_start + 1].strip()):
                next_table_header = window[t_start : t_start + 2]
            elif active_table_header:
                next_table_header = active_table_header
        active_table_header = next_table_header

        text = "\n".join(window)
        subs.append(DocSection(
            source_path=sec.source_path,
            doc_type=sec.doc_type,
            chapter=sec.chapter,
            section=sec.section,
            subsection=sec.subsection,
            title=f"{sec.title} [{idx}]" if idx > 0 else sec.title,
            content=text,
            page_range=sec.page_range,
            feature_tags=sec.feature_tags,
            doc_name=sec.doc_name,
            doc_revision=sec.doc_revision,
            doc_status=sec.doc_status,
            word_count=len(text.split()),
            fig_table_refs=_extract_fig_table_refs(text),
        ))
        idx += 1
        if j >= len(lines):
            break

        # Advance with line overlap (only for non-table prose; tables step cleanly by row)
        if active_table_header:
            i = j
        else:
            overlap = 0
            step = j - 1
            while step > i and overlap < OVERLAP_TOKENS:
                overlap += _token_count(lines[step])
                step -= 1
            new_i = step + 1
            i = new_i if new_i > i else j

    return subs


# ── PDF parser ───────────────────────────────────────────────────────────────

def _parse_heading_number(text: str) -> tuple[int, int, str]:
    """Return (chapter, section, subsection) from a heading string."""
    m = _SEC_NUM.match(text.strip())
    if not m:
        return (0, 0, "")
    ch = int(m.group(1)) if m.group(1) else 0
    se = int(m.group(2)) if m.group(2) else 0
    sub = m.group(3) or ""
    return ch, se, sub


def _point_in_any_bbox(x: float, y: float, bboxes: list[tuple[float, float, float, float]]) -> bool:
    for x0, y0, x1, y1 in bboxes:
        if x0 <= x <= x1 and y0 <= y <= y1:
            return True
    return False


def _extract_table_rows(page, tbl) -> list[list[str | None]]:
    """Extract table cells via `page.get_textbox` so underscores stay intact."""
    rows_obj = getattr(tbl, "rows", None)
    if rows_obj:
        extracted: list[list[str | None]] = []
        for row in rows_obj:
            cells = [
                page.get_textbox(cell).strip() if cell is not None else ""
                for cell in row.cells
            ]
            extracted.append(cells)
        return extracted
    return tbl.extract()


def _extract_pdf_page_items(page) -> list[tuple[float, str, float, bool]]:
    """Return sorted page items `(y0, text, max_font_size, is_table)` preserving tables."""
    tables_info: list[tuple[tuple[float, float, float, float], list[str]]] = []
    table_bboxes: list[tuple[float, float, float, float]] = []
    try:
        finder = page.find_tables()
        for tbl in getattr(finder, "tables", []) or []:
            bbox = tuple(tbl.bbox)
            md_lines = _format_markdown_table(_extract_table_rows(page, tbl))
            if md_lines:
                tables_info.append((bbox, md_lines))
                table_bboxes.append(bbox)
    except Exception:
        tables_info = []
        table_bboxes = []

    items: list[tuple[float, str, float, bool]] = []
    for bbox, md_lines in tables_info:
        items.append((bbox[1], "\n".join(md_lines), 0.0, True))

    for block in page.get_text("dict")["blocks"]:
        if block["type"] != 0:
            continue
        for line in block["lines"]:
            line_text = " ".join(span["text"] for span in line["spans"]).strip()
            if not line_text:
                continue
            bx0, by0, bx1, by1 = line["bbox"]
            x_mid = (bx0 + bx1) / 2.0
            y_mid = (by0 + by1) / 2.0
            if table_bboxes and _point_in_any_bbox(x_mid, y_mid, table_bboxes):
                continue
            max_size = max(span["size"] for span in line["spans"])
            items.append((by0, line_text, max_size, False))

    items.sort(key=lambda item: item[0])
    return items


def parse_pdf_with_pages(path: Path, doc_type: str = "pdf") -> tuple[list[DocSection], list[DocPage]]:
    """Parse a PDF into chunked DocSections plus unbroken per-page DocPages."""
    import fitz  # PyMuPDF

    doc = fitz.open(str(path))
    source = str(path)
    doc_name = path.name
    doc_revision = _extract_revision(path.stem)
    doc_status = _extract_status(path.stem)

    # First pass: collect all spans to determine body font size (median)
    sizes: list[float] = []
    for page in doc:
        for block in page.get_text("dict")["blocks"]:
            if block["type"] != 0:
                continue
            for line in block["lines"]:
                for span in line["spans"]:
                    if span["text"].strip():
                        sizes.append(span["size"])

    if not sizes:
        doc.close()
        return [], []

    sizes_sorted = sorted(sizes)
    median_size = sizes_sorted[len(sizes_sorted) // 2]
    h1_threshold = median_size * 1.4
    h2_threshold = median_size * 1.15

    # Second pass: build sections and unbroken page records
    sections: list[DocSection] = []
    pages: list[DocPage] = []
    cur_ch, cur_se, cur_sub = 0, 0, ""
    cur_title = ""
    cur_lines: list[str] = []
    cur_page_start = 1
    cur_page_end = 1

    def flush():
        if not cur_title and not cur_lines:
            return
        content = "\n".join(line for line in cur_lines if line.strip())
        if not content:
            return
        page_range = str(cur_page_start) if cur_page_start == cur_page_end \
            else f"{cur_page_start}-{cur_page_end}"
        sec = DocSection(
            source_path=source,
            doc_type=doc_type,
            chapter=cur_ch,
            section=cur_se,
            subsection=cur_sub,
            title=cur_title,
            content=content,
            page_range=page_range,
            feature_tags=_extract_tags(cur_title, content),
            doc_name=doc_name,
            doc_revision=doc_revision,
            doc_status=doc_status,
        )
        sections.extend(_split_section(sec))

    for page_idx, page in enumerate(doc, start=1):
        items = _extract_pdf_page_items(page)
        page_lines: list[str] = []

        for _y0, text, max_size, is_table in items:
            page_lines.append(text)
            if is_table:
                cur_lines.append(text)
                cur_page_end = page_idx
                continue

            if max_size >= h1_threshold:
                flush()
                cur_ch, cur_se, cur_sub = _parse_heading_number(text)
                cur_se = 0
                cur_title = text
                cur_lines = []
                cur_page_start = page_idx
                cur_page_end = page_idx

            elif max_size >= h2_threshold:
                flush()
                ch2, se2, sub2 = _parse_heading_number(text)
                if ch2:
                    cur_ch = ch2
                cur_se = se2
                cur_sub = sub2
                cur_title = text
                cur_lines = []
                cur_page_start = page_idx
                cur_page_end = page_idx

            else:
                cur_lines.append(text)
                cur_page_end = page_idx

        page_text = "\n".join(page_lines).strip()
        if not page_text:
            page_text = page.get_text("text").strip()
        if page_text:
            pages.append(
                DocPage(
                    source_path=source,
                    doc_name=doc_name,
                    page_number=page_idx,
                    content=page_text,
                )
            )

    flush()
    doc.close()
    return sections, pages


def parse_pdf(path: Path, doc_type: str = "pdf") -> list[DocSection]:
    sections, _ = parse_pdf_with_pages(path, doc_type=doc_type)
    return sections


# ── HTML parser ──────────────────────────────────────────────────────────────

_BOILERPLATE_IDS = re.compile(r"(nav|toc|sidebar|header|footer|menu)", re.I)
_BOILERPLATE_CLASSES = re.compile(r"(nav|toc|sidebar|header|footer|menu|breadcrumb)", re.I)


def _is_boilerplate(tag) -> bool:
    if not hasattr(tag, "attrs") or tag.attrs is None:
        return False
    tag_id = (tag.attrs.get("id", "") or "")
    tag_cls = " ".join(tag.attrs.get("class", []) or [])
    return bool(
        _BOILERPLATE_IDS.search(tag_id)
        or _BOILERPLATE_CLASSES.search(tag_cls)
        or tag.name in ("nav", "header", "footer", "aside")
    )


def parse_doc_file(path: Path) -> list[DocSection]:
    """Dispatch to parse_pdf or parse_html based on file suffix.

    Must be module-level (not a lambda/nested function) so ProcessPoolExecutor
    can pickle it for cross-process submission.
    """
    if path.suffix.lower() == ".pdf":
        return parse_pdf(path)
    return parse_html(path)


def parse_doc_file_with_pages(path: Path) -> tuple[list[DocSection], list[DocPage]]:
    """Dispatch to PDF/HTML parser returning `(sections, pages)`."""
    if path.suffix.lower() == ".pdf":
        return parse_pdf_with_pages(path)
    return parse_html(path), []


def _extract_html_table(table_tag) -> list[str]:
    rows: list[list[str | None]] = []
    for tr in table_tag.find_all("tr"):
        cells = [cell.get_text(" ", strip=True) for cell in tr.find_all(["th", "td"])]
        if cells:
            rows.append(cells)
    return _format_markdown_table(rows)


def parse_html(path: Path, doc_type: str = "html") -> list[DocSection]:
    from bs4 import BeautifulSoup, Tag

    text = path.read_text(encoding="utf-8", errors="replace")
    soup = BeautifulSoup(text, "html.parser")

    # Remove boilerplate tags
    for tag in soup.find_all(True):
        if _is_boilerplate(tag):
            tag.decompose()

    source = str(path)
    doc_name = path.name
    doc_revision = _extract_revision(path.stem)
    doc_status = _extract_status(path.stem)
    sections: list[DocSection] = []
    cur_ch, cur_se, cur_sub = 0, 0, ""
    cur_title = ""
    cur_lines: list[str] = []

    def flush():
        if not cur_title and not cur_lines:
            return
        content = "\n".join(line for line in cur_lines if line.strip())
        if not content:
            return
        sec = DocSection(
            source_path=source,
            doc_type=doc_type,
            chapter=cur_ch,
            section=cur_se,
            subsection=cur_sub,
            title=cur_title,
            content=content,
            page_range="",
            feature_tags=_extract_tags(cur_title, content),
            doc_name=doc_name,
            doc_revision=doc_revision,
            doc_status=doc_status,
        )
        sections.extend(_split_section(sec))

    HEADING_TAGS = {"h1", "h2", "h3", "h4"}
    SKIP_INSIDE = {"table", "pre"}

    def _inside_skipped(el) -> bool:
        for parent in el.parents:
            if getattr(parent, "name", None) in SKIP_INSIDE:
                return True
        return False

    for element in soup.body.descendants if soup.body else []:
        if not isinstance(element, Tag):
            continue
        if _inside_skipped(element):
            continue

        if element.name in HEADING_TAGS:
            heading_text = element.get_text(" ", strip=True)
            if not heading_text:
                continue
            flush()
            cur_lines = []
            if element.name == "h1":
                cur_ch, cur_se, cur_sub = _parse_heading_number(heading_text)
                cur_se = 0
            elif element.name == "h2":
                ch2, se2, sub2 = _parse_heading_number(heading_text)
                if ch2:
                    cur_ch = ch2
                cur_se = se2
                cur_sub = sub2
            elif element.name in ("h3", "h4"):
                _, _, sub3 = _parse_heading_number(heading_text)
                cur_sub = sub3 or heading_text[:40]
            cur_title = heading_text

        elif element.name == "table":
            md_lines = _extract_html_table(element)
            if md_lines:
                cur_lines.append("\n".join(md_lines))

        elif element.name == "pre":
            code_txt = element.get_text("\n", strip=True)
            if code_txt:
                cur_lines.append(code_txt)

        elif element.name in ("p", "li"):
            if element.name == "li" and element.find_parent("p"):
                continue
            para = element.get_text(" ", strip=True)
            if para:
                cur_lines.append(f"- {para}" if element.name == "li" else para)

    flush()
    return sections
