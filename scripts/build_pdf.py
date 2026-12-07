#!/usr/bin/env python3
"""Build article/article.pdf from the Markdown manuscript using ReportLab.

Usage (from the repository root):
    python -m pip install -r requirements-pdf.txt
    python scripts/build_pdf.py

The build is offline: put images under article/figures/. Install the Liberation
and DejaVu TrueType fonts (Debian: fonts-liberation fonts-dejavu-core), or set
NIBIRU_FONT_DIR to a directory containing those fonts. DejaVu Sans Mono is
mandatory because the transcription includes exact CP437 box-drawing glyphs.

This intentionally small Markdown renderer supports the manuscript's headings,
paragraphs, emphasis, links, citations, tables, fenced code, lists, and displayed
equations. Unsupported display-math commands raise an error instead of silently
printing LaTeX. The source Markdown, rather than a second edited text, is the
single source for the article.
"""

from __future__ import annotations

import argparse
import html
import os
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

from PIL import Image as PILImage
from reportlab import rl_config
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    Image,
    KeepTogether,
    PageTemplate,
    Paragraph,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parents[1]
PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN_X = 56
MARGIN_TOP = 48
FIRST_PAGE_TOP = 58
MARGIN_BOTTOM = 48
TEXT_WIDTH = PAGE_WIDTH - 2 * MARGIN_X
INK = colors.HexColor("#202020")
MUTED = colors.HexColor("#606060")
RULE = colors.HexColor("#b9bec2")
LINK = colors.HexColor("#244d6a")
PALE = colors.HexColor("#f4f5f6")

# Suppress volatile creation timestamps and random document IDs.
rl_config.invariant = 1


def find_font(filename: str) -> Path | None:
    roots = [
        Path(os.environ.get("NIBIRU_FONT_DIR", str(ROOT / "fonts"))),
        Path("/usr/share/fonts/truetype/liberation"),
        Path("/usr/share/fonts/truetype/liberation2"),
        Path("/usr/share/fonts/truetype/dejavu"),
        Path("/usr/local/share/fonts"),
        Path.home() / ".local/share/fonts",
        Path.home() / "Library/Fonts",
        Path("/Library/Fonts"),
        Path("C:/Windows/Fonts"),
    ]
    for root in roots:
        if (root / filename).is_file():
            return root / filename
    for root in roots:
        if root.is_dir():
            found = next(root.rglob(filename), None)
            if found:
                return found
    return None


def register_fonts() -> None:
    serif = (
        ["LiberationSerif-Regular.ttf", "LiberationSerif-Bold.ttf",
         "LiberationSerif-Italic.ttf", "LiberationSerif-BoldItalic.ttf"]
        if find_font("LiberationSerif-Regular.ttf")
        else ["DejaVuSerif.ttf", "DejaVuSerif-Bold.ttf",
              "DejaVuSerif-Italic.ttf", "DejaVuSerif-BoldItalic.ttf"]
    )
    mono = ["DejaVuSansMono.ttf", "DejaVuSansMono-Bold.ttf",
            "DejaVuSansMono-Oblique.ttf", "DejaVuSansMono-BoldOblique.ttf"]
    for family, filenames in [("ArticleSerif", serif), ("ArticleMono", mono)]:
        for suffix, filename in zip(["", "-Bold", "-Italic", "-BoldItalic"], filenames):
            path = find_font(filename)
            if path is None:
                raise FileNotFoundError(
                    f"Missing {filename}. Install fonts-liberation and "
                    "fonts-dejavu-core, or set NIBIRU_FONT_DIR."
                )
            pdfmetrics.registerFont(TTFont(family + suffix, str(path)))
        pdfmetrics.registerFontFamily(
            family,
            normal=family,
            bold=family + "-Bold",
            italic=family + "-Italic",
            boldItalic=family + "-BoldItalic",
        )


