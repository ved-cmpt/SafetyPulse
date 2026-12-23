"""Word files. Real heading styles, repeating table headers and page number fields."""

from __future__ import annotations

import io
from datetime import UTC
from typing import Any

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Emu, Inches, Pt, RGBColor

from app.exports.common import AUTHOR, SIMULATION_LABEL
from app.exports.model import Block, Bullets, DocumentModel, Grid, Heading, PageBreak, Para, clean, runs

FONT = "Arial"
INK, TEAL, MUTED = RGBColor(0x1F, 0x29, 0x37), RGBColor(0x0F, 0x5F, 0x59), RGBColor(0x47, 0x55, 0x69)
WIDTH = Inches(6.7)


def _el(tag: str, **attrs: str) -> Any:
    e = OxmlElement(tag)
    for k, v in attrs.items():
        e.set(qn(f"w:{k}"), v)
    return e


def _style(doc: Any, name: str, size: float, *, bold: bool, color: RGBColor, before: float, after: float) -> None:
    st = doc.styles[name]
    st.font.name, st.font.size, st.font.bold, st.font.italic = FONT, Pt(size), bold, False
    st.font.color.rgb = color
    props = st.element.get_or_add_rPr()
    for spacing in props.findall(qn("w:spacing")):
        props.remove(spacing)
    fonts = props.get_or_add_rFonts()
    for a in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        fonts.attrib.pop(qn(f"w:{a}"), None)
    for a in ("ascii", "hAnsi", "eastAsia", "cs"):
        fonts.set(qn(f"w:{a}"), FONT)
    st.paragraph_format.space_before, st.paragraph_format.space_after = Pt(before), Pt(after)


def _write(paragraph: Any, text: str, *, bold: bool = False, color: RGBColor | None = None) -> None:
    for part, strong in runs(text):
        r = paragraph.add_run(part)
        r.bold = True if (bold or strong) else None
        if color is not None:
            r.font.color.rgb = color


def _field(paragraph: Any, code: str) -> None:
    for kind, text in (("begin", None), (None, code), ("separate", None), (None, "1"), ("end", None)):
        r = paragraph.add_run()
        if kind:
            r._r.append(_el("w:fldChar", fldCharType=kind))
        elif text == code:
            instr = _el("w:instrText")
            instr.text = f" {code} "
            r._r.append(instr)
        else:
            r.text = str(text)


def _shade(cell: Any, fill: str) -> None:
    cell._tc.get_or_add_tcPr().append(_el("w:shd", val="clear", color="auto", fill=fill))


