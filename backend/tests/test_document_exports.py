from __future__ import annotations

import io
import re
import sys
import zipfile

import pytest
from docx import Document as Word
from openpyxl import load_workbook
from pptx import Presentation
from pypdf import PdfReader

from app.exports.model import clip, from_markdown
from tests.conftest import Demo
from tests.test_cases import case

LABEL = "Independent portfolio simulation | Fictional records."


def fetch(demo: Demo, path: str, expect: int = 200, **params) -> bytes:
    r = demo.request("GET", path, params=params)
    assert r.status_code == expect, r.text[:300]
    if expect == 200:
        assert re.search(rf'filename="safetypulse-[a-z0-9-]+\.{params["format"]}"', r.headers["content-disposition"])
        assert r.headers["cache-control"] == "no-store"
    return r.content


def word_text(data: bytes) -> str:
    doc = Word(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs]
    parts += [c.text for t in doc.tables for row in t.rows for c in row.cells]
    return flat(" ".join(parts))


def pdf_text(data: bytes) -> str:
    return flat(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages))


def deck_text(data: bytes) -> str:
    parts = []
    for slide in Presentation(io.BytesIO(data)).slides:
        for sh in slide.shapes:
            if sh.has_text_frame:
                parts.append(sh.text_frame.text)
            if sh.has_table:
                parts += [c.text for row in sh.table.rows for c in row.cells]
    return flat(" ".join(parts))


def flat(text: str) -> str:
    return re.sub(r"\s+", "", text)


def has(text: str, *values: str) -> None:
    for v in values:
        assert flat(v) in text, v


def paths(demo: Demo, kind: str) -> dict[str, str]:
    s = case(demo, kind)
    return {
        "program": f"/programs/{s['program']['id']}/proposal",
        "committee": f"/meetings/{s['meeting_id']}/packet",
        "briefing": f"/changes/{s['change_id']}/briefing",
    }


def test_program_proposal_is_complete_in_word_and_pdf(demo: Demo):
    demo.as_("coord1")
    path = paths(demo, "starting")["program"]
    word, pdf = fetch(demo, path, format="docx"), fetch(demo, path, format="pdf")
    for text in (word_text(word), pdf_text(pdf)):
        has(
            text, "Findings marked “resolved” without evidence", "4 of 7 reviewed submissions",
            "The follow-up period has not ended", "Attachment A: Inspection Finding Follow-up Procedure",
            "PROC-001", "Draft, in review", "“Resolved” or “done” on its own is a comment, not evidence.",
            "Attachment B", "Attachment C", "Attachment D", "Announcement for supervisors", "Briefing for workers",
            "Simulated comments from fictional reviewers", "OBS-001",
        )  # fmt: skip
    doc = Word(io.BytesIO(word))
    assert {"Title", "Heading 1", "Heading 2"} <= {p.style.name for p in doc.paragraphs}
    assert doc.core_properties.author == "SafetyPulse demo" == doc.core_properties.last_modified_by
    assert LABEL in doc.sections[0].footer.paragraphs[0].text
    xml = doc.element.xml
    assert xml.count("<w:tblHeader") == sum(1 for t in doc.tables if t.rows[0]._tr.xpath("./w:trPr/w:tblHeader"))
    assert xml.count("w:tblCaption") == len(doc.tables)
    reader = PdfReader(io.BytesIO(pdf))
    assert reader.metadata.author == "SafetyPulse demo" and reader.outline
    for n, page in enumerate(reader.pages, start=1):
        has(flat(page.extract_text()), LABEL, f"Page {n} of {len(reader.pages)}", "Draft for committee review")


def test_committee_packet_shows_amendment_apart_and_older_revision(demo: Demo):
    demo.as_("coord1")
    path = paths(demo, "completed")["committee"]
    latest = word_text(fetch(demo, path, format="docx"))
    has(
        latest,
        "Final minutes, revision 2",
        "Minutes, revision 1",
        "Amendment, revision 2",
        "This table is not part of the minutes",
    )
    first = pdf_text(fetch(demo, path, format="pdf", revision=1))
    has(first, "Final minutes, revision 1", "Should items that involve more than one crew be split?")
    assert flat("Amendment, revision") not in first
    fetch(demo, path, expect=404, format="pdf", revision=9)
    assert demo.request("GET", path, params={"format": "html"}).status_code == 422
    assert demo.request("GET", path, params={"revision": 0}).status_code == 422


