"""Core logic: vacancy analysis, block generation, match boosting."""

from typing import Any

from app import match, prompts
from app.gateway.base import LLMError
from app.models import Block, BlockOut, JobAnalysis, MatchResult, Profile
from app.textfmt import FORMAT_HELP, kind_of


def blocks_text(blocks: list[Block]) -> str:
    return "\n".join(b.text for b in blocks if b.text.strip())


def resolve_language(p: Profile, job: JobAnalysis) -> str:
    lang = p.settings.language
    return (job.language or "en") if lang == "auto" else lang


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


def generate_block(
    llm: Any,
    profile: Profile,
    job: JobAnalysis,
    jd: str,
    blocks: list[Block],
    key: str,
    mode: str = "generate",
    instruction: str = "",
    target: int | None = None,
    missing: list[str] | None = None,
) -> str:
    cur = next((b for b in blocks if b.key == key), None)
    current = cur.text if cur else ""
    if missing is None:
        missing = match.score(job, blocks_text(blocks)).missing
    p = prompts.GEN_BLOCK.replace("{language}", resolve_language(profile, job)).replace(
        "{tailoring}", prompts.TAILORING[profile.settings.tailoring]
    )
    others = {b.key: b.text[:600] for b in blocks if b.key != key and b.text.strip()}
    out = llm.complete(
        f"gen_{kind_of(key)}",
        BlockOut,
        {
            "prompt_text": p,
            "block_key": key,
            "block_format": FORMAT_HELP[kind_of(key)],
            "mode": mode,
            "instruction": instruction,
            "current_text": current,
            "profile": profile.model_dump(mode="json", exclude={"settings"}),
            "job": job.model_dump(mode="json"),
            "vacancy_excerpt": jd[:4000],
            "target_match": target if target is not None else profile.settings.target_match,
            "missing_keywords": missing[:20],
            "other_blocks": others,
        },
    )
    return out.text.strip()


def generate_all(
    llm: Any,
    profile: Profile,
    job: JobAnalysis,
    jd: str,
    blocks: list[Block],
    target: int,
    overwrite: bool = False,
    boost_rounds: int = 2,
) -> tuple[list[Block], MatchResult, list[str]]:
    """Fill empty (or all unlocked, if overwrite) blocks, then boost until match >= target."""
    log: list[str] = []

    def run(b: Block, mode: str, missing: list[str] | None = None) -> None:
        try:
            b.text = generate_block(llm, profile, job, jd, blocks, b.key, mode, "", target, missing)
        except (LLMError, ValueError) as e:
            log.append(f"{b.title}: {e}")

    # header first (so other blocks see the title), then the rest
    for b in sorted(blocks, key=lambda x: x.key != "header"):
        if b.locked or (b.text.strip() and not overwrite):
            continue
        run(b, "generate")

    m = match.score(job, blocks_text(blocks))
    for n in range(boost_rounds):
        if m.score >= target or not m.missing:
            break
        log.append(f"Совпадение {m.score}% < {target}%: добираю ключевые слова (раунд {n + 1}).")
        for b in blocks:
            boostable = b.key in ("skills", "summary") or b.key.startswith("exp_")
            if b.locked or not boostable:
                continue
            run(b, "boost", m.missing)
        m = match.score(job, blocks_text(blocks))
    return blocks, m, log
