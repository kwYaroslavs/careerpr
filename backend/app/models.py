"""Pydantic models: profile (your fixed skills/theses), job analysis, blocks."""

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


def _first(d: dict, *keys: str, default: Any = "") -> Any:
    for k in keys:
        if d.get(k):
            return d[k]
    return default


def _norm_exp(e: Any) -> Any:
    if not isinstance(e, dict):
        return e
    bullets = _first(
        e, "bullets", "achievements", "highlights", "responsibilities", "facts", "items", default=[]
    )
    if isinstance(bullets, str):
        bullets = [bullets]
    bullets = [b.get("text", "") if isinstance(b, dict) else str(b) for b in bullets]
    period = _first(e, "period", "dates", "years")
    if not period and (e.get("start") or e.get("end")):
        period = f"{e.get('start', '')} – {e.get('end', '') or 'Present'}"
    return {
        "role": str(_first(e, "role", "title", "position", "job_title")),
        "company": str(_first(e, "company", "employer", "organization")),
        "period": str(period),
        "location": str(e.get("location", "")),
        "bullets": [b for b in bullets if b],
    }


def _norm_edu(e: Any) -> Any:
    if isinstance(e, str):  # "BSc Computer Science, KPI University, 2014"
        p = [x.strip() for x in e.split(",")]
        return {
            "degree": p[0],
            "institution": p[1] if len(p) > 1 else "",
            "period": ", ".join(p[2:]),
        }
    if isinstance(e, dict):
        return {
            "degree": str(_first(e, "degree", "title", "name", "program")),
            "institution": str(_first(e, "institution", "school", "university")),
            "period": str(_first(e, "period", "years", "year", "dates")),
        }
    return e


def normalize_profile(d: Any) -> Any:
    """Accept older/looser profile.json shapes (dict theses, string education, ...)."""
    if not isinstance(d, dict):
        return d
    d = dict(d)
    if isinstance(d.get("theses"), list):
        d["theses"] = [t.get("text", "") if isinstance(t, dict) else str(t) for t in d["theses"]]
    sk = d.get("skills")
    if isinstance(sk, list):
        items = [x.get("name") or x.get("text", "") if isinstance(x, dict) else str(x) for x in sk]
        d["skills"] = {"Skills": [i for i in items if i]}
    elif isinstance(sk, dict):
        d["skills"] = {
            g: [
                str(i.get("name", i)) if isinstance(i, dict) else str(i)
                for i in (v if isinstance(v, list) else [v])
            ]
            for g, v in sk.items()
        }
    if isinstance(d.get("experience"), list):
        d["experience"] = [_norm_exp(e) for e in d["experience"]]
    if isinstance(d.get("education"), list):
        d["education"] = [_norm_edu(e) for e in d["education"]]
    if isinstance(d.get("extras"), list):
        d["extras"] = [
            str(x.get("text", x)) if isinstance(x, dict) else str(x) for x in d["extras"]
        ]
    if d.get("years_experience") is not None:
        d["years_experience"] = str(d["years_experience"])
    return d


class Exp(BaseModel):
    role: str
    company: str
    period: str = ""
    location: str = ""
    bullets: list[str] = Field(default_factory=list)


class Edu(BaseModel):
    degree: str
    institution: str
    period: str = ""


class UserSettings(BaseModel):
    target_match: int = Field(default=80, ge=0, le=100)
    tailoring: Literal["aggressive", "moderate", "strict"] = "aggressive"
    language: str = "auto"  # auto = language of the vacancy; or "ru" / "en" / "de"
    max_pages: int = Field(default=2, ge=1, le=3)
    template: str = "classic"


class Profile(BaseModel):
    """Everything here is YOUR input. The AI picks, reorders and rephrases it per vacancy."""

    name: str
    contacts: dict[str, str] = Field(default_factory=dict)
    title_variants: list[str] = Field(default_factory=list)
    years_experience: str = ""
    theses: list[str] = Field(default_factory=list)  # main claims, usable for any vacancy
    skills: dict[str, list[str]] = Field(default_factory=dict)  # group -> items
    experience: list[Exp] = Field(default_factory=list)
    education: list[Edu] = Field(default_factory=list)
    extras: list[str] = Field(default_factory=list)  # languages, certificates, ...
    settings: UserSettings = Field(default_factory=UserSettings)

    @model_validator(mode="before")
    @classmethod
    def _lenient(cls, v: Any) -> Any:
        return normalize_profile(v)


class JobAnalysis(BaseModel):
    title: str = ""
    company: str = ""
    seniority: str = ""
    language: str = "en"  # language of the vacancy text: ru | en | de ...
    must: list[str] = Field(default_factory=list)  # keywords/skills that are required
    nice: list[str] = Field(default_factory=list)  # nice-to-have keywords
    responsibilities: list[str] = Field(default_factory=list)


class Block(BaseModel):
    key: str  # header | summary | skills | exp_0.. | education | extras
    title: str
    text: str = ""
    locked: bool = False  # locked = "approved": bulk generation never touches it


class BlockOut(BaseModel):
    text: str


class TemplateOut(BaseModel):
    template: str
    notes: str = ""


class LLMParams(BaseModel):
    provider: str = "fake"
    model: str = ""
    api_key: str = Field(default="", repr=False)
    consent: bool = False


class MatchResult(BaseModel):
    score: int
    must_score: int
    nice_score: int
    covered: list[str]
    missing: list[str]
    missing_must: list[str]


def dump(x: Any) -> Any:
    return x.model_dump(mode="json") if hasattr(x, "model_dump") else x
