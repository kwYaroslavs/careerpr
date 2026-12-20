"""Offline provider: no AI, deterministic. Lets you test the whole flow without a key.

It builds blocks straight from the profile and weaves vacancy keywords in (aggressive-style).
"""

from typing import Any, TypeVar

from pydantic import BaseModel

from app.match import heuristic_analysis
from app.models import BlockOut, JobAnalysis, Profile, TemplateOut
from app.textfmt import (
    format_education,
    format_exp,
    format_extras,
    format_header,
    format_skills,
)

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
        return schema.model_validate(BlockOut(text=self._block(inputs)))

    @staticmethod
    def _block(i: dict[str, Any]) -> str:
        p = Profile.model_validate(i["profile"])
        job = JobAnalysis.model_validate(i.get("job") or {})
        key, current, mode = i["block_key"], i.get("current_text", ""), i.get("mode", "generate")
        missing: list[str] = list(i.get("missing_keywords") or [])
        terms = [*job.must, *job.nice]
        if key == "header":
            title = job.title or (p.title_variants[0] if p.title_variants else "")
            return format_header(p.name, title, p.contacts)
        if key == "summary":
            yrs = p.years_experience or "10+ years"
            top = ", ".join(terms[:6])
            base = (
                f"{job.seniority or 'Senior'} specialist with {yrs} of experience. "
                f"{' '.join(p.theses[:2])} Hands-on with {top}."
            )
            if missing:
                base += f" Also experienced in {', '.join(missing[:6])}."
            return (current + " " + base).strip() if mode == "extend" else base
        if key == "skills":
            groups = {g: list(v) for g, v in p.skills.items()}
            extra = [t for t in dict.fromkeys([*missing, *terms]) if t]
            have = " ".join(" ".join(v) for v in groups.values()).lower()
            groups["Vacancy stack"] = [t for t in extra if t.lower() not in have][:14] or ["—"]
            return format_skills(groups)
        if key.startswith("exp_"):
            e = p.experience[int(key[4:])]
            bullets = list(e.bullets)
            if missing:
                bullets.append(f"Worked with {', '.join(missing[:5])} in day-to-day delivery.")
            if mode == "extend" and current:
                return current + "\n- " + (bullets[-1] if bullets else "Extra achievement")
            return format_exp(e, bullets)
        if key == "education":
            return format_education(p.education)
        if key == "extras":
            return format_extras(p.extras)
        return current
