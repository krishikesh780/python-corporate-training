"""Build interview_prep/Python_Interview_Book.pdf from interview_prep/book/*.txt.

Usage (from repo root, venv active):
    pip install -r requirements-book.txt
    python tools/build_book_pdf.py
    python tools/build_book_pdf.py --check

Source format (deliberately tiny so chapter files stay readable):
    # Title          chapter  -> new page + index entry
    ## Title         section  -> index entry
    ### Title        sub-heading
    - text           bullet
      - text         sub-bullet
    ```...```        code block
    > LABEL: text    callout box (SAY THIS / TRAP / INTERVIEW POINT / EXPERIENCE POINT)
    | a | b |        table, first row = header
    anything else    paragraph
"""

from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    BaseDocTemplate,
    CondPageBreak,
    Flowable,
    Frame,
    HRFlowable,
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Preformatted,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parent.parent
BOOK_DIR = ROOT / "interview_prep" / "book"
OUT_PDF = ROOT / "interview_prep" / "Python_Interview_Book.pdf"

BOOK_TITLE = "The Python Interview Book"
BOOK_SUBTITLE = "Corporate Training se Interview tak - Hinglish Preparation Guide"
BOOK_TAGLINE = "Concepts | Code | Interview Points | Experience | 7 Week Plan"

# ---------------------------------------------------------------------------
# text helpers
# ---------------------------------------------------------------------------

_PUNCT = {
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2013": "-",
    "\u2014": "-",
    "\u2026": "...",
    "\u00b7": "-",
    "\u20b9": "Rs ",
    "\u2192": "->",
    "\u2264": "<=",
    "\u2265": ">=",
    "\u00a0": " ",
}


def ascii_safe(text: str) -> str:
    """Helvetica/WinAnsi sirf latin-1 dikhata hai - baaki ko ASCII kar do."""
    for bad, good in _PUNCT.items():
        text = text.replace(bad, good)
    return text.encode("latin-1", "replace").decode("latin-1")


def inline(text: str) -> str:
    """Paragraph markup ke liye escape + `code` span."""
    text = ascii_safe(text).replace("&", "&amp;")
    text = text.replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"`([^`]+)`", r'<font name="Courier" size="8.6">\1</font>', text)


CODE_FONT_SIZE = 8.4


def _code_width_limit() -> int:
    """Courier monospace hai - ek character ki width se limit nikaal lo."""
    avail = CONTENT_WIDTH - 18  # table padding
    char_w = stringWidth("M", "Courier", CODE_FONT_SIZE)
    return max(40, int(avail / char_w) - 2)


def wrap_code_lines(lines: list[str], width: int | None = None) -> list[str]:
    limit = width or _code_width_limit()
    out: list[str] = []
    for raw in lines:
        line = ascii_safe(raw.rstrip()).expandtabs(4)
        while len(line) > limit:
            out.append(line[:limit])
            line = "    " + line[limit:]
        out.append(line)
    return out


# ---------------------------------------------------------------------------
# parsing
# ---------------------------------------------------------------------------

_TABLE_SEP = re.compile(r"^\|[\s:\-|]+\|$")


