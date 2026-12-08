"""Draws the printable hourly sheet as a one-page A4 PDF.

All positions come from sheet_layout.py. This file only decides how things
look: fonts, line weights, greys. The sheet is meant for a cheap black-and-white
printer, so it uses no colour and no shading that could confuse the photo
reader later.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from reportlab.lib.colors import Color, HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from app.domain import Line, LinePlan, Style
from app.sheet_layout import (
    LUNCH_AFTER,
    MARKER_DICTIONARY,
    MARKER_MODULES,
    Rect,
    SheetLayout,
    layout_for,
)

FONTS_DIR = Path(__file__).parent / "fonts"

# The same two typefaces as the web app (see scripts/build_sheet_fonts.py).
TEXT = "AnekBangla-Regular"
TEXT_BOLD = "AnekBangla-SemiBold"
TITLE = "AnekBangla-BoldCondensed"
MONO = "IBMPlexMono-Regular"
MONO_MEDIUM = "IBMPlexMono-Medium"

INK = HexColor("#262626")
MUTED = HexColor("#6a6a6a")
RULE = HexColor("#d4d4d4")
BOX = HexColor("#8c8c8c")  # light enough to tell apart from pen ink, dark enough to survive a photocopy

PT_PER_MM = 72 / 25.4


@lru_cache
def register_fonts() -> None:
    """Tell reportlab about our font files. Runs once per process."""
    for name in (TEXT, TEXT_BOLD, TITLE, MONO, MONO_MEDIUM):
        pdfmetrics.registerFont(TTFont(name, FONTS_DIR / f"{name}.ttf"))


@lru_cache
def marker_modules(marker_id: int) -> np.ndarray:
    """The marker's black-and-white pattern as a 6x6 array, one pixel per module.

    Asking OpenCV for the pattern (instead of copying it from a table) means the
    printed marker is exactly what OpenCV's detector looks for.
    """
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, MARKER_DICTIONARY))
    return cv2.aruco.generateImageMarker(dictionary, marker_id, MARKER_MODULES)


@dataclass(frozen=True)
class RowText:
    step: int
    job: str
    workers: str


def row_texts(style: Style, line: Line, plan: LinePlan) -> list[RowText]:
    """Who sits at each operation in this plan, in bulletin order."""
    names = {w.id: w.name for w in line.workers}
    rows = []
    for op in style.operations:
        staffed = sorted(
            ((share, names[worker_id]) for worker_id, jobs in plan.allocations.items() if (share := jobs.get(op.id, 0)) > 0.005),
            key=lambda item: (-item[0], item[1]),
        )
        people = [name if share >= 0.995 else f"{name} {round(share * 100)}%" for share, name in staffed]
        rows.append(RowText(op.id, op.name, ", ".join(people) or "nobody today"))
    return rows


class Page:
    """A reportlab canvas that takes millimetres with y pointing down, like the layout."""

    def __init__(self, canvas: Canvas, layout: SheetLayout):
        self.canvas = canvas
        self.page_height = layout.page.height

    @staticmethod
    def pt(mm: float) -> float:
        return mm * PT_PER_MM

    def xy(self, x: float, y: float) -> tuple[float, float]:
        return self.pt(x), self.pt(self.page_height - y)

    def rule(self, x1: float, y1: float, x2: float, y2: float, color: Color, width_pt: float) -> None:
        self.canvas.setStrokeColor(color)
        self.canvas.setLineWidth(width_pt)
        self.canvas.line(*self.xy(x1, y1), *self.xy(x2, y2))

    def box(self, r: Rect, color: Color, width_pt: float) -> None:
        self.canvas.setStrokeColor(color)
        self.canvas.setLineWidth(width_pt)
        x, y = self.xy(r.x, r.bottom)
        self.canvas.rect(x, y, self.pt(r.width), self.pt(r.height), stroke=1, fill=0)

    def text(
        self,
        x: float,
        baseline: float,
        text: str,
        font: str,
        size: float,
        color: Color = INK,
        align: str = "left",
        spacing_pt: float = 0,
    ) -> float:
        """Draw text and return its width in mm."""
        width = text_width(text, font, size, spacing_pt)
        if align == "right":
            x -= width
        elif align == "center":
            x -= width / 2
        t = self.canvas.beginText(*self.xy(x, baseline))
        t.setFont(font, size)
        t.setFillColor(color)
        t.setCharSpace(spacing_pt)
        t.textOut(text)
        self.canvas.drawText(t)
        return width


def text_width(text: str, font: str, size: float, spacing_pt: float = 0) -> float:
    return (pdfmetrics.stringWidth(text, font, size) + spacing_pt * len(text)) / PT_PER_MM


def fit(text: str, font: str, size: float, max_width: float, min_size: float) -> tuple[str, float]:
    """Shrink the text a little to fit; if that isn't enough, cut it short with an ellipsis."""
    while text_width(text, font, size) > max_width and size > min_size:
        size = round(size - 0.25, 2)
    if text_width(text, font, size) <= max_width:
        return text, size
    while text and text_width(text + "…", font, size) > max_width:
        text = text[:-1].rstrip(" ,")
    return text + "…", size


