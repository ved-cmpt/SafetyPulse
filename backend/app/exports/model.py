"""Content model shared by the Word, PDF and PowerPoint files.

``content.py`` fills these classes from saved records. The renderers only lay them out, so two formats of the
same document cannot disagree."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal


@dataclass
class Heading:
    text: str
    level: int = 1


@dataclass
class Para:
    text: str
    style: Literal["body", "note", "quote", "key"] = "body"


@dataclass
class Bullets:
    items: list[str]
    numbered: bool = False


@dataclass
class Grid:
    """A table. Without headers the first column holds labels."""

    rows: list[list[str]]
    headers: list[str] = field(default_factory=list)
    widths: Sequence[float] = ()
    summary: str = ""  # read out by assistive technology
    tall: bool = False  # leaves room to write in blank forms


@dataclass
class PageBreak:
    pass


Block = Heading | Para | Bullets | Grid | PageBreak


@dataclass
class DocumentModel:
    title: str
    subtitle: str
    code: str  # record reference shown in the footer
    status: str  # draft or final state shown in the header
    generated_at: datetime
    blocks: list[Block]
    subject: str = ""


@dataclass
class Bars:
    title: str
    categories: list[str]
    values: list[float]
    description: str


@dataclass
class Slide:
    title: str
    lead: str
    grid: Grid
    notes: str
    chart: Bars | None = None
    source: str = ""


@dataclass
class DeckModel:
    title: str
    code: str
    status: str
    generated_at: datetime
    slides: list[Slide]
    subject: str = ""


CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def clean(text: object) -> str:
    """Drop characters that XML does not allow. Everything else is kept as typed."""
    return CONTROL.sub("", str(text))


def runs(text: str) -> list[tuple[str, bool]]:
    """Split ``**bold**`` markup into (text, bold) pieces."""
    parts = re.split(r"\*\*(.+?)\*\*", clean(text))
    return [(p, i % 2 == 1) for i, p in enumerate(parts) if p]


def from_markdown(body: str, *, level: int = 2) -> list[Block]:
    """Blocks for the headings, lists, quotes and paragraphs used in procedures and minutes. The document title
    line is left out because the file already shows it."""
    out: list[Block] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            out.append(Para(" ".join(paragraph)))
            paragraph.clear()

    for raw in body.splitlines():
        line = raw.strip()
        head = re.match(r"(#{1,6})\s+(.*)", line)
        item = re.match(r"([-*]|\d+[.)])\s+(.*)", line)
        if not line:
            flush()
        elif head:
            flush()
            if len(head[1]) > 1:
                out.append(Heading(head[2], level + len(head[1]) - 2))
        elif item:
            flush()
            numbered = item[1][0].isdigit()
            last = out[-1] if out else None
            if isinstance(last, Bullets) and last.numbered == numbered:
                last.items.append(item[2])
            else:
                out.append(Bullets([item[2]], numbered))
        elif line.startswith(">"):
            flush()
            out.append(Para(line.lstrip("> "), "note"))
        else:
            paragraph.append(line)
    flush()
    return out


def sections(body: str) -> dict[str, str]:
    """Section heading to plain text, used to put two revisions side by side."""
    out: dict[str, list[str]] = {}
    name = ""
    for raw in body.splitlines():
        line = raw.strip()
        if line.startswith("## "):
            name = re.sub(r"^\d+\.\s*", "", line[3:])
            out[name] = []
        elif name and line:
            out[name].append(re.sub(r"^[-*]\s+", "", line))
    return {k: "\n".join(v) for k, v in out.items()}


def clip(text: str, limit: int, code: str) -> str:
    """Shorten text for a slide and say where the full wording is."""
    text = " ".join(clean(text).split())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",;:.") + f"… (full text in {code})"