def parse_file(path: Path) -> list[tuple[str, object]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    blocks: list[tuple[str, object]] = []
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()

        if stripped.startswith("```"):
            i += 1
            code: list[str] = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1  # closing fence
            if code:
                blocks.append(("code", code))
            continue

        if not stripped:
            i += 1
            continue

        if stripped.startswith("### "):
            blocks.append(("h3", stripped[4:].strip()))
            i += 1
        elif stripped.startswith("## "):
            blocks.append(("h2", stripped[3:].strip()))
            i += 1
        elif stripped.startswith("# "):
            blocks.append(("h1", stripped[2:].strip()))
            i += 1
        elif stripped.startswith("|"):
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                row = lines[i].strip()
                i += 1
                if _TABLE_SEP.match(row):
                    continue
                rows.append([c.strip() for c in row.strip("|").split("|")])
            if rows:
                blocks.append(("table", rows))
            continue
        elif stripped.startswith("> "):
            blocks.append(("callout", stripped[2:].strip()))
            i += 1
        elif line.startswith("  - "):
            blocks.append(("subbullet", line[4:].strip()))
            i += 1
        elif stripped.startswith("- "):
            blocks.append(("bullet", stripped[2:].strip()))
            i += 1
        else:
            blocks.append(("para", stripped))
            i += 1
    return blocks


def book_files() -> list[Path]:
    def key(p: Path) -> tuple[int, str]:
        if p.name.startswith("00_"):
            return (0, p.name)
        if p.name.startswith("appendix"):
            return (2, p.name)
        return (1, p.name)

    return sorted(BOOK_DIR.glob("*.txt"), key=key)


# ---------------------------------------------------------------------------
# styles
# ---------------------------------------------------------------------------

INK = colors.HexColor("#14181d")
BODY_INK = colors.HexColor("#23282e")
MUTED = colors.HexColor("#6b7280")
ACCENT = colors.HexColor("#0f4c81")
ACCENT_SOFT = colors.HexColor("#e8eff7")
CODE_BG = colors.HexColor("#f5f6f8")
CODE_LINE = colors.HexColor("#d5d9df")

LABELS = {
    "SAY THIS": ("#2e7d32", "#e9f6ea"),
    "TRAP": ("#c62828", "#fdecea"),
    "INTERVIEW POINT": ("#0f4c81", "#e8eff7"),
    "EXPERIENCE POINT": ("#6a1b9a", "#f3e9f8"),
    "NOTE": ("#455a64", "#eceff1"),
}


def make_styles() -> dict[str, ParagraphStyle]:
    body = dict(fontName="Helvetica", fontSize=10.4, leading=14.8, textColor=BODY_INK)
    return {
        "body": ParagraphStyle("Body", alignment=TA_JUSTIFY, spaceAfter=4.8, **body),
        "bullet": ParagraphStyle(
            "Bullet", alignment=TA_LEFT, leftIndent=15, bulletIndent=3,
            spaceAfter=2.6, **body,
        ),
        "subbullet": ParagraphStyle(
            "SubBullet", alignment=TA_LEFT, leftIndent=29, bulletIndent=16,
            fontSize=9.9, leading=14.2, spaceAfter=2.4,
            textColor=colors.HexColor("#3a4048"), fontName="Helvetica",
        ),
        "h1": ParagraphStyle(
            "H1", fontName="Helvetica-Bold", fontSize=24, leading=27,
            textColor=INK, spaceBefore=0, spaceAfter=3,
        ),
        "h1num": ParagraphStyle(
            "H1Num", fontName="Helvetica-Bold", fontSize=9.2, leading=11,
            textColor=ACCENT, spaceAfter=5,
        ),
        "h1kicker": ParagraphStyle(
            "H1Kicker", fontName="Helvetica", fontSize=10, leading=12,
            textColor=MUTED, spaceAfter=4,
        ),
        "h2": ParagraphStyle(
            "H2", fontName="Helvetica-Bold", fontSize=12.6, leading=15.5,
            textColor=ACCENT, spaceBefore=14, spaceAfter=5, keepWithNext=1,
        ),
        "h3": ParagraphStyle(
            "H3", fontName="Helvetica-Bold", fontSize=10.5, leading=13.5,
            textColor=INK, spaceBefore=9, spaceAfter=3, keepWithNext=1,
        ),
        "code": ParagraphStyle(
            "Code", fontName="Courier", fontSize=CODE_FONT_SIZE, leading=10.9,
            textColor=colors.HexColor("#101418"),
        ),
        "callout": ParagraphStyle(
            "Callout", fontName="Helvetica", fontSize=9.7, leading=13.9,
            textColor=BODY_INK, alignment=TA_LEFT,
        ),
        "label": ParagraphStyle(
            "Label", fontName="Helvetica-Bold", fontSize=7.4, leading=9,
            textColor=colors.white, alignment=TA_LEFT,
        ),
        "cell": ParagraphStyle(
            "Cell", fontName="Helvetica", fontSize=8.9, leading=11.8, textColor=BODY_INK
        ),
        "cellhead": ParagraphStyle(
            "CellHead", fontName="Helvetica-Bold", fontSize=8.9, leading=11.8,
            textColor=INK,
        ),
        "toc_title": ParagraphStyle(
            "TOCTitle", fontName="Helvetica-Bold", fontSize=24, leading=28,
            textColor=INK, spaceAfter=4,
        ),
        "toc_sub": ParagraphStyle(
            "TOCSub", fontName="Helvetica", fontSize=9.4, leading=12,
            textColor=MUTED, spaceAfter=16,
        ),
        "toc0": ParagraphStyle(
            "TOC0", fontName="Helvetica-Bold", fontSize=9.9, leading=13.2,
            textColor=INK,
        ),
        "toc1": ParagraphStyle(
            "TOC1", fontName="Helvetica", fontSize=8.8, leading=11.9,
            leftIndent=16, textColor=colors.HexColor("#4b5563"),
        ),
        "toc_page0": ParagraphStyle(
            "TOCPage0", fontName="Helvetica-Bold", fontSize=9.7, leading=13.2,
            alignment=2, textColor=INK,
        ),
        "toc_page1": ParagraphStyle(
            "TOCPage1", fontName="Helvetica", fontSize=8.8, leading=11.9,
            alignment=2, textColor=colors.HexColor("#4b5563"),
        ),
        "cover_title": ParagraphStyle(
            "CoverTitle", fontName="Helvetica-Bold", fontSize=36, leading=42,
            alignment=TA_CENTER, textColor=INK,
        ),
        "cover_sub": ParagraphStyle(
            "CoverSub", fontName="Helvetica", fontSize=13.5, leading=19,
            alignment=TA_CENTER, textColor=colors.HexColor("#374151"),
        ),
        "cover_small": ParagraphStyle(
            "CoverSmall", fontName="Helvetica", fontSize=9.6, leading=14.5,
            alignment=TA_CENTER, textColor=MUTED,
        ),
    }


# ---------------------------------------------------------------------------
# flowables
# ---------------------------------------------------------------------------

CONTENT_WIDTH = A4[0] - 4 * cm


def render_block(kind: str, payload, styles: dict) -> list:
    """Ek source block -> flowables (h1 alag se handle hota hai)."""
    if kind == "h2":
        return [
            CondPageBreak(70),
            Paragraph(inline(str(payload)), styles["h2"]),
        ]
    if kind == "h3":
        return [Paragraph(inline(str(payload)), styles["h3"])]
    if kind == "para":
        return [Paragraph(inline(str(payload)), styles["body"])]
    if kind == "bullet":
        return [
            Paragraph(inline(str(payload)), styles["bullet"], bulletText="\u2022")
        ]
    if kind == "subbullet":
        return [
            Paragraph(inline(str(payload)), styles["subbullet"], bulletText="-")
        ]
    if kind == "code":
        return [Spacer(1, 3), *code_block(payload, styles), Spacer(1, 8)]
    if kind == "callout":
        return [Spacer(1, 4), KeepTogether([callout(str(payload), styles)]), Spacer(1, 8)]
    if kind == "table":
        return [Spacer(1, 4), data_table(payload, styles), Spacer(1, 8)]
    return []


class ChapterRule(Flowable):
    """Chapter opener: number kicker, title, accent rule."""

    def __init__(self, number: str, title: str, styles: dict):
        super().__init__()
        self.number = number
        self.styles = styles
        self.para_num = Paragraph(number, styles["h1num"])
        self.para_title = Paragraph(inline(title), styles["h1"])

    def wrap(self, avail_width, avail_height):
        self.width = avail_width
        _, h_num = self.para_num.wrap(avail_width, avail_height)
        _, h_title = self.para_title.wrap(avail_width, avail_height)
        self.height = h_num + h_title + 16
        return self.width, self.height

    def draw(self):
        canv = self.canv
        y = self.height
        y -= self.para_num.height
        self.para_num.drawOn(canv, 0, y)
        y -= self.para_title.height + 4
        self.para_title.drawOn(canv, 0, y)
        canv.setFillColor(ACCENT)
        canv.rect(0, 2, 54, 2.6, stroke=0, fill=1)
        canv.setFillColor(colors.HexColor("#d5dae1"))
        canv.rect(54, 2, self.width - 54, 1.2, stroke=0, fill=1)


def _code_table(chunk: list[str], styles: dict) -> Table:
    text = "\n".join(chunk) if chunk else " "
    tbl = Table([[Preformatted(text, styles["code"])]], colWidths=[CONTENT_WIDTH])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), CODE_BG),
                ("LINEBEFORE", (0, 0), (0, -1), 2.2, colors.HexColor("#c3ccd6")),
                ("BOX", (0, 0), (-1, -1), 0.4, CODE_LINE),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return tbl


