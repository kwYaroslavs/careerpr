"""Offline provider: no AI, builds the CV from the profile."""

from typing import Any

from app import cvmd, match


class OfflineLLM:
    name = model = "offline"

    def complete(self, task: str, schema: type, inputs: dict[str, Any]) -> Any:
        if task == "analyze_job":
            return match.heuristic_analysis(str(inputs["job_description"]))
        if task == "rework_blocks":
            return schema(items=inputs["blocks"])
        if task == "cover_letter":
            name = str(inputs["resume_md"]).split("\n")[0].lstrip("# ")
            return schema(
                text=inputs.get("current_draft")
                or (
                    "Dear Hiring Team,\n\nI am applying for this position.\n\n"
                    f"Best regards,\n{name}"
                )
            )
        if task == "adapt_template":
            return schema(template=inputs["source_html"], notes="offline: без изменений")
        if inputs.get("current_md"):
            return schema(text=inputs["current_md"])
        p, job = inputs["profile"], inputs["job"]
        jobs = [
            {**e, "role": e.get("role") or e.get("title", ""), "bullets": e.get("bullets") or []}
            for e in p.get("experience", [])
        ]
        skills = p.get("skills") or {}
        if isinstance(skills, list):
            skills = {"Skills": skills}
        summary, title = " ".join(p.get("theses") or []), job.get("title") or p.get("title", "")
        if not jobs:  # empty profile: the vacancy is the only source
            words = [*job.get("must", []), *job.get("nice", [])]
            skills = {"Skills": words} if words else {}
            summary = f"{title}: {', '.join(words[:6])}."
            jobs = [{"role": title, "company": "[Компания]", "period": "[Период]",
                     "bullets": [f"Работа с {w}" for w in words[:4]]}]  # fmt: skip
        return schema(
            text=cvmd.build_md(
                name=p.get("name", ""),
                title=title,
                contacts=p.get("contacts") or {},
                summary=summary,
                skills=skills,
                experience=jobs,
                education=p.get("education") or [],
                extras=p.get("extras") or [],
                lang=inputs.get("language", "en"),
            )
        )
