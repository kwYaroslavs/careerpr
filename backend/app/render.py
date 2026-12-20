"""Blocks -> document -> plain text (ATS view) / HTML template -> PDF."""

import io
import re
from typing import Any

import pymupdf
from jinja2.sandbox import SandboxedEnvironment

from app.models import Block
from app.prompts import LABELS
from app.textfmt import parse_education, parse_exp, parse_extras, parse_header, parse_skills

_ENV = SandboxedEnvironment(autoescape=True)
_META = re.compile(r"\{#\s*(.*?)\s*#\}", re.DOTALL)


def build_document(blocks: list[Block], lang: str = "en") -> tuple[dict[str, Any], list[str]]:
    """Parse the text of every block into one structure. Returns (doc, warnings)."""
    by = {b.key: b.text for b in blocks}
    hdr = parse_header(by.get("header", ""))
    exp = [parse_exp(b.text) for b in blocks if b.key.startswith("exp_") and b.text.strip()]
    contacts = hdr["contacts"]
    doc = {
        "name": hdr["name"],
        "title": hdr["title"],
        "contacts": contacts,
        "contacts_line": "  ·  ".join(v for v in contacts.values() if v),
        "summary": by.get("summary", "").strip(),
        "skills": parse_skills(by.get("skills", "")),
        "experience": exp,
        "education": parse_education(by.get("education", "")),
        "extras": parse_extras(by.get("extras", "")),
        "labels": LABELS.get(lang, LABELS["en"]),
    }
    warn = []
    if not doc["name"]:
        warn.append("Шапка: не заполнено имя (первая строка).")
    if not doc["skills"]:
        warn.append("Блок навыков пуст.")
    if not exp:
        warn.append("Нет ни одного блока опыта.")
    for e in exp:
        if not e["bullets"]:
            warn.append(f"Опыт «{e['company']}»: нет пунктов (строки с «- »).")
        if not e["company"]:
            warn.append("Опыт: первая строка должна быть «Должность | Компания | Период | Город».")
    return doc, warn


def to_text(doc: dict[str, Any]) -> str:
    """Plain text exactly as an ATS parser would see it."""
    L = doc["labels"]
    out = [doc["name"], doc["title"], doc["contacts_line"], ""]
    if doc["summary"]:
        out += [L["summary"].upper(), doc["summary"], ""]
    if doc["skills"]:
        out += [L["skills"].upper()] + [
            f"{g['group']}: {', '.join(g['items'])}" for g in doc["skills"]
        ]
        out.append("")
    if doc["experience"]:
        out.append(L["experience"].upper())
        for e in doc["experience"]:
            out.append(
                " | ".join(x for x in (e["role"], e["company"], e["period"], e["location"]) if x)
            )
            out += [f"- {b}" for b in e["bullets"]] + [""]
    if doc["education"]:
        out += (
            [L["education"].upper()]
            + [
                " | ".join(x for x in (e["degree"], e["institution"], e["period"]) if x)
                for e in doc["education"]
            ]
            + [""]
        )
    if doc["extras"]:
        out += [L["extras"].upper()] + [f"- {x}" for x in doc["extras"]]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"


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
                    "шаблон не разбивается на страницы (большие таблицы/блоки? используйте обычный поток)"
                )
        writer.close()
        pdf = buf.getvalue()
        if pages <= max_pages:
            break
    return pdf, pages