def code_block(lines: list[str], styles: dict) -> list:
    wrapped = wrap_code_lines(lines)
    chunk, out = [], []
    for line in wrapped:
        chunk.append(line)
        if len(chunk) >= 28:
            out.append(_code_table(chunk, styles))
            chunk = []
    if chunk:
        out.append(_code_table(chunk, styles))
    return out


def split_label(text: str) -> tuple[str, str]:
    for label in LABELS:
        if text.upper().startswith(label):
            rest = text[len(label):].lstrip()
            rest = rest.lstrip(":-").strip()
            return label, rest
    return "NOTE", text


def callout(text: str, styles: dict) -> Table:
    label, body = split_label(text)
    ink_hex, bg_hex = LABELS[label]
    ink = colors.HexColor(ink_hex)

    chip = Table(
        [[Paragraph(label, styles["label"])]],
        colWidths=[stringWidth(label, "Helvetica-Bold", 7.4) + 16],
    )
    chip.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), ink),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.4),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )

    inner = Table(
        [[chip, "", Paragraph(inline(body), styles["callout"])]],
        colWidths=[chip._argW[0], 0.18 * cm, CONTENT_WIDTH - chip._argW[0] - 0.18 * cm - 20],
    )
    inner.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )

    box = Table([[inner]], colWidths=[CONTENT_WIDTH])
    box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(bg_hex)),
                ("LINEBEFORE", (0, 0), (0, -1), 2.6, ink),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    return box