def make_styles() -> dict[str, ParagraphStyle]:
    body = ParagraphStyle(
        "Body", fontName="ArticleSerif", fontSize=11.2, leading=14.6,
        textColor=INK, alignment=TA_JUSTIFY, spaceAfter=7.6,
        allowWidows=0, allowOrphans=0, splitLongWords=False,
    )
    return {
        "body": body,
        "title": ParagraphStyle(
            "Title", parent=body, fontName="ArticleSerif-Bold",
            fontSize=21.0, leading=25.5, alignment=TA_CENTER,
            spaceAfter=24, keepWithNext=True,
        ),
        "byline": ParagraphStyle(
            "Byline", parent=body, fontSize=10.3, leading=14.5,
            alignment=TA_CENTER, spaceAfter=23, keepWithNext=True,
        ),
        "abstract_heading": ParagraphStyle(
            "AbstractHeading", parent=body, fontName="ArticleSerif-Bold",
            fontSize=12.4, leading=16.0, alignment=TA_LEFT,
            spaceBefore=0, spaceAfter=8, keepWithNext=True,
        ),
        "h2": ParagraphStyle(
            "Section", parent=body, fontName="ArticleSerif-Bold",
            fontSize=14.0, leading=17.2, spaceBefore=13.3,
            spaceAfter=7.5, keepWithNext=True, alignment=TA_LEFT,
        ),
        "h3": ParagraphStyle(
            "Subsection", parent=body, fontName="ArticleSerif-Bold",
            fontSize=11.9, leading=15.0, spaceBefore=8.5,
            spaceAfter=6.0, keepWithNext=True, alignment=TA_LEFT,
        ),
        "abstract": ParagraphStyle(
            "Abstract", parent=body, fontSize=10.5, leading=13.5,
            spaceAfter=6.6,
        ),
        "keywords": ParagraphStyle(
            "Keywords", parent=body, fontSize=10.1, leading=12.8,
            spaceAfter=9,
        ),
        "caption": ParagraphStyle(
            "Caption", parent=body, fontSize=9.4, leading=11.8,
            alignment=TA_LEFT, spaceAfter=11.5,
        ),
        "quote": ParagraphStyle(
            "Quote", parent=body, leftIndent=16, rightIndent=14,
            borderColor=RULE, borderWidth=0.5, borderPadding=8,
            fontSize=10.7, leading=13.9, spaceBefore=5, spaceAfter=10,
        ),
        "table": ParagraphStyle(
            "TableCell", parent=body, fontSize=9.5, leading=11.9,
            alignment=TA_LEFT, spaceAfter=0, spaceBefore=0,
            allowWidows=1, allowOrphans=1,
        ),
        "table_head": ParagraphStyle(
            "TableHeader", parent=body, fontName="ArticleSerif-Bold",
            fontSize=9.4, leading=11.5, alignment=TA_LEFT,
            spaceAfter=0, spaceBefore=0,
        ),
        "reference": ParagraphStyle(
            "Reference", parent=body, fontSize=9.6, leading=12.2,
            leftIndent=20, firstLineIndent=-20, alignment=TA_LEFT,
            spaceAfter=7.0,
        ),
        "math": ParagraphStyle(
            "Math", parent=body, fontSize=11.4, leading=16.5,
            alignment=TA_CENTER, spaceAfter=0,
        ),
        "math_left": ParagraphStyle(
            "MathLeft", parent=body, fontSize=11.4, leading=16.5,
            alignment=TA_LEFT, spaceAfter=0,
        ),
        "list": ParagraphStyle(
            "List", parent=body, leftIndent=13, firstLineIndent=-13,
            spaceAfter=5,
        ),
    }


def math_markup(source: str) -> str:
    """Convert the article's scalar math to typographic inline markup."""
    source = source.strip().replace("\\qquad", "    ")
    source = source.replace("\\leq", "≤").replace("\\geq", "≥")
    source = re.sub(r"\\(?:mathrm|text)\{([^{}]*)\}", r"\1", source)
    if "\\" in source or "{" in source or "}" in source:
        raise ValueError(f"Unsupported LaTeX in display equation: {source!r}")
    source = source.replace("-", "−")
    source = re.sub(r"\s*([+−=≤≥])\s*", r" \1 ", source)
    source = html.escape(source)
    source = re.sub(r"(?<!\w)([bkD])(?!\w)", r"<i>\1</i>", source)
    source = source.replace("    ", "&#160;&#160;&#160;&#160;&#160;")
    return source