def label(page: Page, x: float, baseline: float, text: str, align: str = "left", color: Color = MUTED) -> None:
    """Small uppercase mono label, like the web app's label-mono."""
    page.text(x, baseline, text.upper(), MONO, 6.5, color, align, spacing_pt=0.4)


def draw_markers(page: Page, layout: SheetLayout) -> None:
    page.canvas.setFillColor(HexColor("#000000"))
    for marker in layout.markers:
        modules = marker_modules(marker.id)
        size = marker.rect.width / MARKER_MODULES
        # One path for all black modules, so viewers don't draw hairline seams between them.
        path = page.canvas.beginPath()
        for row, col in zip(*np.nonzero(modules == 0)):
            x, y = page.xy(marker.rect.x + col * size, marker.rect.y + (row + 1) * size)
            path.rect(x, y, page.pt(size), page.pt(size))
        page.canvas.drawPath(path, stroke=0, fill=1)


def draw_header(page: Page, layout: SheetLayout, style: Style, line: Line, day: date) -> None:
    h = layout.header
    page.text(h.x, h.y + 6.4, "Hourly production", TITLE, 17)
    page.text(h.right, h.y + 6.4, f"{day:%a} {day.day} {day:%b %Y}", MONO_MEDIUM, 9.5, align="right")
    page.text(h.x, h.y + 10.9, f"{line.name} · {style.name}", TEXT, 8.5)

    # "Write one digit per box, like [1][3][7] and leave unused boxes empty"
    baseline = h.y + 15.2
    x = h.x + page.text(h.x, baseline, "Write one digit per box, like", TEXT, 8.5) + 1.4
    for digit in "137":
        example = Rect(x, baseline - 3.6, 3.2, 4.4)
        page.box(example, BOX, 0.6)
        page.text(example.x + example.width / 2, baseline - 0.2, digit, MONO, 8, align="center")
        x += example.width + 0.4
    page.text(x + 1.0, baseline, "and leave unused boxes empty.", TEXT, 8.5)


def draw_table(page: Page, layout: SheetLayout, rows: Sequence[RowText]) -> None:
    table, head = layout.table, layout.hour_header

    label(page, table.x + 0.6, head.y + 5.2, "Step  Job / who")
    for column in layout.hours:
        page.text(column.rect.x + column.rect.width / 2, head.y + 5.4, column.label, MONO_MEDIUM, 8.5, align="center")

    for sheet_row, text in zip(layout.rows, rows, strict=True):
        r = sheet_row.label
        job_baseline = r.y + r.height * 0.46
        page.text(r.x + 0.6, job_baseline, f"{text.step:02d}", MONO, 7, MUTED)
        name_x, name_width = r.x + 6.4, r.width - 6.4 - 2.0
        job, size = fit(text.job, TEXT_BOLD, 7.5, name_width, 6.25)
        page.text(name_x, job_baseline, job, TEXT_BOLD, size)
        who, size = fit(text.workers, TEXT, 6.8, name_width, 6.0)
        page.text(name_x, r.y + r.height * 0.87, who, TEXT, size, MUTED)
        for hour in sheet_row.boxes:
            for box in hour:
                page.box(box, BOX, 0.6)

    # Rules: ink across the top and bottom, light grey between rows,
    # a darker one every fifth row so the eye can follow a row across.
    for sheet_row in layout.rows[1:]:
        every_fifth = sheet_row.index % 5 == 0
        page.rule(table.x, sheet_row.rect.y, table.right, sheet_row.rect.y, BOX if every_fifth else RULE, 0.45)
    for column in layout.hours:
        lunch = column.index == LUNCH_AFTER
        page.rule(column.rect.x, head.y, column.rect.x, table.bottom, INK if lunch else RULE, 0.9 if lunch else 0.45)
    page.rule(table.x, head.y, table.right, head.y, INK, 1.1)
    page.rule(table.x, head.bottom, table.right, head.bottom, INK, 0.5)
    page.rule(table.x, table.bottom, table.right, table.bottom, INK, 1.1)