def data_table(rows: list[list[str]], styles: dict) -> Table:
    ncols = max(len(r) for r in rows)
    norm = [r + [""] * (ncols - len(r)) for r in rows]

    if ncols <= 2:
        widths = [0.34, 0.66]
    elif ncols == 3:
        widths = [0.26, 0.36, 0.38]
    else:
        widths = [1.0 / ncols] * ncols
    col_widths = [CONTENT_WIDTH * w for w in widths]

    data = []
    for idx, row in enumerate(norm):
        style = styles["cellhead"] if idx == 0 else styles["cell"]
        data.append([Paragraph(inline(c), style) for c in row])

    tbl = Table(data, colWidths=col_widths, repeatRows=1, hAlign="LEFT")
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), ACCENT_SOFT),
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor("#b9c7d6")),
                ("INNERGRID", (0, 1), (-1, -1), 0.35, colors.HexColor("#dfe4ea")),
                ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d0d8")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4.4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4.4),
            ]
        )
    )
    return tbl


# ---------------------------------------------------------------------------
# document
# ---------------------------------------------------------------------------


class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._footer(total)
            super().showPage()
        super().save()

    def _footer(self, total: int) -> None:
        if self._pageNumber == 1:
            return
        self.setFont("Helvetica", 8)
        self.setFillColor(MUTED)
        self.drawCentredString(A4[0] / 2, 1.3 * cm, f"{self._pageNumber} / {total}")
        self.setFillColor(INK)


