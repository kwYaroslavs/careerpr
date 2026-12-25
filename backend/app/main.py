"""FastAPI app. Stateless except: data/profile.json and data/templates/ (imported templates)."""

import base64
import json
import queue
import re
import threading
import time
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

import markupsafe
import pymupdf
from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from app import cvmd, match, me, prompts, render, service, templates
from app.config import ROOT, get_settings
from app.gateway.base import LLMError
from app.gateway.factory import TracingLLM, build_llm, providers_info
from app.models import JobAnalysis, LLMParams, Profile, TemplateOut, dump

app = FastAPI(title="CareerPR", version="0.3.0")
S = get_settings()
DATA: Path = S.data_dir
TPL_DIR = DATA / "templates"


def _profile_path() -> Path:
    return DATA / "profile.json"


def _read_profile(p: Path) -> Profile:
    try:
        return Profile.model_validate_json(p.read_text("utf-8"))
    except (OSError, ValidationError, ValueError) as e:
        raise HTTPException(422, f"{p.name} некорректен: {e}") from e


def load_profile(test: bool = False) -> Profile:
    """Test data only on request. Otherwise the user's own profile, or an empty one."""
    if test:
        return _read_profile(DATA / "profile.example.json")
    p = _profile_path()
    if p.exists():
        prof = _read_profile(p)
        # older versions copied the example into profile.json: that is not the user's data
        if prof.contacts.get("email") != "ivan.petrov@example.com":
            return prof
        return Profile(name="", settings=prof.settings)
    return Profile(name="")


def with_header(md: str, prof: Profile) -> str:
    """Name and contacts never come from the AI: saved fields first, then the profile."""
    mine = me.load(DATA)
    return me.set_header(md, mine.name or prof.name or "Ваше Имя", mine.contacts() or prof.contacts)


def llm_for(params: LLMParams) -> TracingLLM:
    if params.provider in ("gemini", "deepseek", "openrouter") and not (
        params.consent or S.llm_privacy_consent
    ):
        raise HTTPException(400, "Поставьте галочку согласия: текст уйдёт во внешний LLM.")
    try:
        return build_llm(params, S)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


# ------------------------------------------------------------------ config / profile


@app.get("/api/config")
def config() -> dict[str, Any]:
    prof = load_profile()
    return {
        "providers": providers_info(S),
        "settings": prof.settings.model_dump(),
        "templates": templates.list_templates(TPL_DIR),
        "name": prof.name,
    }


@app.get("/api/profile")
def get_profile() -> Any:
    return load_profile().model_dump(mode="json")


class MeReq(BaseModel):
    me: me.Me
    md: str = Field(default="", max_length=60000)


@app.get("/api/me")
def get_me() -> me.Me:
    return me.load(DATA)


@app.put("/api/me")
def put_me(body: MeReq) -> dict[str, str]:
    """Save the header once and put it into the current resume."""
    me.save(DATA, body.me)
    md = body.md
    if md.strip():
        md = me.set_header(md, body.me.name, body.me.contacts()) if body.me.contacts() else md
    return {"md": md}


@app.put("/api/profile")
def put_profile(body: dict[str, Any]) -> dict[str, Any]:
    try:
        prof = Profile.model_validate(body)
    except ValidationError as e:
        raise HTTPException(422, str(e)) from e
    DATA.mkdir(parents=True, exist_ok=True)
    _profile_path().write_text(prof.model_dump_json(indent=2), "utf-8")
    return {"ok": True}


# ------------------------------------------------------------------ generate / match


class GenReq(BaseModel):
    jd: str = Field(min_length=20, max_length=30000)
    job: JobAnalysis | None = None  # already analysed vacancy: skip the analysis step
    target: int = Field(default=80, ge=0, le=100)
    language: str = "auto"  # auto = language of the vacancy; or en / ru / de
    tailoring: Literal["aggressive", "moderate", "strict"] = "aggressive"
    llm: LLMParams = Field(default_factory=LLMParams)
    test: bool = False  # the 'test data' button: use the example profile


