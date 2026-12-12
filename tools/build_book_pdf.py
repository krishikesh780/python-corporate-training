"""Build interview_prep/Python_Interview_Book.pdf from interview_prep/book/*.txt.

Usage (from repo root, venv active):
    pip install -r requirements-book.txt
    python tools/build_book_pdf.py
    python tools/build_book_pdf.py --check

Source format (kept deliberately tiny so files stay readable):
    # Title          chapter  -> new page + index entry
    ## Title         section  -> index entry
    ### Title        sub-heading
    - text           bullet
      - text         sub-bullet
    ```...```        code block
    > text           callout (SAY THIS / TRAP get their own colour)
    | a | b |        table, first row = header, |---|---| separator optional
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
    Frame,
    HRFlowable,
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
BOOK_TAGLINE = "Concepts | Code | Q&A | Project Stories | 7 Week Plan"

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
    return re.sub(r"`([^`]+)`", r'<font name="Courier" size="8.5">\1</font>', text)


CODE_FONT_SIZE = 8.2


def _code_width_limit() -> int:
    """Courier monospace hai - ek character ki width se limit nikaal lo."""
    avail = CONTENT_WIDTH - 18  # table padding
    char_w = stringWidth("M", "Courier", CODE_FONT_SIZE)
    return max(40, int(avail / char_w) - 2)


def wrap_code_lines(lines: list[str], width: int | None = None) -> list[str]:
    limit = width or _code_width_limit()
    out: list[str] = []
    for raw in lines:
        line = ascii_safe(raw.rstrip())
        line = line.expandtabs(4)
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
                cells = [c.strip() for c in row.strip("|").split("|")]
                rows.append(cells)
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

INK = colors.HexColor("#1a1a1a")
MUTED = colors.HexColor("#666666")
ACCENT = colors.HexColor("#1f4e79")
CODE_BG = colors.HexColor("#f4f5f7")
CODE_LINE = colors.HexColor("#d8dbe0")
SAY_BG = colors.HexColor("#e8f5e9")
SAY_LINE = colors.HexColor("#2e7d32")
TRAP_BG = colors.HexColor("#fdecea")
TRAP_LINE = colors.HexColor("#c62828")
NOTE_BG = colors.HexColor("#eef3f8")
NOTE_LINE = colors.HexColor("#1f4e79")


def make_styles() -> dict[str, ParagraphStyle]:
    base = dict(fontName="Helvetica", fontSize=10.4, leading=15.4, textColor=INK)
    return {
        "body": ParagraphStyle("Body", alignment=TA_JUSTIFY, spaceAfter=5.5, **base),
        "bullet": ParagraphStyle(
            "Bullet",
            alignment=TA_LEFT,
            leftIndent=14,
            bulletIndent=3,
            spaceAfter=3,
            **base,
        ),
        "subbullet": ParagraphStyle(
            "SubBullet",
            alignment=TA_LEFT,
            leftIndent=28,
            bulletIndent=16,
            fontSize=9.9,
            leading=14.2,
            spaceAfter=2.4,
            textColor=colors.HexColor("#333333"),
            fontName="Helvetica",
        ),
        "h1": ParagraphStyle(
            "H1",
            fontName="Helvetica-Bold",
            fontSize=19,
            leading=23,
            textColor=ACCENT,
            spaceBefore=0,
            spaceAfter=2,
        ),
        "h2": ParagraphStyle(
            "H2",
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=16.5,
            textColor=INK,
            spaceBefore=14,
            spaceAfter=5,
        ),
        "h3": ParagraphStyle(
            "H3",
            fontName="Helvetica-Bold",
            fontSize=10.6,
            leading=13.8,
            textColor=colors.HexColor("#333333"),
            spaceBefore=10,
            spaceAfter=3,
        ),
        "code": ParagraphStyle(
            "Code",
            fontName="Courier",
            fontSize=8.2,
            leading=10.5,
            textColor=colors.HexColor("#111111"),
        ),
        "callout": ParagraphStyle(
            "Callout",
            fontName="Helvetica",
            fontSize=9.6,
            leading=13.6,
            textColor=INK,
            alignment=TA_LEFT,
        ),
        "cell": ParagraphStyle(
            "Cell", fontName="Helvetica", fontSize=8.8, leading=11.6, textColor=INK
        ),
        "cellhead": ParagraphStyle(
            "CellHead",
            fontName="Helvetica-Bold",
            fontSize=8.8,
            leading=11.6,
            textColor=colors.HexColor("#1a1a1a"),
        ),
        "toc_title": ParagraphStyle(
            "TOCTitle",
            fontName="Helvetica-Bold",
            fontSize=22,
            leading=26,
            textColor=ACCENT,
            spaceAfter=18,
        ),
        "toc0": ParagraphStyle(
            "TOC0",
            fontName="Helvetica-Bold",
            fontSize=10.6,
            leading=15,
            textColor=INK,
        ),
        "toc1": ParagraphStyle(
            "TOC1",
            fontName="Helvetica",
            fontSize=9.4,
            leading=13.4,
            leftIndent=16,
            textColor=colors.HexColor("#444444"),
        ),
        "toc_page0": ParagraphStyle(
            "TOCPage0",
            fontName="Helvetica-Bold",
            fontSize=10.4,
            leading=15,
            alignment=2,
            textColor=INK,
        ),
        "toc_page1": ParagraphStyle(
            "TOCPage1",
            fontName="Helvetica",
            fontSize=9.4,
            leading=13.4,
            alignment=2,
            textColor=colors.HexColor("#444444"),
        ),
        "cover_title": ParagraphStyle(
            "CoverTitle",
            fontName="Helvetica-Bold",
            fontSize=34,
            leading=40,
            alignment=TA_CENTER,
            textColor=ACCENT,
        ),
        "cover_sub": ParagraphStyle(
            "CoverSub",
            fontName="Helvetica",
            fontSize=13.5,
            leading=19,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#333333"),
        ),
        "cover_small": ParagraphStyle(
            "CoverSmall",
            fontName="Helvetica",
            fontSize=10,
            leading=15,
            alignment=TA_CENTER,
            textColor=MUTED,
        ),
    }


# ---------------------------------------------------------------------------
# flowable helpers
# ---------------------------------------------------------------------------

CONTENT_WIDTH = A4[0] - 4 * cm


def code_block(lines: list[str], styles: dict) -> list:
    wrapped = wrap_code_lines(lines)
    chunk, out = [], []
    for line in wrapped:
        chunk.append(line)
        if len(chunk) >= 26:
            out.append(_code_table(chunk, styles))
            chunk = []
    if chunk:
        out.append(_code_table(chunk, styles))
    return out


def _code_table(chunk: list[str], styles: dict) -> Table:
    text = "\n".join(chunk) if chunk else " "
    tbl = Table([[Preformatted(text, styles["code"])]], colWidths=[CONTENT_WIDTH])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), CODE_BG),
                ("BOX", (0, 0), (-1, -1), 0.5, CODE_LINE),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return tbl


def callout(text: str, styles: dict) -> Table:
    upper = text.upper()
    if upper.startswith("SAY THIS"):
        bg, line = SAY_BG, SAY_LINE
    elif upper.startswith("TRAP"):
        bg, line = TRAP_BG, TRAP_LINE
    else:
        bg, line = NOTE_BG, NOTE_LINE

    para = Paragraph(inline(text), styles["callout"])
    tbl = Table([[para]], colWidths=[CONTENT_WIDTH])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), bg),
                ("LINEBEFORE", (0, 0), (0, -1), 2.4, line),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return tbl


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
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9edf2")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9cfd6")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return tbl


# ---------------------------------------------------------------------------
# document template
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
        self.drawCentredString(A4[0] / 2, 1.25 * cm, f"Page {self._pageNumber} of {total}")
        self.setFillColor(INK)


class BookDoc(BaseDocTemplate):
    def __init__(self, filename: str, **kwargs):
        super().__init__(filename, **kwargs)
        self._chapter = ""
        self.toc_entries: list[tuple[int, str, int]] = []

    def afterFlowable(self, flowable):
        if not isinstance(flowable, Paragraph):
            return
        name = flowable.style.name
        if name == "H1":
            self._chapter = flowable.getPlainText()
            self.toc_entries.append((0, self._chapter, self.page))
        elif name == "H2":
            self.toc_entries.append((1, flowable.getPlainText(), self.page))
        elif name == "TOCTitle":
            self._chapter = "Contents"

    def header(self, canv, doc=None):
        if canv.getPageNumber() == 1:
            return
        canv.saveState()
        canv.setFont("Helvetica", 8)
        canv.setFillColor(MUTED)
        label = self._chapter
        if len(label) > 78:
            label = label[:76] + "..."
        canv.drawString(2 * cm, A4[1] - 1.45 * cm, label)
        canv.drawRightString(A4[0] - 2 * cm, A4[1] - 1.45 * cm, BOOK_TITLE)
        canv.setStrokeColor(colors.HexColor("#d0d4d9"))
        canv.setLineWidth(0.5)
        canv.line(2 * cm, A4[1] - 1.7 * cm, A4[0] - 2 * cm, A4[1] - 1.7 * cm)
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
            [
                Paragraph(inline(text), title_style),
                Paragraph(str(page), page_style),
            ]
        )
        if level == 0:
            if idx:
                cmds.append(("TOPPADDING", (0, idx), (-1, idx), 11))
            cmds.append(("BOTTOMPADDING", (0, idx), (-1, idx), 3))
            cmds.append(
                ("LINEBELOW", (0, idx), (-1, idx), 0.5, colors.HexColor("#cfd6de"))
            )
        else:
            cmds.append(("TOPPADDING", (0, idx), (-1, idx), 1))
            cmds.append(("BOTTOMPADDING", (0, idx), (-1, idx), 1))

    tbl = Table(rows, colWidths=[CONTENT_WIDTH - 1.6 * cm, 1.6 * cm], repeatRows=0)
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


def build_story(styles: dict, entries: list[tuple[int, str, int]]) -> list:
    story: list = []

    # cover
    story.append(Spacer(1, 5.4 * cm))
    story.append(Paragraph(inline(BOOK_TITLE), styles["cover_title"]))
    story.append(Spacer(1, 0.4 * cm))
    story.append(
        HRFlowable(width="52%", thickness=2, color=ACCENT, hAlign="CENTER", spaceAfter=16)
    )
    story.append(Paragraph(inline(BOOK_SUBTITLE), styles["cover_sub"]))
    story.append(Spacer(1, 0.5 * cm))
    story.append(Paragraph(inline(BOOK_TAGLINE), styles["cover_small"]))
    story.append(Spacer(1, 4.2 * cm))
    story.append(
        Paragraph(
            inline(
                "Compiled from: week1-week6 training code, quick_revision drills, "
                "Google Colab notebooks, exercises and interview_prep notes."
            ),
            styles["cover_small"],
        )
    )
    story.append(Spacer(1, 0.35 * cm))
    story.append(
        Paragraph(
            inline(
                f"{date.today().strftime('%B %Y')}  |  "
                "github.com/krishikesh780/python-corporate-training"
            ),
            styles["cover_small"],
        )
    )

    # index
    story.append(NextPageTemplate("body"))
    story.append(PageBreak())
    story.append(Paragraph("Contents", styles["toc_title"]))
    story.extend(toc_flowables(entries, styles))

    # body
    for path in book_files():
        for kind, payload in parse_file(path):
            if kind == "h1":
                story.append(PageBreak())
                story.append(Paragraph(inline(str(payload)), styles["h1"]))
                story.append(
                    HRFlowable(
                        width="100%",
                        thickness=1.1,
                        color=ACCENT,
                        spaceBefore=2,
                        spaceAfter=12,
                    )
                )
            elif kind == "h2":
                story.append(Paragraph(inline(str(payload)), styles["h2"]))
            elif kind == "h3":
                story.append(Paragraph(inline(str(payload)), styles["h3"]))
            elif kind == "para":
                story.append(Paragraph(inline(str(payload)), styles["body"]))
            elif kind == "bullet":
                story.append(
                    Paragraph(inline(str(payload)), styles["bullet"], bulletText="\u2022")
                )
            elif kind == "subbullet":
                story.append(
                    Paragraph(inline(str(payload)), styles["subbullet"], bulletText="-")
                )
            elif kind == "code":
                story.append(Spacer(1, 3))
                story.extend(code_block(payload, styles))
                story.append(Spacer(1, 7))
            elif kind == "callout":
                story.append(Spacer(1, 3))
                story.append(callout(str(payload), styles))
                story.append(Spacer(1, 7))
            elif kind == "table":
                story.append(Spacer(1, 3))
                story.append(data_table(payload, styles))
                story.append(Spacer(1, 7))

    return story


def check_sources() -> int:
    files = book_files()
    if not files:
        print(f"No source files found in {BOOK_DIR}")
        return 1
    total_blocks = 0
    for path in files:
        blocks = parse_file(path)
        total_blocks += len(blocks)
        kinds: dict[str, int] = {}
        for kind, _ in blocks:
            kinds[kind] = kinds.get(kind, 0) + 1
        print(
            f"{path.name:38s} blocks={len(blocks):4d} "
            f"h1={kinds.get('h1', 0)} h2={kinds.get('h2', 0)} "
            f"code={kinds.get('code', 0)} table={kinds.get('table', 0)}"
        )
    print(f"\n{len(files)} files, {total_blocks} blocks")
    return 0


def run_build(entries: list[tuple[int, str, int]], out_path: Path) -> list[tuple[int, str, int]]:
    styles = make_styles()
    doc = BookDoc(
        str(out_path),
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2.35 * cm,
        bottomMargin=2.0 * cm,
        title=BOOK_TITLE,
        author="Python Corporate Training",
        subject="Interview preparation (Hinglish)",
        creator="tools/build_book_pdf.py",
    )

    frame = Frame(
        doc.leftMargin,
        doc.bottomMargin,
        doc.width,
        doc.height,
        id="body",
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
    )
    cover_frame = Frame(
        doc.leftMargin,
        doc.bottomMargin,
        doc.width,
        doc.height,
        id="cover",
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
    )

    doc.addPageTemplates(
        [
            PageTemplate(id="cover", frames=[cover_frame]),
            PageTemplate(id="body", frames=[frame], onPageEnd=doc.header),
        ]
    )

    doc.build(build_story(styles, entries), canvasmaker=NumberedCanvas)
    return doc.toc_entries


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