def draw_footer(page: Page, layout: SheetLayout, style: Style) -> None:
    f = layout.footer
    page.text(f.x, f.y + 7.4, "Photograph the whole sheet, flat, with all four corner squares in view.", TEXT, 8.5)
    hours = len(layout.hours)
    label(page, f.x, f.y + 11.8, f"LineSathi · layout v{layout.version} · {style.id} · {len(layout.rows)} steps · {hours} hours")


def build_sheet_pdf(style: Style, line: Line, plan: LinePlan, day: date, hours: int | None = None) -> bytes:
    """The hourly sheet for one day of one plan, as PDF bytes."""
    register_fonts()
    layout = layout_for(style, line, hours)

    buffer = io.BytesIO()
    # invariant=True leaves out the creation time, so the same input gives the same file.
    canvas = Canvas(buffer, pagesize=(layout.page.width * PT_PER_MM, layout.page.height * PT_PER_MM), invariant=True)
    canvas.setTitle(f"Hourly sheet {day.isoformat()}")
    canvas.setAuthor("LineSathi")
    canvas.setSubject(f"{line.name}, {style.name}")

    page = Page(canvas, layout)
    draw_markers(page, layout)
    draw_header(page, layout, style, line, day)
    draw_table(page, layout, row_texts(style, line, plan))
    draw_footer(page, layout, style)

    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def build_answer_key_pdf(style: Style, line: Line, plan: LinePlan, name: str, values: dict[tuple[int, int], int]) -> bytes:
    """A key for testing the reader: the sheet's table with numbers already in the boxes.

    Someone copies the numbers by hand onto a blank sheet and photographs that, so we
    know the right answer for every box. The key has no corner markers, so it can
    never be read by mistake.

    values: (row index, hour index) -> the number to write there.
    """
    register_fonts()
    layout = layout_for(style, line)
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=(layout.page.width * PT_PER_MM, layout.page.height * PT_PER_MM), invariant=True)
    canvas.setTitle(f"Answer key {name}")
    canvas.setAuthor("LineSathi")
    page = Page(canvas, layout)

    corner = layout.markers[0].rect
    page.box(corner, BOX, 0.6)
    page.text(corner.x + corner.width / 2, corner.y + corner.height * 0.78, name, TITLE, 40, align="center")

    h = layout.header
    page.text(h.x, h.y + 6.4, f"Answer key {name}", TITLE, 17)
    page.text(h.right, h.y + 6.4, "Don't photograph this page", MONO_MEDIUM, 9.5, align="right")
    page.text(h.x, h.y + 10.9, "Copy every number into the same boxes of a blank sheet, one digit per box, in your own handwriting.", TEXT, 8.5)
    page.text(h.x, h.y + 15.2, f"Then photograph that sheet and save the photo as {name}-1.jpg (a second photo: {name}-2.jpg).", TEXT, 8.5)

    draw_table(page, layout, row_texts(style, line, plan))
    for (r, hour), value in values.items():
        boxes = layout.rows[r].boxes[hour]
        for digit, box in zip(str(value), boxes[len(boxes) - len(str(value)) :], strict=True):
            page.text(box.x + box.width / 2, box.y + box.height * 0.78, digit, MONO_MEDIUM, 10.5, align="center")

    f = layout.footer
    hours = sorted({hour for _, hour in values})
    page.text(f.x, f.y + 7.4, f"{len(values)} numbers in {', '.join(layout.hours[i].label for i in hours)}. Leave the other hours empty.", TEXT, 8.5)
    label(page, f.x, f.y + 11.8, f"LineSathi answer key {name} · layout v{layout.version} · {style.id}")

    canvas.showPage()
    canvas.save()
    return buffer.getvalue()