@app.post("/api/generate")
def generate(body: GenReq) -> dict[str, Any]:
    """Vacancy -> keywords -> Markdown CV -> match %. Also used by the 'regenerate' button."""
    return _generate(body, llm_for(body.llm))


@app.post("/api/generate/stream")
def generate_stream(body: GenReq) -> StreamingResponse:
    """Same as /api/generate, but reports each step as a JSON line."""
    llm = llm_for(body.llm)
    q: queue.Queue = queue.Queue()
    stopped = threading.Event()
    call = llm.complete
    names = {"analyze_job": "Разбираю вакансию", "gen_cv": "Пишу резюме"}

    def emit(msg: str, step: str = "") -> None:
        if stopped.is_set():
            raise RuntimeError("cancelled")
        q.put({"msg": msg, "step": step})

    def traced(task, schema, inputs):
        boost = inputs.get("mode") == "boost"
        label = "Добираю ключевые слова" if boost else names.get(task, task)
        emit(label + "…", task)
        start = time.monotonic()
        out = call(task, schema, inputs)
        emit(f"{label}: готово за {time.monotonic() - start:.1f} с")
        return out

    llm.complete = traced
    if hasattr(getattr(llm, "inner", None), "on_event"):
        llm.inner.on_event = emit

    def work() -> None:
        try:
            q.put({"result": _generate(body, llm)})
        except Exception as e:
            q.put({"error": str(getattr(e, "detail", e))})

    def lines():
        threading.Thread(target=work, daemon=True).start()
        try:
            while True:
                item = q.get()
                yield json.dumps(item, ensure_ascii=False) + "\n"
                if "result" in item or "error" in item:
                    break
        finally:
            stopped.set()  # окно закрыли: следующие запросы к ИИ не начинаем

    return StreamingResponse(lines(), media_type="application/x-ndjson")


def _generate(body: GenReq, llm: TracingLLM) -> dict[str, Any]:
    warnings: list[str] = []
    job = body.job
    if job is None:
        job, warnings = service.analyze(llm, body.jd)
    prof = load_profile(body.test)
    try:
        md, m, log, lang = service.generate_cv(
            llm, prof, job, body.jd, body.target, body.language, body.tailoring
        )
    except LLMError as e:
        raise HTTPException(502, f"LLM ({e.error_class}): {e}") from e
    md = with_header(md, prof)
    if not prof.experience:
        log.append(
            "Своего опыта в профиле нет: проверьте весь текст и замените [Компания], [Период]."
        )
    return {
        "job": dump(job),
        "md": md,
        "match": dump(m),
        "language": lang,
        "warnings": [*warnings, *log],
        "trace": llm.trace,
    }


class MatchReq(BaseModel):
    job: JobAnalysis
    md: str
    target: int = 80


@app.post("/api/match")
def match_(body: MatchReq) -> dict[str, Any]:
    m = match.score(body.job, body.md)
    _, warn = cvmd.parse(body.md)
    return {**dump(m), "target": body.target, "reached": m.score >= body.target, "warnings": warn}


@app.get("/api/templates")
def list_tpl() -> list[dict[str, Any]]:
    return templates.list_templates(TPL_DIR)


class ParseReq(BaseModel):
    md: str = Field(max_length=60000)


@app.post("/api/parse")
def parse_md(body: ParseReq) -> dict[str, Any]:
    """Markdown -> editable structure. Unrecognised sections are returned as is."""
    md = cvmd.normalize(body.md)
    doc, _ = cvmd.parse(md)
    blocks = re.split(r"(?m)^(?=##\s)", md)[1:]
    doc["rest"] = [b.strip() for b in blocks if not cvmd._section_of(b.split("\n")[0][2:])]
    return doc


