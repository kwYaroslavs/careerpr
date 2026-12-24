"""Core logic: vacancy analysis, one-shot Markdown CV generation, match boosting."""

from typing import Any

from app import cvmd, match, prompts
from app.gateway.base import LLMError
from app.models import CvOut, JobAnalysis, MatchResult, Profile

LANGS = ("en", "ru", "de")


def resolve_language(setting: str, job: JobAnalysis) -> str:
    lang = (job.language or "en") if setting == "auto" else setting
    return lang if lang in LANGS else "en"


def analyze(llm: Any, jd: str) -> tuple[JobAnalysis, list[str]]:
    warnings: list[str] = []
    try:
        job = llm.complete(
            "analyze_job",
            JobAnalysis,
            {"prompt_text": prompts.ANALYZE_JOB, "job_description": jd[:12000]},
        )
        if not (job.must or job.nice):
            raise LLMError("invalid_json", "no keywords returned")
    except LLMError as e:
        warnings.append(f"ИИ не смог разобрать вакансию ({e}); использован простой разбор.")
        job = match.heuristic_analysis(jd)
    return job, warnings


def _call(
    llm: Any,
    profile: Profile,
    job: JobAnalysis,
    jd: str,
    target: int,
    lang: str,
    tailoring: str,
    mode: str,
    current_md: str = "",
    missing: list[str] | None = None,
) -> str:
    labels = prompts.LABELS[lang]
    prompt = prompts.GEN_CV.replace("{language}", lang).replace(
        "{tailoring}", prompts.TAILORING[tailoring]
    )
    out = llm.complete(
        "gen_cv",
        CvOut,
        {
            "prompt_text": prompt,
            "md_format": cvmd.FORMAT_HELP.format(**labels),
            "mode": mode,
            "current_md": current_md,
            "profile": profile.model_dump(mode="json", exclude={"settings"}),
            "job": job.model_dump(mode="json"),
            "vacancy_excerpt": jd[:4000],
            "target_match": target,
            "missing_keywords": (missing or [])[:20],
            "language": lang,
        },
    )
    return cvmd.clean_md(out.text)


def generate_cv(
    llm: Any,
    profile: Profile,
    job: JobAnalysis,
    jd: str,
    target: int,
    language: str = "auto",
    tailoring: str = "aggressive",
    boost_rounds: int = 2,
) -> tuple[str, MatchResult, list[str], str]:
    """Write the whole CV, then boost it until match >= target. Returns (md, match, log, lang)."""
    lang = resolve_language(language, job)
    log: list[str] = []
    md = _call(llm, profile, job, jd, target, lang, tailoring, "generate")
    m = match.score(job, md)
    for n in range(boost_rounds):
        if m.score >= target or not m.missing:
            break
        log.append(f"Совпадение {m.score}% < {target}%: добираю ключевые слова (раунд {n + 1}).")
        try:
            md = _call(llm, profile, job, jd, target, lang, tailoring, "boost", md, m.missing)
        except LLMError as e:
            log.append(f"Добор не удался ({e}); оставлен предыдущий вариант.")
            break
        m = match.score(job, md)
    if m.score < target and tailoring != "strict":
        md, m, added = top_up(job, md, target, lang)
        if added:
            log.append("Для цели добавлены в навыки, проверьте, что владеете: " + ", ".join(added))
    return md, m, log, lang


def top_up(job: JobAnalysis, md: str, target: int, lang: str) -> tuple[str, MatchResult, list[str]]:
    """Last resort: add just enough missing keywords to the skills section to reach target."""
    label = {"ru": "Ключевые", "de": "Schlüsselkompetenzen"}.get(lang, "Key skills")
    lines = md.rstrip().split("\n")
    at = next(
        (
            i
            for i, x in enumerate(lines)
            if x.startswith("## ") and cvmd._section_of(x[3:]) == "skills"
        ),
        None,
    )
    if at is None:
        lines += ["", f"## {prompts.LABELS[lang]['skills']}"]
        at = len(lines) - 1
    m = match.score(job, md)
    added: list[str] = []
    out = md
    for word in list(m.missing):
        if m.score >= target:
            break
        added.append(word)
        row = f"- **{label}:** {', '.join(added)}"
        out = "\n".join([*lines[: at + 1], row, *lines[at + 1 :]]) + "\n"
        m = match.score(job, out)
    return out, m, added
