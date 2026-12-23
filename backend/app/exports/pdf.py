"""PDF files, drawn directly from the content model. No office suite is needed on the server."""

from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.graphics.charts.barcharts import HorizontalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    KeepTogether,
    ListFlowable,
    ListItem,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus import PageBreak as NewPage

from app.exports.common import AUTHOR, SIMULATION_LABEL
from app.exports.model import Bars, Bullets, DeckModel, DocumentModel, Grid, Heading, PageBreak, Para, clean, runs

INK, TEAL, MUTED = HexColor("#1F2937"), HexColor("#0F5F59"), HexColor("#475569")
RULE, HEAD, LABEL = HexColor("#CBD5E1"), HexColor("#E8EDF2"), HexColor("#F4F6F8")
FONTS = Path(__file__).parent / "fonts"
WIDTH = 6.7 * inch
SLIDE = (13.333 * inch, 7.5 * inch)


@lru_cache(maxsize=1)
def _fonts() -> None:
    for name, file in (("Sans", "Regular"), ("Sans-Bold", "Bold"), ("Sans-Italic", "Italic")):
        pdfmetrics.registerFont(TTFont(name, str(FONTS / f"LiberationSans-{file}.ttf")))
    pdfmetrics.registerFontFamily("Sans", normal="Sans", bold="Sans-Bold", italic="Sans-Italic", boldItalic="Sans-Bold")


def wrapped(text: str, size: float, width: float, *, bold: bool = False) -> int:
    """Number of lines the text takes. Arial and Liberation Sans have the same widths."""
    _fonts()
    lines = simpleSplit(clean(text).replace("**", ""), "Sans-Bold" if bold else "Sans", size, width)
    return max(1, len(lines))


def _s(name: str, size: float, *, bold: bool = False, color: Any = INK, before: float = 0, after: float = 0, **kw: Any):
    return ParagraphStyle(
        name, fontName="Sans-Bold" if bold else "Sans", fontSize=size, leading=size * 1.3, textColor=color,
        spaceBefore=before, spaceAfter=after, alignment=TA_LEFT, splitLongWords=1, **kw,
    )  # fmt: skip


BODY = _s("body", 9.6, after=6)
STYLES = {
    "title": _s("title", 19, bold=True, after=3),
    "subtitle": _s("subtitle", 11, color=MUTED, after=10),
    "h1": _s("h1", 13.5, bold=True, color=TEAL, before=13, after=5, keepWithNext=1),
    "h2": _s("h2", 11, bold=True, before=8, after=3, keepWithNext=1),
    "h3": _s("h3", 9.6, bold=True, color=MUTED, before=6, after=2, keepWithNext=1),
    "body": BODY,
    "key": _s("key", 9.6, bold=True, after=6),
    "note": _s("note", 8.6, color=MUTED, after=6, keepWithNext=1),
    "quote": _s("quote", 9.6, after=8, leftIndent=16),
    "cell": _s("cell", 8.6),
    "label": _s("label", 8.6, bold=True),
}


def _markup(text: str) -> str:
    return "".join(f"<b>{escape(t)}</b>" if bold else escape(t) for t, bold in runs(text)).replace("\n", "<br/>")


def _table(g: Grid, width: float, cell: ParagraphStyle, label: ParagraphStyle, pad: float = 4) -> Table:
    cols = len(g.headers) or len(g.rows[0])
    shares = list(g.widths) or [1 / cols] * cols
    data = [[Paragraph(_markup(h), label) for h in g.headers]] if g.headers else []
    for row in g.rows:
        data.append([Paragraph(_markup(v), label if not g.headers and i == 0 else cell) for i, v in enumerate(row)])
    heights = [None] * (1 if g.headers else 0) + [26 if g.tall else None] * len(g.rows)
    t = Table(
        data, colWidths=[width * s / sum(shares) for s in shares], rowHeights=heights,
        repeatRows=1 if g.headers else 0, hAlign="LEFT",
    )  # fmt: skip
    fill = ("BACKGROUND", (0, 0), (-1, 0), HEAD) if g.headers else ("BACKGROUND", (0, 0), (0, -1), LABEL)
    t.setStyle(
        TableStyle(
            [("GRID", (0, 0), (-1, -1), 0.5, RULE), ("VALIGN", (0, 0), (-1, -1), "TOP"), fill,
             ("LEFTPADDING", (0, 0), (-1, -1), pad + 1), ("RIGHTPADDING", (0, 0), (-1, -1), pad + 1),
             ("TOPPADDING", (0, 0), (-1, -1), pad - 0.5), ("BOTTOMPADDING", (0, 0), (-1, -1), pad)]
        )
    )  # fmt: skip
    return t


class _Doc(BaseDocTemplate):
    def afterFlowable(self, flowable: Flowable) -> None:
        name = getattr(getattr(flowable, "style", None), "name", "")
        if name in ("h1", "h2") and isinstance(flowable, Paragraph):
            key = f"h{self.seq.nextf('heading')}"
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(flowable.getPlainText(), key, 0 if name == "h1" else 1, closed=name == "h1")


def _numbered(draw: Any) -> type[Canvas]:
    """Canvas that draws "Page x of y" once the page count is known."""

    class Numbered(Canvas):
        def __init__(self, *a: Any, **k: Any) -> None:
            super().__init__(*a, **k)
            self._pages: list[dict[str, Any]] = []

        def showPage(self) -> None:
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self) -> None:
            for state in self._pages:
                self.__dict__.update(state)
                draw(self, self._pageNumber, len(self._pages))
                super().showPage()
            super().save()

    return Numbered


def _properties(c: Any, title: str, subject: str) -> None:
    c.setTitle(clean(title))
    c.setAuthor(AUTHOR)
    c.setCreator(AUTHOR)
    c.setProducer(AUTHOR)
    c.setSubject(clean(subject) or SIMULATION_LABEL)
    c.setKeywords(SIMULATION_LABEL)


