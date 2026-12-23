"""PowerPoint briefing: editable text, tables and native charts, with speaker notes."""

from __future__ import annotations

import io
from datetime import UTC
from typing import Any

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from app.exports.common import AUTHOR, SIMULATION_LABEL
from app.exports.model import Bars, DeckModel, Grid, Slide, clean, runs
from app.exports.pdf import wrapped

FONT = "Arial"
INK, TEAL, MUTED = RGBColor(0x1F, 0x29, 0x37), RGBColor(0x0F, 0x5F, 0x59), RGBColor(0x47, 0x55, 0x69)
HEAD, LABEL, WHITE = RGBColor(0xE8, 0xED, 0xF2), RGBColor(0xF4, 0xF6, 0xF8), RGBColor(0xFF, 0xFF, 0xFF)
LEFT, WIDTH = Inches(0.7), Inches(11.933)


def _text(frame: Any, text: str, size: float, *, bold: bool = False, color: RGBColor = INK) -> None:
    frame.word_wrap = True
    for i, line in enumerate(clean(text).split("\n")):
        p = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        for part, strong in runs(line):
            r = p.add_run()
            r.text = part
            r.font.name, r.font.size, r.font.bold = FONT, Pt(size), bold or strong
            r.font.color.rgb = color


def _box(slide: Any, left: Any, top: Any, width: Any, height: Any, name: str) -> Any:
    box = slide.shapes.add_textbox(left, top, width, height)
    box.name = name
    f = box.text_frame
    f.margin_left = f.margin_right = f.margin_top = f.margin_bottom = 0
    return box


def _heights(g: Grid, widths: list[float], size: float) -> list[float]:
    """Row heights in inches, so that the table is placed at the size it will be shown."""
    rows = ([g.headers] if g.headers else []) + g.rows
    out = []
    for n, row in enumerate(rows):
        lines = [
            wrapped(v, size, (w - 0.22) * 72, bold=(bool(g.headers) and n == 0) or (not g.headers and i == 0))
            for i, (v, w) in enumerate(zip(row, widths, strict=True))
        ]
        out.append(max(lines) * size * 1.2 / 72 + 0.14)
    return out


def _border(cell: Any) -> None:
    props = cell._tc.get_or_add_tcPr()
    for n, side in enumerate(("lnL", "lnR", "lnT", "lnB")):
        line = props.makeelement(qn(f"a:{side}"), {"w": "6350"})
        fill = line.makeelement(qn("a:solidFill"), {})
        fill.append(fill.makeelement(qn("a:srgbClr"), {"val": "CBD5E1"}))
        line.append(fill)
        props.insert(n, line)


def _grid(slide: Any, g: Grid, top: float, width: float, room: float) -> None:
    cols = len(g.headers) or len(g.rows[0])
    shares = list(g.widths) or [1 / cols] * cols
    widths = [width * s / sum(shares) for s in shares]
    size, heights = 18.0, _heights(g, widths, 18)
    while sum(heights) > room and size > 10:
        size -= 1
        heights = _heights(g, widths, size)
    count = len(g.rows) + (1 if g.headers else 0)
    shape = slide.shapes.add_table(count, cols, LEFT, Inches(top), Inches(width), Inches(sum(heights)))
    shape.name = "Table"
    shape._element.nvGraphicFramePr.cNvPr.set("descr", clean(g.summary))
    table = shape.table
    table.first_row, table.horz_banding, table.first_col = bool(g.headers), False, not g.headers
    style = table._tbl.tblPr.find(qn("a:tableStyleId"))
    if style is not None:
        style.text = "{5940675A-B579-460E-94D1-54222C63F5DA}"  # plain grid, no theme colours
    for i, w in enumerate(widths):
        table.columns[i].width = Inches(w)
    for r, values in enumerate(([g.headers] if g.headers else []) + g.rows):
        table.rows[r].height = Inches(heights[r])
        for i, value in enumerate(values):
            cell = table.cell(r, i)
            label = (bool(g.headers) and r == 0) or (not g.headers and i == 0)
            cell.margin_left = cell.margin_right = Inches(0.1)
            cell.margin_top = cell.margin_bottom = Inches(0.06)
            cell.vertical_anchor = MSO_ANCHOR.TOP
            cell.fill.solid()
            cell.fill.fore_color.rgb = (HEAD if g.headers else LABEL) if label else WHITE
            _text(cell.text_frame, value, size, bold=label)
            _border(cell)