INLINE = re.compile(
    r"(`[^`\n]+`|\[[^\]\n]+\]\([^\s]+\)|\*\*[^*]+\*\*|"
    r"\*[^*\n]+\*|\\\(.+?\\\)|\[\d+(?:\s*[,–-]\s*\d+)*\])"
)


def inline(source: str, *, size: float = 11.2, citations: bool = True) -> str:
    """Escape text and support this manuscript's inline Markdown subset."""
    result: list[str] = []
    cursor = 0
    for match in INLINE.finditer(source):
        result.append(html.escape(source[cursor:match.start()]))
        token = match.group()
        if token.startswith("`"):
            result.append(
                f'<font name="ArticleMono" size="{size * 0.83:.3f}">'
                f'{html.escape(token[1:-1])}</font>'
            )
        elif token.startswith("**"):
            result.append("<b>" + inline(token[2:-2], size=size, citations=citations) + "</b>")
        elif token.startswith("*"):
            result.append("<i>" + inline(token[1:-1], size=size, citations=citations) + "</i>")
        elif token.startswith("\\("):
            result.append(math_markup(token[2:-2]))
        elif re.fullmatch(r"\[\d+(?:\s*[,–-]\s*\d+)*\]", token):
            if citations:
                result.append(re.sub(
                    r"\d+", lambda m: f'<a href="#ref-{m.group()}" color="#244d6a">{m.group()}</a>', token
                ))
            else:
                result.append(token)
        else:
            label, url = re.match(r"\[([^\]]+)\]\((.+)\)", token).groups()
            result.append(
                f'<a href="{html.escape(url, quote=True)}" color="#244d6a">'
                + inline(label, size=size, citations=False) + "</a>"
            )
        cursor = match.end()
    result.append(html.escape(source[cursor:]))
    return "".join(result)


def joined_lines(lines: list[str]) -> str:
    """Preserve explicit Markdown hard breaks while joining soft wraps."""
    result = []
    for idx, line in enumerate(lines):
        result.append(line.rstrip())
        if idx < len(lines) - 1:
            result.append("\u0000" if line.endswith("  ") else " ")
    return "".join(result)


class CodeBlock(Flowable):
    """Literal, unsplit, selectable text with exact Unicode code points."""

    def __init__(self, source: str, language: str = "") -> None:
        super().__init__()
        self.source = source
        self.lines = source.split("\n")
        self.language = language
        self.spaceBefore = 4
        self.spaceAfter = 11

    def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:
        self.width = availWidth
        # A long Python f-string must fit without inserting bytes or line breaks.
        nominal_size = 8.9 if self.language == "python" else 9.1
        widest = max(pdfmetrics.stringWidth(s, "ArticleMono", 1) for s in self.lines)
        self.font_size = min(nominal_size, (availWidth - 24) / max(widest, 1))
        if self.font_size < 7.7:
            raise ValueError("Code line too wide for legible A4 layout")
        self.leading = self.font_size * 1.43
        self.height = len(self.lines) * self.leading + 18
        return self.width, self.height

    def draw(self) -> None:
        c = self.canv
        c.setFillColor(PALE)
        c.rect(0, 0, self.width, self.height, stroke=0, fill=1)
        c.setStrokeColor(RULE)
        c.setLineWidth(1.0)
        c.line(0, 0, 0, self.height)
        c.setFillColor(INK)
        c.setFont("ArticleMono", self.font_size)
        y = self.height - 10 - self.font_size
        for line in self.lines:
            c.drawString(12, y, line)
            y -= self.leading