def test_briefing_has_four_editable_slides_with_notes_and_native_chart(demo: Demo):
    demo.as_("coord1")
    path = paths(demo, "completed")["briefing"]
    deck = Presentation(io.BytesIO(fetch(demo, path, format="pptx")))
    assert len(deck.slides) == 4
    for slide in deck.slides:
        assert slide.shapes.title.text_frame.text and slide.notes_slide.notes_text_frame.text
        has(flat(" ".join(s.text_frame.text for s in slide.shapes if s.has_text_frame)), LABEL)
    (chart,) = [s for s in deck.slides[3].shapes if s.has_chart]
    assert list(chart.chart.plots[0].series[0].values) == [62.5, 87.5, 90]
    assert "62.5%" in chart._element.nvGraphicFramePr.cNvPr.get("descr")
    pdf = PdfReader(io.BytesIO(fetch(demo, path, format="pdf")))
    assert len(pdf.pages) == 4 and all(flat(LABEL) in flat(p.extract_text()) for p in pdf.pages)
    pending = Presentation(io.BytesIO(fetch(demo, paths(demo, "starting")["briefing"], format="pptx")))
    (chart,) = [s for s in pending.slides[3].shapes if s.has_chart]
    assert list(chart.chart.plots[0].categories) == ["Baseline", "Target"]  # no invented result
    fetch(demo, path, expect=404, format="pdf", revision=7)


def test_completed_case_agrees_across_app_and_every_format(demo: Demo):
    demo.as_("coord1")
    s = case(demo, "completed")
    p = paths(demo, "completed")
    action = demo.get("/actions", q="ACT-101", page_size=5)["items"][0]
    m = s["measure"]
    wb = load_workbook(io.BytesIO(demo.request("GET", "/exports/management-workbook").content))
    header = [c.value for c in wb["Submissions"][1]]
    attempts = [dict(zip(header, r, strict=True)) for r in wb["Submissions"].iter_rows(min_row=2, values_only=True)]
    last = [r for r in attempts if r["Action"] == "ACT-101"][-1]
    assert last["Evidence reference"] == "DMS-4160 debrief item review (fictional)" and last["Decision"] == "verified"
    detail = demo.get(f"/actions/{action['id']}")
    assert detail["submissions"][-1]["evidence_reference"] == last["Evidence reference"]
    program = [word_text(fetch(demo, p["program"], format="docx")), pdf_text(fetch(demo, p["program"], format="pdf"))]
    deck = [deck_text(fetch(demo, p["briefing"], format="pptx")), pdf_text(fetch(demo, p["briefing"], format="pdf"))]
    packet = [
        word_text(fetch(demo, p["committee"], format="docx")),
        pdf_text(fetch(demo, p["committee"], format="pdf")),
    ]
    for text in program + deck:
        has(
            text,
            "OBS-101",
            last["Evidence reference"],
            last["Reviewer"],
            f"{m['result_numerator']} of {m['result_denominator']} reviewed submissions",
            m["result_display"],
        )
        has(text, "Mar 7, 2026" if "Mar7,2026" in program[0] else "OBS-101", action["assignee"]["display_name"])
    due = detail["due_date"]
    for text in program[:1] + deck + packet:
        has(text, f"{int(due[8:])}, {due[:4]}")
    for text in packet:
        has(text, "ACT-101", "Verified with evidence", "DEC-101")


def test_regenerated_files_follow_the_records_but_finalized_minutes_do_not_change(demo: Demo):
    demo.as_("coord1")
    p = paths(demo, "completed")
    before = word_text(fetch(demo, p["committee"], format="docx"))
    action = demo.get("/actions", q="ACT-101", page_size=5)["items"][0]
    demo.transition(f"/actions/{action['id']}", action, "reopen", reason="The list leaves out one item.")
    after = word_text(fetch(demo, p["committee"], format="docx"))
    split = flat("This table is not part of the minutes")
    has(before.split(split)[-1], "Verified with evidence")
    has(after, "In progress. Reopened")
    minutes = [t[t.index(flat("Minutes, revision 1")) : t.index(split)] for t in (before, after)]
    assert minutes[0] == minutes[1]
    has(deck_text(fetch(demo, p["briefing"], format="pptx")), "Status now: in progress")
    wb = load_workbook(io.BytesIO(demo.request("GET", "/exports/management-workbook").content))
    row = next(r for r in wb["Actions"].iter_rows(min_row=2, values_only=True) if r[0] == "ACT-101")
    assert "in_progress" in row


