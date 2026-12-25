"""Header of the resume (name, contacts): typed once, kept in data/me.json,
same for every template.
"""

import json
from pathlib import Path

from pydantic import BaseModel

from app import cvmd


class Me(BaseModel):
    name: str = ""
    phone: str = ""
    email: str = ""
    city: str = ""
    country: str = ""
    linkedin: str = ""
    github: str = ""

    def contacts(self) -> dict[str, str]:
        place = ", ".join(x.strip() for x in (self.city, self.country) if x.strip())
        items = {"email": self.email, "phone": self.phone, "location": place,
                 "linkedin": self.linkedin, "github": self.github}  # fmt: skip
        return {k: v.strip() for k, v in items.items() if v.strip()}


def load(data: Path) -> Me:
    try:
        return Me.model_validate(json.loads((data / "me.json").read_text("utf-8")))
    except (OSError, ValueError):
        return Me()


def save(data: Path, me: Me) -> None:
    data.mkdir(parents=True, exist_ok=True)
    (data / "me.json").write_text(me.model_dump_json(indent=2), "utf-8")


def set_header(md: str, name: str, contacts: dict[str, str]) -> str:
    """Replace name and contacts of a Markdown CV; the title and all sections stay."""
    md = cvmd.normalize(md)
    doc, _ = cvmd.parse(md)
    at = md.find("\n## ")
    out = [f"# {name or doc['name']}"]
    if doc["title"]:
        out.append(f"**{doc['title']}**")
    if contacts:
        out.append(" · ".join(contacts.values()))
    return "\n".join(out) + "\n" + (md[at:] if at >= 0 else "")
