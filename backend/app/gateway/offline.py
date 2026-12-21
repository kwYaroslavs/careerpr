"""Offline provider: no AI, deterministic. Lets you test the whole flow without a key.

It builds the Markdown CV straight from the profile and weaves vacancy keywords
in (aggressive-style).
"""

from typing import Any, TypeVar

from pydantic import BaseModel

from app import cvmd
from app.match import heuristic_analysis
from app.models import CvOut, JobAnalysis, Profile, TemplateOut

T = TypeVar("T", bound=BaseModel)


class OfflineLLM:
    def complete(self, task: str, schema: type[T], inputs: dict[str, Any]) -> T:
        if task == "analyze_job":
            return schema.model_validate(heuristic_analysis(str(inputs.get("job_description", ""))))
        if task == "adapt_template":
            html = str(inputs.get("source_html", ""))
            return schema.model_validate(
                TemplateOut(template=html, notes="Offline mode: template saved as is.")
            )
        return schema.model_validate(CvOut(text=self._cv(inputs)))

    @staticmethod
    def _cv(i: dict[str, Any]) -> str:
        p = Profile.model_validate(i["profile"])
        job = JobAnalysis.model_validate(i.get("job") or {})
        missing: list[str] = list(i.get("missing_keywords") or [])
        terms = [*job.must, *job.nice]
        title = job.title or (p.title_variants[0] if p.title_variants else "")

        yrs = p.years_experience or "10+ years"
        summary = (
            f"{job.seniority or 'Senior'} specialist with {yrs} of experience. "
            f"{' '.join(p.theses[:2])} Hands-on with {', '.join(terms[:6])}."
        )
        if missing:
            summary += f" Also experienced in {', '.join(missing[:6])}."

        skills = {g: list(v) for g, v in p.skills.items()}
        have = " ".join(" ".join(v) for v in skills.values()).lower()
        extra = [t for t in dict.fromkeys([*missing, *terms]) if t and t.lower() not in have]
        skills["Vacancy stack"] = extra[:14] or ["—"]

        exp = []
        for e in p.experience:
            bullets = list(e.bullets)
            if missing:
                bullets.append(f"Worked with {', '.join(missing[:5])} in day-to-day delivery.")
            exp.append({**e.model_dump(), "bullets": bullets})

        return cvmd.build_md(
            name=p.name,
            title=title,
            contacts=p.contacts,
            summary=summary,
            skills=skills,
            experience=exp,
            education=[e.model_dump() for e in p.education],
            extras=p.extras,
            lang=str(i.get("language") or "en"),
        )