def _chart(slide: Any, b: Bars, top: float) -> None:
    data = CategoryChartData(number_format="0.0")
    data.categories = b.categories
    data.add_series(b.title, b.values)
    width = Inches(11.933 * 0.36)
    frame = slide.shapes.add_chart(
        XL_CHART_TYPE.BAR_CLUSTERED, LEFT + WIDTH - width, Inches(top), width, Inches(3.2), data
    )
    frame.name = "Chart"
    frame._element.nvGraphicFramePr.cNvPr.set("descr", clean(b.description))
    chart = frame.chart
    chart.has_legend, chart.has_title = False, True
    _text(chart.chart_title.text_frame, b.title, 13, bold=True)
    chart.font.name, chart.font.size = FONT, Pt(12)
    chart.value_axis.minimum_scale, chart.value_axis.maximum_scale = 0, 100
    chart.value_axis.has_major_gridlines, chart.value_axis.major_unit = False, 25
    chart.value_axis.tick_labels.number_format = "0"
    chart.value_axis.tick_labels.number_format_is_linked = False
    chart.category_axis.reverse_order = True
    plot = chart.plots[0]
    plot.gap_width, plot.has_data_labels = 60, True
    plot.data_labels.number_format, plot.data_labels.number_format_is_linked = '0.0"%"', False
    plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    fill = plot.series[0].format.fill
    fill.solid()
    fill.fore_color.rgb = TEAL


def _slide(prs: Any, layout: Any, m: DeckModel, s: Slide, number: int) -> None:
    slide = prs.slides.add_slide(layout)
    title_lines = wrapped(s.title, 28, 11.9 * 72, bold=True)
    title = slide.shapes.title
    title.left, title.top, title.width = LEFT, Inches(0.5), WIDTH
    title.height = Inches(0.5 * title_lines)
    f = title.text_frame
    f.margin_left = f.margin_right = f.margin_top = f.margin_bottom = 0
    f.vertical_anchor = MSO_ANCHOR.TOP
    _text(f, s.title, 28, bold=True)
    f.paragraphs[0].alignment = PP_ALIGN.LEFT
    top = 0.5 + 0.5 * title_lines + 0.1
    lead_lines = wrapped(s.lead, 18, 11.9 * 72)
    _text(_box(slide, LEFT, Inches(top), WIDTH, Inches(0.31 * lead_lines), "Lead").text_frame, s.lead, 18, color=MUTED)
    top += 0.31 * lead_lines + 0.25
    _grid(slide, s.grid, top, 11.933 * (0.6 if s.chart else 1), 6.85 - top)
    if s.chart:
        _chart(slide, s.chart, top)
    foot = f"{SIMULATION_LABEL}  {m.code}, {m.status}. {s.source}"
    _text(_box(slide, LEFT, Inches(6.98), Inches(11), Inches(0.25), "Footer").text_frame, foot, 10, color=MUTED)
    page = _box(slide, LEFT + WIDTH - Inches(0.9), Inches(6.98), Inches(0.9), Inches(0.25), "Slide number").text_frame
    _text(page, f"{number} of {len(m.slides)}", 10, color=MUTED)
    page.paragraphs[0].alignment = PP_ALIGN.RIGHT
    slide.notes_slide.notes_text_frame.text = clean(s.notes)


def render_pptx(m: DeckModel) -> bytes:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    keep = prs.slide_layouts[5]  # title only
    for layout in list(prs.slide_layouts):
        if layout is not keep:
            prs.slide_layouts.remove(layout)
    # the built-in master is 4:3, so its placeholders are widened to the new page
    for holder in (prs.slide_master, keep):
        for shape in list(holder.placeholders):
            kind = shape.placeholder_format.type
            if kind is not None and "TITLE" in str(kind):
                shape.left, shape.top, shape.width, shape.height = LEFT, Inches(0.5), WIDTH, Inches(0.6)
            elif holder is keep:
                shape._element.getparent().remove(shape._element)
            else:
                shape.left = Emu(int(shape.left * 13.333 / 10))
                shape.width = Emu(int(shape.width * 13.333 / 10))
    for number, s in enumerate(m.slides, start=1):
        _slide(prs, keep, m, s, number)
    core = prs.core_properties
    core.author = core.last_modified_by = AUTHOR
    core.title, core.subject, core.comments, core.keywords = clean(m.title), clean(m.subject), SIMULATION_LABEL, m.code
    core.created = core.modified = m.generated_at.astimezone(UTC).replace(tzinfo=None)
    core.language = "en-CA"
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