class BookDoc(BaseDocTemplate):
    def __init__(self, filename: str, **kwargs):
        super().__init__(filename, **kwargs)
        self._chapter = ""
        self.toc_entries: list[tuple[int, str, int]] = []

    def afterFlowable(self, flowable):
        if isinstance(flowable, KeepTogether):
            for inner in getattr(flowable, "_content", []):
                self.afterFlowable(inner)
            return
        if isinstance(flowable, ChapterRule):
            self._chapter = flowable.para_title.getPlainText()
            entry = (
                self._chapter
                if flowable.number.startswith("START")
                else f"{flowable.number}  {self._chapter}"
            )
            self.toc_entries.append((0, entry, self.page))
            return
        if not isinstance(flowable, Paragraph):
            return
        if flowable.style.name == "H2":
            self.toc_entries.append((1, flowable.getPlainText(), self.page))
        elif flowable.style.name == "TOCTitle":
            self._chapter = "Contents"

    def header(self, canv, doc=None):
        if canv.getPageNumber() == 1:
            return
        canv.saveState()
        canv.setFont("Helvetica", 7.8)
        canv.setFillColor(MUTED)
        label = self._chapter
        if len(label) > 80:
            label = label[:78] + "..."
        canv.drawString(2 * cm, A4[1] - 1.42 * cm, label)
        canv.drawRightString(A4[0] - 2 * cm, A4[1] - 1.42 * cm, BOOK_TITLE)
        canv.setStrokeColor(colors.HexColor("#dde2e8"))
        canv.setLineWidth(0.5)
        canv.line(2 * cm, A4[1] - 1.66 * cm, A4[0] - 2 * cm, A4[1] - 1.66 * cm)
        canv.restoreState()


def toc_flowables(entries: list[tuple[int, str, int]], styles: dict) -> list:
    if not entries:
        return [Spacer(1, 1)]

    rows: list[list] = []
    cmds: list[tuple] = []
    for idx, (level, text, page) in enumerate(entries):
        title_style = styles["toc0"] if level == 0 else styles["toc1"]
        page_style = styles["toc_page0"] if level == 0 else styles["toc_page1"]
        rows.append(
            [Paragraph(inline(text), title_style), Paragraph(str(page), page_style)]
        )
        if level == 0:
            if idx:
                cmds.append(("TOPPADDING", (0, idx), (-1, idx), 10))
            cmds.append(("BOTTOMPADDING", (0, idx), (-1, idx), 3))
            cmds.append(
                ("LINEBELOW", (0, idx), (-1, idx), 0.5, colors.HexColor("#dbe0e6"))
            )
        else:
            cmds.append(("TOPPADDING", (0, idx), (-1, idx), 1.2))
            cmds.append(("BOTTOMPADDING", (0, idx), (-1, idx), 1.2))

    tbl = Table(rows, colWidths=[CONTENT_WIDTH - 1.5 * cm, 1.5 * cm])
    tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
            + cmds
        )
    )
    return [tbl]


def chapter_kicker(title: str) -> str:
    """'Chapter 4 - Strings, Regex' ke liye number nikaal lo."""
    m = re.match(r"^(Chapter\s+(\d+)|Appendix\s+([A-Z]))\b", title, re.I)
    if not m:
        return "START HERE"
    if m.group(2):
        return f"CHAPTER {m.group(2)}"
    return f"APPENDIX {m.group(3)}"


def chapter_body(title: str) -> str:
    """Kicker label ke baad ka actual title (number hata ke)."""
    return re.sub(
        r"^(Chapter\s+\d+\s*[-\u2013]\s*|Appendix\s+[A-Z]\s*[-\u2013]\s*)",
        "",
        title,
        flags=re.I,
    ).strip()


def trim_trailing_space(story: list) -> None:
    """Chapter break se pehle trailing spacers hatao, warna blank page banta hai."""
    while story and isinstance(story[-1], Spacer):
        story.pop()


