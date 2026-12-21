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
