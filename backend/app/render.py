"""Parsed CV document -> HTML template -> PDF."""

import io
import re
from typing import Any

import pymupdf
from jinja2.sandbox import SandboxedEnvironment

_ENV = SandboxedEnvironment(autoescape=True)
_META = re.compile(r"\{#\s*(.*?)\s*#\}", re.DOTALL)


def template_meta(src: str) -> dict[str, str]:
    """`{# title: Classic; margin: 40 #}` on top of a template."""
    m = _META.search(src)
    meta = {}
    if m:
        for part in m.group(1).split(";"):
            k, _, v = part.partition(":")
            if v:
                meta[k.strip()] = v.strip()
    return meta


def render_html(template_src: str, doc: dict[str, Any]) -> str:
    return _ENV.from_string(template_src).render(**doc)


def html_to_pdf(html: str, max_pages: int = 2, margin: int = 40) -> tuple[bytes, int]:
    """A4 PDF; shrinks the base font (em) until it fits max_pages (down to 78%)."""
    if "<!--b-->" in html:
        return _blocks_pdf(html, max_pages, margin)
    pdf, pages = b"", 0
    for scale in (1.0, 0.94, 0.88, 0.82, 0.78):
        buf = io.BytesIO()
        writer = pymupdf.DocumentWriter(buf)
        story = pymupdf.Story(html=html, em=10.5 * scale)
        page = pymupdf.paper_rect("a4")
        more, pages = 1, 0
        while more:
            dev = writer.begin_page(page)
            more, _ = story.place(page + (margin, margin, -margin, -margin))
            story.draw(dev)
            writer.end_page()
            pages += 1
            if pages > 8:
                raise ValueError(
                    "шаблон не разбивается на страницы (большие таблицы? используйте обычный поток)"
                )
        writer.close()
        pdf = buf.getvalue()
        if pages <= max_pages:
            break
    return pdf, pages


def _blocks_pdf(html: str, max_pages: int, margin: int) -> tuple[bytes, int]:
    """Lay out block by block (<!--b-->): a block that does not fit moves to the next page.
    <!--col--> splits header | [sidebar] | main, <!--split--> makes a two-part header."""
    style, rest = html.split("<body>", 1)
    parts = rest.split("</body>")[0].split("<!--col-->")
    head, columns = parts[0], parts[1:]
    page = pymupdf.paper_rect("a4")
    left, right, bottom = margin, page.width - margin, page.height - margin
    split = left + (right - left) * 0.29
    spans = [(left, split - 10), (split + 12, right)] if len(columns) == 2 else [(left, right)]

    for scale in (1.0, 0.94, 0.88, 0.82, 0.78):

        def story(x: str, scale: float = scale) -> Any:
            return pymupdf.Story(html=f"{style}<body>{x}</body></html>", em=10.5 * scale)

        def height(x: str, x0: float, x1: float, scale: float = scale) -> float:
            _, used = story(x, scale).place(pymupdf.Rect(x0, 0, x1, 20000))
            return used[3]

        buf = io.BytesIO()
        writer = pymupdf.DocumentWriter(buf)
        # plan: (page index, html, rect)
        plan: list[tuple[int, str, pymupdf.Rect]] = []
        sides = head.split("<!--split-->")
        xs = [(left, left + (right - left) * 0.6), (left + (right - left) * 0.62, right)]
        xs = xs if len(sides) == 2 else [(left, right)]
        top = margin
        for x, (x0, x1) in zip(sides, xs, strict=True):
            h = height(x, x0, x1)
            plan.append((0, x, pymupdf.Rect(x0, margin, x1, margin + h + 2)))
            top = max(top, margin + h + 10)
        last = 0
        for column, (x0, x1) in zip(columns, spans, strict=True):
            n, y = 0, top
            for block in column.split("<!--b-->"):
                if not re.sub(r"<[^>]*>|\s", "", block):
                    continue
                h = height(block, x0, x1)
                if y + h > bottom and h <= bottom - margin:
                    n, y = n + 1, margin
                plan.append((n, block, pymupdf.Rect(x0, y, x1, max(bottom, y + 1))))
                y += h + 4
                while y > bottom + 4:  # a block taller than a page flows on
                    n, y = n + 1, y - (bottom - margin)
            last = max(last, n)
        pending: list[tuple[int, str, pymupdf.Rect]] = plan
        number = 0
        while pending:
            dev = writer.begin_page(page)
            later = []
            for n, block, rect in pending:
                if n > number:
                    later.append((n, block, rect))
                    continue
                pre, mark, tail = block.partition("<!--right-->")
                if mark:  # period in the top right corner, level with the title below it
                    aside, _, post = tail.partition("<!--/right-->")
                    block = pre + post
                    drop = height(pre, rect.x0, rect.x1) if "<h2" in pre else 0
                    a = story(aside)
                    a.place(pymupdf.Rect(rect.x0, rect.y0 + drop, rect.x1, bottom + 40))
                    a.draw(dev)
                s = story(block)
                more, _ = s.place(rect)
                s.draw(dev)
                while more:  # only for oversized blocks
                    writer.end_page()
                    number += 1
                    dev = writer.begin_page(page)
                    more, _ = s.place(pymupdf.Rect(rect.x0, margin, rect.x1, bottom))
                    s.draw(dev)
            writer.end_page()
            number += 1
            pending = later
            if number > 8:
                raise ValueError("шаблон не разбивается на страницы")
        writer.close()
        if number <= max_pages:
            break
    with pymupdf.open(stream=buf.getvalue(), filetype="pdf") as doc:
        if len(spans) == 2:
            grey = (0.6, 0.6, 0.6)
            for i, p in enumerate(doc):
                p.draw_rect(page + (20, 20, -20, -20), color=grey, width=1)
                p.draw_line(
                    (split, top if i == 0 else margin), (split, bottom), color=grey, width=0.7
                )
        return doc.tobytes(), len(doc)