def _grid(doc: Any, g: Grid) -> None:
    cols = len(g.headers) or len(g.rows[0])
    table = doc.add_table(rows=0, cols=cols)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    pr = table._tbl.tblPr
    borders = _el("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        borders.append(_el(f"w:{side}", val="single", sz="4", space="0", color="CBD5E1"))
    pr.append(borders)
    margins = _el("w:tblCellMar")
    for side, w in (("top", "50"), ("left", "90"), ("bottom", "50"), ("right", "90")):
        margins.append(_el(f"w:{side}", w=w, type="dxa"))
    pr.append(margins)
    pr.append(_el("w:tblInd", w="90", type="dxa"))
    if g.summary:
        pr.append(_el("w:tblCaption", val=clean(g.summary)))
        pr.append(_el("w:tblDescription", val=clean(g.summary)))
    shares = list(g.widths) or [1 / cols] * cols
    widths = [Emu(int(WIDTH * s / sum(shares))) for s in shares]
    for column, column_width in zip(table.columns, widths, strict=True):
        column.width = column_width
    total = len(g.rows) + bool(g.headers)
    together = total <= 9  # a short table stays on one page
    for index, values in enumerate(([g.headers] if g.headers else []) + g.rows):
        header = bool(g.headers) and index == 0
        row = table.add_row()
        props = row._tr.get_or_add_trPr()
        props.append(_el("w:cantSplit"))
        if header:
            props.append(_el("w:tblHeader"))
        if g.tall and not header:
            row.height = Inches(0.36)
        for i, (cell, value) in enumerate(zip(row.cells, values, strict=True)):
            cell.width = widths[i]
            label = header or (not g.headers and i == 0)
            for n, line in enumerate(clean(value).split("\n")):
                p = cell.paragraphs[0] if n == 0 else cell.add_paragraph()
                p.paragraph_format.space_after = Pt(1)
                p.style = doc.styles["Table Text"]
                p.paragraph_format.keep_with_next = header or (together and index < total - 1) or None
                _write(p, line, bold=label)
            if label:
                _shade(cell, "E8EDF2" if header else "F4F6F8")
    gap = doc.add_paragraph()
    gap.paragraph_format.space_after = Pt(2)
    gap.paragraph_format.line_spacing = Pt(8)


def _bullets(doc: Any, b: Bullets) -> None:
    style = "List Number" if b.numbered else "List Bullet"
    num_id = None
    if b.numbered:  # each numbered list starts again at 1
        numbering = doc.part.numbering_part.numbering_definitions._numbering
        base = doc.styles[style].element.pPr.numPr.numId.val
        abstract = next(n.abstractNumId.val for n in numbering.num_lst if n.numId == base)
        num = numbering.add_num(abstract)
        num.add_lvlOverride(ilvl=0).add_startOverride(1)
        num_id = num.numId
    for item in b.items:
        p = doc.add_paragraph(style=style)
        p.paragraph_format.space_after = Pt(2)
        _write(p, item)
        if num_id is not None:
            pr = p._p.get_or_add_pPr().get_or_add_numPr()
            pr.get_or_add_ilvl().val, pr.get_or_add_numId().val = 0, num_id


def _block(doc: Any, b: Block) -> None:
    if isinstance(b, Heading):
        doc.add_heading(clean(b.text), level=min(b.level, 3))
    elif isinstance(b, Para):
        p = doc.add_paragraph(style="Quote" if b.style == "quote" else None)
        _write(p, b.text, bold=b.style == "key", color=MUTED if b.style == "note" else None)
        if b.style == "note":
            p.paragraph_format.keep_with_next = True
            for r in p.runs:
                r.font.size = Pt(9)
    elif isinstance(b, Bullets):
        _bullets(doc, b)
    elif isinstance(b, Grid):
        _grid(doc, b)
    elif isinstance(b, PageBreak):
        doc.add_page_break()


def render_docx(m: DocumentModel) -> bytes:
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.left_margin = section.right_margin = Inches(0.9)
    section.top_margin, section.bottom_margin = Inches(0.9), Inches(0.8)
    _style(doc, "Normal", 10, bold=False, color=INK, before=0, after=6)
    _style(doc, "Title", 20, bold=True, color=INK, before=0, after=2)
    _style(doc, "Subtitle", 11, bold=False, color=MUTED, before=0, after=10)
    _style(doc, "Heading 1", 14, bold=True, color=TEAL, before=14, after=5)
    _style(doc, "Heading 2", 11.5, bold=True, color=INK, before=9, after=3)
    _style(doc, "Heading 3", 10, bold=True, color=MUTED, before=6, after=2)
    _style(doc, "Quote", 10, bold=False, color=INK, before=2, after=8)
    doc.styles["Quote"].paragraph_format.left_indent = Inches(0.25)
    small = doc.styles.add_style("Table Text", 1)
    small.base_style = doc.styles["Normal"]
    small.font.size = Pt(9)
    small.paragraph_format.space_after = Pt(1)
    title_props = doc.styles["Title"].element.get_or_add_pPr()
    for border in title_props.findall(qn("w:pBdr")):
        title_props.remove(border)
    lang = _el("w:lang", val="en-CA")
    doc.styles["Normal"].element.get_or_add_rPr().append(lang)

    head = section.header.paragraphs[0]
    _write(head, f"{m.code} | {m.status}", color=MUTED)
    foot = section.footer.paragraphs[0]
    foot.paragraph_format.tab_stops.add_tab_stop(WIDTH, 2)  # right aligned
    for stop in ("Header", "Footer"):
        for tab in doc.styles[stop].element.findall(f".//{qn('w:tabs')}"):
            tab.getparent().remove(tab)
    _write(foot, f"{SIMULATION_LABEL}\tPage ", color=MUTED)
    _field(foot, "PAGE")
    foot.add_run(" of ")
    _field(foot, "NUMPAGES")
    for p in (head, foot):
        for r in p.runs:
            r.font.size = Pt(8)
            r.font.color.rgb = MUTED

    doc.add_paragraph(clean(m.title), style="Title")
    doc.add_paragraph(clean(m.subtitle), style="Subtitle")
    for b in m.blocks:
        _block(doc, b)

    core = doc.core_properties
    core.author = core.last_modified_by = AUTHOR
    core.title, core.subject, core.comments, core.keywords = clean(m.title), clean(m.subject), SIMULATION_LABEL, m.code
    core.created = core.modified = m.generated_at.astimezone(UTC).replace(tzinfo=None)
    core.language = "en-CA"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