def test_every_record_in_a_file_is_checked(demo: Demo):
    demo.as_("coord1")
    p, done = paths(demo, "starting"), paths(demo, "completed")
    demo.as_("viewer")
    for path in p.values():
        r = demo.request("GET", path)
        assert r.status_code in (403, 404), path
    demo.as_("rev1")  # sits on the committee but cannot open programs, changes or other people's actions
    text = word_text(fetch(demo, p["committee"], format="docx"))
    has(text, "Linked action not available to this persona")
    assert "ACT-001:" not in text and flat("Related change") not in text
    assert demo.request("GET", p["program"]).status_code == 403
    assert demo.request("GET", p["briefing"]).status_code in (403, 404)
    fetch(demo, "/templates/meeting-minutes", format="docx")
    assert done


def test_files_do_not_cross_workspaces(demo: Demo, app):
    demo.as_("coord1")
    p = paths(demo, "starting")
    other = Demo(app)
    other.as_("coord1")
    for path in p.values():
        assert other.request("GET", path).status_code == 404


@pytest.mark.parametrize("name", ["meeting-minutes", "inspection-record"])
def test_blank_templates(demo: Demo, name: str):
    text = word_text(fetch(demo, f"/templates/{name}", format="docx"))
    assert not re.search(r"(MTG|ACT|OBS|CHG)-\d", text)
    assert flat(LABEL) in pdf_text(fetch(demo, f"/templates/{name}", format="pdf"))


def test_long_and_unusual_text_is_kept(demo: Demo):
    demo.as_("coord1")
    p = paths(demo, "starting")
    change = demo.get(f"/changes/{case(demo, 'starting')['change_id']}")
    body = "Zażółć <b>&amp;</b> **bold** =1+1 " + "Averylongunbrokenword" * 30 + "\n\n" + "Plain sentence. " * 400
    row = next(c for c in demo.get(f"/changes/{change['id']}/communications") if c["audience"] == "workers")
    r = demo.request(
        "PUT", f"/changes/{change['id']}/communications/workers",
        json={"expected_version": row["version"], "subject": "A < B", "body": body},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    for text in (
        word_text(fetch(demo, p["program"], format="docx")),
        pdf_text(fetch(demo, p["program"], format="pdf")),
    ):
        has(text, "Zażółć <b>&amp;</b> bold =1+1", "A < B")
        assert text.count("Plainsentence.") == 400


def test_exports_are_limited_and_audited(demo: Demo, settings, monkeypatch):
    monkeypatch.setattr(settings, "demo_max_exports_per_hour", 2)
    fetch(demo, "/templates/meeting-minutes", format="pdf")
    fetch(demo, "/templates/meeting-minutes", format="pdf")
    assert demo.request("GET", "/templates/meeting-minutes").status_code == 429
    events = demo.get("/audit", action="export", page_size=100)
    assert events["total"] == 2


def test_office_files_hold_no_personal_metadata(demo: Demo):
    demo.as_("coord1")
    p = paths(demo, "starting")
    for path, fmt in ((p["program"], "docx"), (p["briefing"], "pptx")):
        z = zipfile.ZipFile(io.BytesIO(fetch(demo, path, format=fmt)))
        core = z.read("docProps/core.xml").decode()
        assert "SafetyPulse demo" in core and "python-" not in core and "Steve Canny" not in core


def test_markdown_and_clipping_helpers():
    blocks = from_markdown("# Title\n\nOne\ntwo\n\n1. a\n2. b\n\n- c\n\n> note")
    assert [type(b).__name__ for b in blocks] == ["Para", "Bullets", "Bullets", "Para"]
    assert blocks[0].text == "One two" and blocks[1].numbered and not blocks[2].numbered
    assert clip("word " * 50, 40, "CHG-1").endswith("(full text in CHG-1)") and clip("short", 40, "X") == "short"


def test_workbook_charts_have_their_own_text(demo: Demo):
    z = zipfile.ZipFile(io.BytesIO(demo.request("GET", "/exports/management-workbook").content))
    drawings = [z.read(n).decode() for n in sorted(z.namelist()) if n.startswith("xl/drawings/drawing")]
    texts = [re.search(r'cNvPr id="\d+" name="[^"]*" descr="([^"]+)"', d)[1] for d in drawings]
    assert len(texts) == 2 and "completeness" in texts[0] and "exception flag" in texts[1]


def test_exports_never_load_image_math(demo: Demo):
    """CI leaves out CVE-2026-137940 (no fixed release) because this Pillow module is never used. Keep that true."""
    demo.as_("coord1")
    p = paths(demo, "starting")
    for path, fmt in ((p["program"], "docx"), (p["program"], "pdf"), (p["briefing"], "pptx"), (p["briefing"], "pdf")):
        fetch(demo, path, format=fmt)
    demo.request("GET", "/exports/management-workbook")
    assert "PIL.ImageMath" not in sys.modules
