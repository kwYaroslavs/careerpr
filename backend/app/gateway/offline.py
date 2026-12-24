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
        return schema(
            text=cvmd.build_md(
                name=p.get("name", ""),
                title=job.get("title") or p.get("title", ""),
                contacts=p.get("contacts") or {},
                summary=" ".join(p.get("theses") or []),
                skills=skills,
                experience=jobs,
                education=p.get("education") or [],
                extras=p.get("extras") or [],
                lang=inputs.get("language", "en"),
            )
        )