class RefineReq(BaseModel):
    test: bool = False
    md: str = Field(min_length=10, max_length=60000)
    jd: str = Field(min_length=20, max_length=30000)
    job: JobAnalysis
    target: int = Field(default=80, ge=0, le=100)
    language: str = "auto"
    tailoring: Literal["aggressive", "moderate", "strict"] = "aggressive"
    llm: LLMParams = Field(default_factory=LLMParams)


@app.post("/api/refine")
def refine(body: RefineReq) -> dict[str, Any]:
    """Send the hand-edited Markdown back to the AI."""
    llm = llm_for(body.llm)
    lang = service.resolve_language(body.language, body.job)
    prof = load_profile(body.test)
    try:
        md = service._call(
            llm,
            prof,
            body.job,
            body.jd,
            body.target,
            lang,
            body.tailoring,
            "refine",
            body.md,
            match.score(body.job, body.md).missing,
        )
    except LLMError as e:
        raise HTTPException(502, f"LLM ({e.error_class}): {e}") from e
    md = with_header(md, prof)
    return {
        "md": md,
        "match": dump(match.score(body.job, md)),
        "language": lang,
        "trace": llm.trace,
    }


class AiReq(BaseModel):
    jd: str = Field(min_length=20, max_length=30000)
    wishes: str = Field(default="", max_length=3000)
    llm: LLMParams = Field(default_factory=LLMParams)


class Block(BaseModel):
    id: str
    text: str


class Blocks(BaseModel):
    items: list[Block]


class Letter(BaseModel):
    text: str


class BlocksReq(AiReq):
    blocks: list[Block] = Field(min_length=1, max_length=30)


class LetterReq(AiReq):
    md: str = Field(min_length=10, max_length=60000)
    draft: str = Field(default="", max_length=10000)


def _ask(body: AiReq, task: str, schema: type, prompt: str, **inputs: Any) -> Any:
    llm = llm_for(body.llm)
    try:
        return llm.complete(
            task,
            schema,
            {
                "prompt_text": prompt,
                "job_description": body.jd,
                "user_wishes": body.wishes,
                **inputs,
            },
        )
    except LLMError as e:
        raise HTTPException(502, f"LLM ({e.error_class}): {e}") from e


@app.post("/api/blocks")
def rework_blocks(body: BlocksReq) -> Blocks:
    return _ask(
        body,
        "rework_blocks",
        Blocks,
        prompts.REWORK_BLOCKS,
        blocks=[b.model_dump() for b in body.blocks],
    )


@app.post("/api/letter")
def letter(body: LetterReq) -> Letter:
    return _ask(
        body,
        "cover_letter",
        Letter,
        prompts.COVER_LETTER,
        resume_md=body.md,
        current_draft=body.draft,
    )


class LetterPdfReq(BaseModel):
    md: str = Field(max_length=60000)
    text: str = Field(min_length=1, max_length=10000)
    template: str = "classic"


def _own_header(md: str) -> str:
    """Saved header wins in every template and PDF."""
    mine = me.load(DATA)
    if not (mine.name or mine.contacts()):
        return md
    doc, _ = cvmd.parse(md)
    return me.set_header(md, mine.name, {**doc["contacts"], **mine.contacts()})


@app.post("/api/letter/pdf")
def letter_pdf(body: LetterPdfReq) -> Response:
    """The letter uses the header and styles of the chosen resume template."""
    doc, _ = cvmd.parse(_own_header(body.md))
    tpl = templates.get_template(TPL_DIR, body.template)
    html = render.render_html(tpl, doc)
    style = html.split("<body>")[0]
    esc = markupsafe.escape
    br = markupsafe.Markup("<br/>")
    paragraphs = "".join(
        f'<p style="margin:0 0 9pt 0;text-align:left">{esc(p).replace(chr(10), br)}</p>'
        for p in body.text.split("\n\n")
        if p.strip()
    )
    page = (
        f'{style}<body><h1>{esc(doc["name"])}</h1><p class="c">'
        f"{esc(' · '.join(doc['contacts'].values()))}</p><hr/>"
        f'<div style="margin-top:14pt">{paragraphs}</div></body></html>'
    )
    pdf, _ = render.html_to_pdf(page, 2, 48)
    return Response(pdf, media_type="application/pdf")


