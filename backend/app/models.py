"""Pydantic models: profile (your fixed skills/theses), job analysis, blocks."""

from typing import Any, Literal

from pydantic import BaseModel, Field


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