class Equation(Flowable):
    """Vector equations, including the two-branch rule, using embedded fonts."""

    def __init__(self, latex: str, styles: dict[str, ParagraphStyle]) -> None:
        super().__init__()
        self.styles = styles
        self.spaceBefore = 3
        self.spaceAfter = 9
        self.cases = "\\begin{cases}" in latex
        if self.cases:
            prefix, rest = latex.split("\\begin{cases}", 1)
            raw_rows = rest.split("\\end{cases}", 1)[0].strip().split("\\\\")
            self.prefix = Paragraph(math_markup(prefix), styles["math_left"])
            self.rows = []
            for row in raw_rows:
                left, right = row.split("&", 1)
                self.rows.append((
                    Paragraph(math_markup(left), styles["math_left"]),
                    Paragraph(math_markup(right), styles["math_left"]),
                ))
        else:
            self.paragraph = Paragraph(math_markup(latex), styles["math"])

    def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:
        self.width = availWidth
        if self.cases:
            self.height = 43
            self.prefix.wrap(70, 40)
            for left, right in self.rows:
                left.wrap(62, 20)
                right.wrap(220, 20)
        else:
            self.height = self.paragraph.wrap(availWidth, availHeight)[1] + 4
        return self.width, self.height

    def draw(self) -> None:
        if not self.cases:
            self.paragraph.drawOn(self.canv, 0, 2)
            return
        x = (self.width - 320) / 2
        self.prefix.drawOn(self.canv, x, 12)
        self.canv.setFont("ArticleSerif", 41)
        self.canv.setFillColor(INK)
        self.canv.drawString(x + 43, 3.5, "{")
        for idx, (left, right) in enumerate(self.rows):
            y = 23 - idx * 20
            left.drawOn(self.canv, x + 65, y)
            right.drawOn(self.canv, x + 122, y)


def parse_table(rows: list[str], styles: dict[str, ParagraphStyle]) -> Table:
    cells = [[c.strip() for c in row.strip().strip("|").split("|")] for row in rows]
    alignment = cells.pop(1)
    ncols = len(cells[0])
    phone_verification = ncols == 3 and "номер" in cells[0][1].lower()
    if any(len(row) != ncols for row in cells):
        raise ValueError("Markdown table has inconsistent column counts")
    if ncols > 5:
        widths = [135] + [(TEXT_WIDTH - 135) / (ncols - 1)] * (ncols - 1)
    elif ncols == 4:
        widths = [TEXT_WIDTH * f for f in (0.12, 0.19, 0.43, 0.26)]
    elif phone_verification:
        widths = [TEXT_WIDTH * f for f in (0.27, 0.18, 0.55)]
    elif ncols == 3:
        widths = [TEXT_WIDTH * f for f in (0.27, 0.33, 0.40)]
    elif ncols == 2:
        widths = [TEXT_WIDTH * 0.24, TEXT_WIDTH * 0.76]
    else:
        widths = [TEXT_WIDTH / ncols] * ncols
    formatted = []
    for i, row in enumerate(cells):
        formatted_row = []
        for j, cell in enumerate(row):
            style = styles["table_head" if i == 0 else "table"]
            if ncols > 5 and j > 0:
                style = ParagraphStyle("SymbolCell", parent=style, alignment=TA_CENTER)
            elif alignment[j].endswith(":") and not alignment[j].startswith(":"):
                # Numeric alignment belongs to numbers; long prose stays left aligned.
                if re.fullmatch(r"[\d .,−+–-]+", cell):
                    style = ParagraphStyle("NumericCell", parent=style, alignment=2)
            formatted_row.append(Paragraph(inline(cell, size=style.fontSize), style))
        formatted.append(formatted_row)
    table = Table(formatted, colWidths=widths, repeatRows=1, hAlign="LEFT")
    # This seven-row table needs slightly less vertical padding so that its
    # following discussion can retain a balanced page break, at the same type size.
    vertical_padding = 5 if phone_verification else 6
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), vertical_padding),
        ("BOTTOMPADDING", (0, 0), (-1, -1), vertical_padding),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9edf0")),
        ("LINEABOVE", (0, 0), (-1, 0), 0.7, RULE),
        ("LINEBELOW", (0, 0), (-1, 0), 0.55, RULE),
        ("LINEBELOW", (0, 1), (-1, -1), 0.3, colors.HexColor("#d9dde0")),
        ("LINEBELOW", (0, -1), (-1, -1), 0.7, RULE),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#fafafa")]),
    ]))
    table.spaceBefore = 3
    table.spaceAfter = 11 if phone_verification else 12
    return table