def render_pdf(m: DocumentModel) -> bytes:
    _fonts()
    story: list[Any] = [
        Paragraph(_markup(m.title), STYLES["title"]),
        Paragraph(_markup(m.subtitle), STYLES["subtitle"]),
    ]
    for n, b in enumerate(m.blocks):
        if isinstance(b, Heading):
            story.append(Paragraph(_markup(b.text), STYLES[f"h{min(b.level, 3)}"]))
        elif isinstance(b, Para):
            story.append(Paragraph(_markup(b.text), STYLES[b.style]))
        elif isinstance(b, Bullets):
            items = [ListItem(Paragraph(_markup(t), _s("li", 9.6, after=2)), leftIndent=16) for t in b.items]
            kind = {"bulletType": "1", "bulletFormat": "%s."} if b.numbered else {"bulletType": "bullet", "start": "•"}
            listing = ListFlowable(items, leftIndent=16, bulletFontName="Sans", bulletFontSize=9.6, **kind)
            if n and isinstance(m.blocks[n - 1], Heading) and len(items) <= 6:
                story.append(KeepTogether([story.pop(), listing]))  # a short list stays with its heading
            else:
                story.append(listing)
            story.append(Spacer(1, 4))
        elif isinstance(b, Grid):
            story += [_table(b, WIDTH, STYLES["cell"], STYLES["label"]), Spacer(1, 8)]
        elif isinstance(b, PageBreak):
            story.append(NewPage())

    def frame(c: Any, page: int, total: int) -> None:
        c.setFont("Sans", 8)
        c.setFillColor(MUTED)
        c.drawString(0.9 * inch, letter[1] - 0.55 * inch, f"{m.code} | {clean(m.status)}")
        c.drawString(0.9 * inch, 0.5 * inch, SIMULATION_LABEL)
        c.drawRightString(letter[0] - 0.9 * inch, 0.5 * inch, f"Page {page} of {total}")
        _properties(c, m.title, m.subject)

    buf = io.BytesIO()
    doc = _Doc(buf, pagesize=letter, lang="en-CA")
    body = Frame(0.9 * inch, 0.8 * inch, WIDTH, letter[1] - 1.65 * inch, 0, 0, 0, 0)
    doc.addPageTemplates([PageTemplate(id="page", frames=[body])])
    doc.build(story, canvasmaker=_numbered(frame))
    return buf.getvalue()


# ---- slides ------------------------------------------------------------------------------------------------
def _bars(b: Bars, width: float, height: float) -> Drawing:
    d = Drawing(width, height)
    d.add(String(0, height - 14, b.title, fontName="Sans-Bold", fontSize=13, fillColor=INK))
    chart = HorizontalBarChart()
    chart.x, chart.y, chart.width, chart.height = 90, 24, width - 130, height - 60
    chart.data = [tuple(b.values)]
    chart.categoryAxis.categoryNames = b.categories
    chart.categoryAxis.reverseDirection = 1
    chart.categoryAxis.labels.fontName = chart.valueAxis.labels.fontName = "Sans"
    chart.categoryAxis.labels.fontSize = chart.valueAxis.labels.fontSize = 12
    chart.valueAxis.valueMin, chart.valueAxis.valueMax, chart.valueAxis.valueStep = 0, 100, 25
    chart.valueAxis.strokeColor = chart.categoryAxis.strokeColor = RULE
    chart.bars[0].fillColor, chart.bars[0].strokeColor = TEAL, None
    chart.barLabelFormat = "%0.1f%%"
    chart.barLabels.fontName, chart.barLabels.fontSize, chart.barLabels.nudge = "Sans", 12, 22
    chart.groupSpacing = 14
    d.add(chart)
    return d


def render_deck_pdf(m: DeckModel) -> bytes:
    """One page for each slide, in the same positions as the PowerPoint file."""
    _fonts()
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=SLIDE, lang="en-CA")
    _properties(c, m.title, m.subject)
    w, h = SLIDE
    left, inner = 0.7 * inch, w - 1.4 * inch
    for n, s in enumerate(m.slides, start=1):
        title = Paragraph(_markup(s.title), _s("st", 28, bold=True))
        _, th = title.wrap(inner, 100)
        title.drawOn(c, left, h - 0.55 * inch - th)
        lead = Paragraph(_markup(s.lead), _s("sl", 18, color=MUTED))
        _, lh = lead.wrap(inner, 100)
        top = h - 0.75 * inch - th - lh
        lead.drawOn(c, left, top)
        grid_w = inner * (0.6 if s.chart else 1)
        for size in (18, 17, 16, 15, 14, 13, 12, 11, 10):
            table = _table(s.grid, grid_w, _s("sc", size), _s("sb", size, bold=True), pad=7)
            _, gh = table.wrap(grid_w, 1000)
            if gh <= top - 1.0 * inch:
                break
        table.drawOn(c, left, top - 0.25 * inch - gh)
        if s.chart:
            cw, ch = inner * 0.36, 3.2 * inch
            _bars(s.chart, cw, ch).drawOn(c, left + inner - cw, top - 0.25 * inch - ch)
        c.setFont("Sans", 10)
        c.setFillColor(MUTED)
        c.drawString(left, 0.4 * inch, f"{SIMULATION_LABEL}  {m.code}, {clean(m.status)}. {clean(s.source)}")
        c.drawRightString(w - left, 0.4 * inch, f"{n} of {len(m.slides)}")
        c.bookmarkPage(f"s{n}")
        c.addOutlineEntry(clean(s.title), f"s{n}", 0)
        c.showPage()
    c.save()
    return buf.getvalue()
