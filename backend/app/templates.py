"""Template store: built-in (read-only) + imported (data/templates)."""

import re
from pathlib import Path

from app.render import template_meta

BUILTIN = Path(__file__).parent / "templates_builtin"
# только эти встроенные показываются, даже если в папке остались старые файлы
SHOWN = ("classic", "watson", "miller", "young", "davis", "mehta")
# only these are offered, even if old files stay in the folder after unpacking over an old copy
SHOWN = ("classic", "watson", "miller", "young")


def _dirs(user_dir: Path) -> list[tuple[Path, bool]]:
    user_dir.mkdir(parents=True, exist_ok=True)
    return [(BUILTIN, True), (user_dir, False)]


def list_templates(user_dir: Path) -> list[dict]:
    out = []
    for d, builtin in _dirs(user_dir):
        for f in sorted(d.glob("*.html")):
            if builtin and f.stem not in SHOWN:
                continue
            if builtin and f.stem not in SHOWN:
                continue
            out.append(
                {
                    "id": f.stem,
                    "title": template_meta(f.read_text("utf-8")).get("title", f.stem),
                    "builtin": builtin,
                }
            )
    return out


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-")
    return s or "template"


def get_template(user_dir: Path, tid: str) -> str:
    tid = slug(tid)
    for d, _ in reversed(_dirs(user_dir)):  # user templates override built-ins
        f = d / f"{tid}.html"
        if f.is_file():
            return f.read_text("utf-8")
    raise KeyError(tid)


def save_template(user_dir: Path, name: str, src: str) -> str:
    tid = slug(name)
    if (BUILTIN / f"{tid}.html").exists():
        tid += "-custom"
    user_dir.mkdir(parents=True, exist_ok=True)
    (user_dir / f"{tid}.html").write_text(src, "utf-8")
    return tid


def delete_template(user_dir: Path, tid: str) -> bool:
    f = user_dir / f"{slug(tid)}.html"
    if f.is_file():
        f.unlink()
        return True
    return False