def resolve_image(url: str, source: Path) -> Path:
    basename = Path(unquote(urlparse(url).path)).name
    candidates = [
        source.parent / url,
        source.parent / "figures" / basename,
        ROOT / "article/figures" / basename,
        ROOT / "data/figures" / basename,
    ]
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(
        f"Missing local image for {url}. Save it as article/figures/{basename}."
    )


def paragraph(source: str, style: ParagraphStyle, *, prefix: str = "") -> Paragraph:
    formatted = inline(source, size=style.fontSize).replace("\u0000", "<br/>")
    return Paragraph(prefix + formatted, style)


def manuscript_flowables(source: Path, styles: dict[str, ParagraphStyle]) -> tuple[list[Flowable], str]:
    lines = source.read_text(encoding="utf-8").splitlines()
    story: list[Flowable] = []
    i = 0
    title = ""
    abstract = False
    references = False
    after_title = False
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("```"):
            language = line[3:].strip()
            i += 1
            code = []
            while i < len(lines) and not lines[i].startswith("```"):
                code.append(lines[i])
                i += 1
            if i == len(lines):
                raise ValueError("Unclosed fenced code block")
            story.append(CodeBlock("\n".join(code), language))
            i += 1
            continue
        if line.strip() == "\\[":
            i += 1
            equation = []
            while i < len(lines) and lines[i].strip() != "\\]":
                equation.append(lines[i].strip())
                i += 1
            if i == len(lines):
                raise ValueError("Unclosed display equation")
            story.append(Equation(" ".join(equation), styles))
            i += 1
            continue
        heading = re.match(r"^(#{1,3})\s+(.+)", line)
        if heading:
            level, text = len(heading[1]), heading[2]
            if level == 1:
                title = text
                # Break at the clause boundary, preserving the title verbatim.
                # This is presentation only: metadata keeps the original title.
                title_lines = re.split(r"\s+(?=с одной планеты\b)", text, maxsplit=1)
                story.append(Paragraph(
                    "<br/>".join(inline(s, size=styles["title"].fontSize) for s in title_lines),
                    styles["title"],
                ))
                after_title = True
            else:
                if level == 2:
                    abstract = text == "Аннотация"
                    references = text.startswith("Литература")
                style_key = "abstract_heading" if level == 2 and abstract else "h2" if level == 2 else "h3"
                story.append(paragraph(text, styles[style_key]))
            i += 1
            continue
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|\-]+\|$", lines[i + 1]):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(lines[i])
                i += 1
            story.append(parse_table(rows, styles))
            continue
        image_match = re.fullmatch(r"!\[([^\]]*)\]\((.+)\)", line.strip())
        if image_match:
            path = resolve_image(image_match[2], source)
            with PILImage.open(path) as im:
                width, height = im.size
            display_width = min(TEXT_WIDTH, width)
            fig = Image(str(path), width=display_width, height=display_width * height / width)
            fig.hAlign = "CENTER"
            fig.spaceBefore = 3
            fig.spaceAfter = 6
            i += 1
            while i < len(lines) and not lines[i].strip():
                i += 1
            if i < len(lines) and lines[i].startswith("*Рис."):
                caption = paragraph(lines[i], styles["caption"])
                story.append(KeepTogether([fig, caption]))
                i += 1
            else:
                story.append(fig)
            continue
        if line.startswith(">"):
            quote = []
            while i < len(lines) and lines[i].startswith(">"):
                quote.append(lines[i].lstrip("> "))
                i += 1
            story.append(paragraph(joined_lines(quote), styles["quote"]))
            continue
        part = []
        while i < len(lines) and lines[i].strip():
            if part and (lines[i].startswith(("#", "```", "|", "![", ">")) or lines[i].strip() == "\\["):
                break
            part.append(lines[i])
            i += 1
        text = joined_lines(part)
        if after_title:
            style = styles["byline"]
            after_title = False
            byline_lines = text.split("\u0000")
            markup = []
            for idx, byline_line in enumerate(byline_lines):
                size = 11.2 if idx == 0 else style.fontSize
                markup.append(f'<font size="{size}">' + inline(byline_line, size=size) + "</font>")
            story.append(Paragraph("<br/>".join(markup), style))
            continue
        elif references and re.match(r"^\d+\.\s", text):
            ref, text = re.match(r"^(\d+)\.\s+(.+)$", text).groups()
            story.append(paragraph(text, styles["reference"], prefix=f'<a name="ref-{ref}"/>{ref}. '))
            continue
        elif text.startswith("**Ключевые слова:"):
            style = styles["keywords"]
        elif text.startswith(("- ", "* ")):
            style = styles["list"]
            text = "• " + text[2:]
        else:
            style = styles["abstract" if abstract else "body"]
        next_line = next((s for s in lines[i:] if s.strip()), "")
        if next_line.startswith("```") or next_line.strip() == "\\[":
            style = ParagraphStyle(style.name + "BeforeBlock", parent=style, keepWithNext=True)
        story.append(paragraph(text, style))
    return story, title