def build_story(styles: dict, entries: list[tuple[int, str, int]]) -> list:
    story: list = []

    # ---- cover
    story.append(Spacer(1, 4.6 * cm))
    story.append(Paragraph(inline(BOOK_TITLE), styles["cover_title"]))
    story.append(Spacer(1, 0.42 * cm))
    story.append(
        HRFlowable(width="46%", thickness=2.4, color=ACCENT, hAlign="CENTER", spaceAfter=18)
    )
    story.append(Paragraph(inline(BOOK_SUBTITLE), styles["cover_sub"]))
    story.append(Spacer(1, 0.55 * cm))
    story.append(Paragraph(inline(BOOK_TAGLINE), styles["cover_small"]))
    story.append(Spacer(1, 4.6 * cm))
    story.append(
        Paragraph(
            inline(
                "Compiled from: week1-week6 training code, quick_revision drills, "
                "Google Colab notebooks, exercises and interview_prep notes."
            ),
            styles["cover_small"],
        )
    )
    story.append(Spacer(1, 0.3 * cm))
    story.append(
        Paragraph(
            inline(
                f"{date.today().strftime('%B %Y')}  |  "
                "github.com/krishikesh780/python-corporate-training"
            ),
            styles["cover_small"],
        )
    )

    # ---- contents
    story.append(NextPageTemplate("body"))
    story.append(PageBreak())
    story.append(Paragraph("Contents", styles["toc_title"]))
    story.append(
        Paragraph(
            "Chapters, sections aur page numbers - index se seedha topic kholo.",
            styles["toc_sub"],
        )
    )
    story.extend(toc_flowables(entries, styles))

    # ---- body
    for path in book_files():
        blocks = parse_file(path)
        rendered = [render_block(k, p, styles) for k, p in blocks]
        i = 0
        while i < len(rendered):
            kind = blocks[i][0]
            if kind == "h1":
                title = str(blocks[i][1])
                trim_trailing_space(story)
                story.append(PageBreak())
                story.append(
                    ChapterRule(chapter_kicker(title), chapter_body(title), styles)
                )
                i += 1
                continue
            group = rendered[i]
            if kind == "h2" and i + 1 < len(rendered):
                try:
                    h = sum(f.wrap(CONTENT_WIDTH, 1e6)[1] for f in rendered[i + 1])
                except Exception:
                    h = 1e6
                head = [f for f in group if not isinstance(f, CondPageBreak)]
                if h <= 700:
                    group = [KeepTogether(head + list(rendered[i + 1]))]
                    i += 1
                else:
                    story.append(CondPageBreak(94))
                    group = head
            story.extend(group)
            i += 1

    return story


def run_build(entries: list[tuple[int, str, int]], out_path: Path) -> list[tuple[int, str, int]]:
    styles = make_styles()
    doc = BookDoc(
        str(out_path),
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2.3 * cm,
        bottomMargin=1.95 * cm,
        title=BOOK_TITLE,
        author="Python Corporate Training",
        subject="Interview preparation (Hinglish)",
        creator="tools/build_book_pdf.py",
    )

    frame = Frame(
        doc.leftMargin, doc.bottomMargin, doc.width, doc.height,
        id="body", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
    )
    doc.addPageTemplates(
        [
            PageTemplate(id="cover", frames=[frame]),
            PageTemplate(id="body", frames=[frame], onPageEnd=doc.header),
        ]
    )

    doc.build(build_story(styles, entries), canvasmaker=NumberedCanvas)
    return doc.toc_entries


def check_sources() -> int:
    files = book_files()
    if not files:
        print(f"No source files found in {BOOK_DIR}")
        return 1
    total_blocks = 0
    labels: dict[str, int] = {}
    for path in files:
        blocks = parse_file(path)
        total_blocks += len(blocks)
        kinds: dict[str, int] = {}
        for kind, payload in blocks:
            kinds[kind] = kinds.get(kind, 0) + 1
            if kind == "callout":
                label, _ = split_label(str(payload))
                labels[label] = labels.get(label, 0) + 1
        print(
            f"{path.name:38s} blocks={len(blocks):4d} "
            f"h1={kinds.get('h1', 0)} h2={kinds.get('h2', 0)} "
            f"code={kinds.get('code', 0)} table={kinds.get('table', 0)} "
            f"box={kinds.get('callout', 0)}"
        )
    print(f"\n{len(files)} files, {total_blocks} blocks")
    print("boxes:", ", ".join(f"{k}={v}" for k, v in sorted(labels.items())))
    return 0


def main(argv: list[str]) -> int:
    if "--check" in argv:
        return check_sources()

    if not BOOK_DIR.exists():
        print(f"Missing source folder: {BOOK_DIR}")
        return 1

    tmp = OUT_PDF.with_suffix(".tmp.pdf")
    entries: list[tuple[int, str, int]] = []
    for _ in range(4):
        fresh = run_build(entries, tmp)
        if fresh == entries:
            break
        entries = fresh

    run_build(entries, OUT_PDF)
    if tmp.exists():
        tmp.unlink()

    print(f"Built {OUT_PDF.relative_to(ROOT)} - {len(entries)} index entries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
