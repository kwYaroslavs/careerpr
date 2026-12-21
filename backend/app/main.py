"""FastAPI app. Stateless except: data/profile.json and data/templates/ (imported templates)."""

import json
import re
import shutil
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from app import cvmd, match, prompts, render, service, templates
from app.config import ROOT, get_settings
from app.gateway.base import LLMError
from app.gateway.factory import TracingLLM, build_llm, providers_info
from app.models import JobAnalysis, LLMParams, Profile, TemplateOut, dump

app = FastAPI(title="CareerPR", version="0.3.0")
S = get_settings()
DATA: Path = S.data_dir
TPL_DIR = DATA / "templates"


def _profile_path() -> Path:
    DATA.mkdir(parents=True, exist_ok=True)
    p = DATA / "profile.json"
    if not p.exists():
        ex = DATA / "profile.example.json"
        if ex.exists():
            shutil.copy(ex, p)
    return p


def load_profile() -> Profile:
    p = _profile_path()
    if not p.exists():
        raise HTTPException(404, "data/profile.json не найден")
    try:
        return Profile.model_validate_json(p.read_text("utf-8"))
    except (ValidationError, ValueError) as e:
        raise HTTPException(422, f"profile.json некорректен: {e}") from e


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
    return json.loads(_profile_path().read_text("utf-8"))


@app.put("/api/profile")
def put_profile(body: dict[str, Any]) -> dict[str, Any]:
    try:
        prof = Profile.model_validate(body)
    except ValidationError as e:
        raise HTTPException(422, str(e)) from e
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


@app.post("/api/generate")
def generate(body: GenReq) -> dict[str, Any]:
    """Vacancy -> keywords -> Markdown CV -> match %. Also used by the 'regenerate' button."""
    llm = llm_for(body.llm)
    warnings: list[str] = []
    job = body.job
    if job is None:
        job, warnings = service.analyze(llm, body.jd)
    try:
        md, m, log, lang = service.generate_cv(
            llm, load_profile(), job, body.jd, body.target, body.language, body.tailoring
        )
    except LLMError as e:
        raise HTTPException(502, f"LLM ({e.error_class}): {e}") from e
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


@app.post("/api/render/pdf")
def render_pdf(body: PdfReq) -> Response:
    try:
        src = templates.get_template(TPL_DIR, body.template)
    except KeyError as e:
        raise HTTPException(404, f"Шаблон не найден: {body.template}") from e
    doc, _ = cvmd.parse(body.md, body.lang if body.lang in service.LANGS else "en")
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