class ArticleDoc(BaseDocTemplate):
    def __init__(self, filename: str, **kwargs) -> None:
        super().__init__(filename, pagesize=A4, leftMargin=MARGIN_X,
                         rightMargin=MARGIN_X, topMargin=MARGIN_TOP,
                         bottomMargin=MARGIN_BOTTOM, **kwargs)
        self.headings_seen = 0
        def frame(top: float) -> Frame:
            return Frame(MARGIN_X, MARGIN_BOTTOM, TEXT_WIDTH,
                         PAGE_HEIGHT - top - MARGIN_BOTTOM,
                         leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)

        self.addPageTemplates([
            PageTemplate(id="first", frames=frame(FIRST_PAGE_TOP),
                         onPage=self.page_decorations, autoNextPageTemplate="article"),
            PageTemplate(id="article", frames=frame(MARGIN_TOP), onPage=self.page_decorations),
        ])

    def page_decorations(self, canvas, doc) -> None:
        canvas.saveState()
        canvas.setFillColor(MUTED)
        if doc.page > 1:
            canvas.setFont("ArticleSerif", 8.4)
            canvas.drawString(MARGIN_X, PAGE_HEIGHT - 30, "Об одной расшифровке одного послания · Нибиру")
            canvas.setStrokeColor(RULE)
            canvas.setLineWidth(0.35)
            canvas.line(MARGIN_X, PAGE_HEIGHT - 35, PAGE_WIDTH - MARGIN_X, PAGE_HEIGHT - 35)
        canvas.setFont("ArticleSerif", 9)
        canvas.drawCentredString(PAGE_WIDTH / 2, 28, str(doc.page))
        canvas.restoreState()

    def afterFlowable(self, flowable) -> None:
        if isinstance(flowable, Paragraph) and flowable.style.name in {"AbstractHeading", "Section", "Subsection"}:
            self.headings_seen += 1
            key = f"section-{self.headings_seen}"
            self.canv.bookmarkPage(key)
            level = 1 if flowable.style.name == "Subsection" else 0
            self.canv.addOutlineEntry(flowable.getPlainText(), key, level=level, closed=False)


def build(source: Path, output: Path) -> None:
    register_fonts()
    styles = make_styles()
    story, title = manuscript_flowables(source, styles)
    output.parent.mkdir(parents=True, exist_ok=True)
    doc = ArticleDoc(
        str(output), title=title, author="ChatGPT (GPT-6 Astra Pro)",
        subject="Восстановление телефонного списка по кадру о послании с Нибиру",
        creator="ReportLab; scripts/build_pdf.py", lang="ru-RU",
    )
    doc.build(story)
    print(f"Built {output} ({doc.page} pages)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "article/article.md")
    parser.add_argument("--output", type=Path, default=ROOT / "article/article.pdf")
    args = parser.parse_args()
    build(args.source.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()