class ImportTplReq(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    html: str = Field(min_length=20, max_length=200000)
    auto: bool = False  # True = AI converts arbitrary HTML into a template with placeholders
    llm: LLMParams = Field(default_factory=LLMParams)


@app.post("/api/templates/import")
def import_tpl(body: ImportTplReq) -> dict[str, Any]:
    src, notes = body.html, ""
    if body.auto:
        llm = llm_for(body.llm)
        try:
            out = llm.complete(
                "adapt_template", TemplateOut,
                {"prompt_text": prompts.ADAPT_TEMPLATE, "source_html": body.html[:60000]},
            )  # fmt: skip
        except LLMError as e:
            raise HTTPException(502, f"LLM ({e.error_class}): {e}") from e
        src, notes = out.template, out.notes
    try:  # must compile and render with sample data
        sample, _ = cvmd.parse(cvmd.SAMPLE_MD)
        render.html_to_pdf(render.render_html(src, sample), 3)
    except Exception as e:
        raise HTTPException(400, f"Шаблон не отрисовался: {e}") from e
    tid = templates.save_template(TPL_DIR, body.name, src)
    return {"id": tid, "notes": notes, "templates": templates.list_templates(TPL_DIR)}


@app.delete("/api/templates/{tid}")
def del_tpl(tid: str) -> dict[str, Any]:
    if not templates.delete_template(TPL_DIR, tid):
        raise HTTPException(404, "Можно удалять только импортированные шаблоны")
    return {"templates": templates.list_templates(TPL_DIR)}


class PdfReq(BaseModel):
    md: str = Field(min_length=10, max_length=60000)
    template: str = "classic"
    lang: str = "en"
    max_pages: int = Field(default=2, ge=1, le=3)


@app.post("/api/render/preview")
def preview(body: PdfReq) -> dict[str, Any]:
    pdf = render_pdf(body).body
    with pymupdf.open(stream=pdf, filetype="pdf") as d:
        return {
            "pages": [base64.b64encode(p.get_pixmap(dpi=90).tobytes("png")).decode() for p in d]
        }


@app.post("/api/render/pdf")
def render_pdf(body: PdfReq) -> Response:
    try:
        src = templates.get_template(TPL_DIR, body.template)
    except KeyError as e:
        raise HTTPException(404, f"Шаблон не найден: {body.template}") from e
    doc, _ = cvmd.parse(_own_header(body.md), body.lang if body.lang in service.LANGS else "en")
    if not doc["name"]:
        raise HTTPException(400, "В резюме нет имени: первая строка должна быть «# Имя Фамилия».")
    meta = render.template_meta(src)
    try:
        pdf, pages = render.html_to_pdf(
            render.render_html(src, doc), body.max_pages, int(meta.get("margin", 40))
        )
    except Exception as e:
        raise HTTPException(400, f"Ошибка рендера шаблона: {e}") from e
    base = (doc["name"] or "cv").replace(" ", "_")
    ascii_name = re.sub(r"[^A-Za-z0-9_.-]", "", base) or "cv"
    cd = f"attachment; filename=\"{ascii_name}.pdf\"; filename*=UTF-8''{quote(base)}.pdf"
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"X-Pages": str(pages), "Content-Disposition": cd,
                 "Access-Control-Expose-Headers": "X-Pages, Content-Disposition"},
    )  # fmt: skip


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


_FRONT = ROOT / "frontend"
if _FRONT.is_dir():
    app.mount("/ui", StaticFiles(directory=_FRONT, html=True), name="ui")


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse("/ui/")
