"""FastAPI app. Stateless except: data/profile.json and data/templates/ (imported templates)."""

import json
import re
import shutil
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from app import match, prompts, render, service, templates
from app.config import ROOT, get_settings
from app.gateway.base import LLMError
from app.gateway.factory import TracingLLM, build_llm, providers_info
from app.models import (
    Block,
    JobAnalysis,
    LLMParams,
    Profile,
    TemplateOut,
    UserSettings,
    dump,
)
from app.textfmt import init_blocks

app = FastAPI(title="CareerPR", version="0.2.0")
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
        "blocks": dump(init_blocks(prof)),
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
    return {"ok": True, "blocks": dump(init_blocks(prof))}


@app.put("/api/settings")
def put_settings(body: UserSettings) -> dict[str, bool]:
    prof = load_profile()
    prof.settings = body
    _profile_path().write_text(prof.model_dump_json(indent=2), "utf-8")
    return {"ok": True}


# ------------------------------------------------------------------ analysis / match


class AnalyzeReq(BaseModel):
    jd: str = Field(min_length=20, max_length=30000)
    llm: LLMParams = Field(default_factory=LLMParams)


@app.post("/api/analyze")
def analyze(body: AnalyzeReq) -> dict[str, Any]:
    llm = llm_for(body.llm)
    job, warnings = service.analyze(llm, body.jd)
    return {"job": dump(job), "warnings": warnings, "trace": llm.trace}


class MatchReq(BaseModel):
    job: JobAnalysis
    blocks: list[Block]
    target: int = 80


@app.post("/api/match")
def match_(body: MatchReq) -> dict[str, Any]:
    m = match.score(body.job, service.blocks_text(body.blocks))
    return {**dump(m), "target": body.target, "reached": m.score >= body.target}


# ------------------------------------------------------------------ blocks


class GenBlockReq(BaseModel):
    jd: str
    job: JobAnalysis
    blocks: list[Block]
    key: str
    mode: str = "generate"  # generate | rewrite | extend | boost
    instruction: str = ""
    target: int = 80
    llm: LLMParams = Field(default_factory=LLMParams)


@app.post("/api/blocks/generate")
def gen_block(body: GenBlockReq) -> dict[str, Any]:
    llm = llm_for(body.llm)
    try:
        text = service.generate_block(
            llm, load_profile(), body.job, body.jd, body.blocks, body.key,
            body.mode, body.instruction, body.target,
        )  # fmt: skip
    except LLMError as e:
        raise HTTPException(502, f"LLM ({e.error_class}): {e}") from e
    except (KeyError, IndexError) as e:
        raise HTTPException(400, f"Неизвестный блок: {body.key}") from e
    blocks = [b.model_copy(update={"text": text}) if b.key == body.key else b for b in body.blocks]
    m = match.score(body.job, service.blocks_text(blocks))
    return {"text": text, "match": dump(m), "trace": llm.trace}


class GenAllReq(BaseModel):
    jd: str
    job: JobAnalysis
    blocks: list[Block]
    target: int = 80
    overwrite: bool = False
    boost_rounds: int = Field(default=2, ge=0, le=4)
    llm: LLMParams = Field(default_factory=LLMParams)


@app.post("/api/blocks/generate-all")
def gen_all(body: GenAllReq) -> dict[str, Any]:
    llm = llm_for(body.llm)
    blocks, m, log = service.generate_all(
        llm, load_profile(), body.job, body.jd, body.blocks, body.target,
        body.overwrite, body.boost_rounds,
    )  # fmt: skip
    return {"blocks": dump(blocks), "match": dump(m), "log": log, "trace": llm.trace}


# ------------------------------------------------------------------ text review / templates / pdf


class DocReq(BaseModel):
    blocks: list[Block]
    lang: str = "en"


@app.post("/api/preview-text")
def preview_text(body: DocReq) -> dict[str, Any]:
    doc, warn = render.build_document(body.blocks, body.lang)
    return {"text": render.to_text(doc), "warnings": warn}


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
        sample, _ = render.build_document(
            [
                Block(key="header", title="h", text="A B\nTitle\nemail: a@b.c"),
                Block(key="skills", title="s", text="Core: a, b"),
                Block(key="exp_0", title="e", text="Dev | Co | 2020 | X\n- did"),
            ]
        )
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
    blocks: list[Block]
    template: str = "classic"
    lang: str = "en"
    max_pages: int = Field(default=2, ge=1, le=3)
    text_reviewed: bool = False  # the PDF is refused until the text was explicitly approved


@app.post("/api/render/pdf")
def render_pdf(body: PdfReq) -> Response:
    if not body.text_reviewed:
        raise HTTPException(400, "Сначала проверьте текст и подтвердите его галочкой.")
    try:
        src = templates.get_template(TPL_DIR, body.template)
    except KeyError as e:
        raise HTTPException(404, f"Шаблон не найден: {body.template}") from e
    doc, _ = render.build_document(body.blocks, body.lang)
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
