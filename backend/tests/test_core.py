import pytest
from fastapi.testclient import TestClient

from app import cvmd, match, render
from app.main import app
from app.models import JobAnalysis

JD = """Senior QA Automation Engineer
Requirements: Python, Playwright, pytest, CI/CD, Docker. Nice to have: Kubernetes, LLM, AWS"""
c = TestClient(app)


def test_md_parse_and_build_roundtrip():
    md = cvmd.build_md(
        name="Ann B",
        title="QA",
        contacts={"email": "a@b.c", "phone": "+43 660 0000000", "location": "Vienna, Austria"},
        summary="Sum.",
        skills={"Core": ["a", "b"], "AI": ["LLM"]},
        experience=[
            {"role": "Dev", "company": "Co", "period": "2020 – Present", "location": "Wien",
             "bullets": ["one", "two"]},
        ],
        education=[{"degree": "M.Sc.", "institution": "NTU", "period": "2010 – 2015"}],
        extras=["English C1"],
    )  # fmt: skip
    doc, warn = cvmd.parse(md)
    assert warn == []
    assert doc["name"] == "Ann B" and doc["title"] == "QA"
    assert doc["contacts"] == {
        "email": "a@b.c", "phone": "+43 660 0000000", "location": "Vienna, Austria"
    }  # fmt: skip
    assert doc["skills"] == [
        {"group": "Core", "items": ["a", "b"]},
        {"group": "AI", "items": ["LLM"]},
    ]
    e = doc["experience"][0]
    assert (e["role"], e["company"], e["period"], e["location"]) == (
        "Dev", "Co", "2020 – Present", "Wien"
    )  # fmt: skip
    assert e["bullets"] == ["one", "two"]
    assert doc["education"][0]["period"] == "2010 – 2015"


def test_md_hand_edits_are_tolerated():
    doc, warn = cvmd.parse(
        "# X Y\nQA Lead\nx@y.z | +49 170 1234567\n\n## Work Experience\n"
        "### Lead | Acme | 2020 | Berlin\n- a\n## Hobbies\n- chess\n"
    )
    assert doc["name"] == "X Y" and doc["title"] == "QA Lead"
    assert doc["experience"][0]["company"] == "Acme" and doc["experience"][0]["period"] == "2020"
    assert any("Hobbies" in w for w in warn)
    assert cvmd.clean_md("```markdown\n# A\n```") == "# A"


def test_match_scoring_and_aliases():
    job = JobAnalysis(must=["kubernetes", "python"], nice=["ci/cd"])
    m = match.score(job, "Used k8s and Python daily")
    assert m.covered == ["kubernetes", "python"] and m.missing == ["ci/cd"]
    assert m.score == round(100 * 4 / 5)
    assert not match.has_term("java", "javascript developer")  # no substring hits


def test_template_html_is_escaped():
    doc, _ = cvmd.parse("# <b>X</b>\nT")
    assert "&lt;b&gt;" in render.render_html("{{ name }}", doc)


def test_full_flow_offline():
    r = c.post("/api/generate", json={"jd": JD, "target": 80}).json()
    assert r["match"]["score"] >= 80 and r["md"].startswith("# ")
    # editing the md changes the match %
    m = c.post("/api/match", json={"job": r["job"], "md": "# Ann\n", "target": 80}).json()
    assert m["score"] < r["match"]["score"] and not m["reached"]
    # job is reused when sent back (regenerate)
    r2 = c.post("/api/generate", json={"jd": JD, "job": r["job"]}).json()
    assert r2["job"] == r["job"] and r2["md"]
    pdf = c.post("/api/render/pdf", json={"md": r["md"], "template": "classic"})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


@pytest.mark.parametrize("tpl", ["classic", "watson", "miller", "young", "davis", "mehta"])
def test_every_builtin_template_renders(tpl):
    r = c.post("/api/render/pdf", json={"md": cvmd.SAMPLE_MD, "template": tpl})
    assert r.status_code == 200 and r.content.startswith(b"%PDF")


def test_pdf_needs_a_name():
    r = c.post("/api/render/pdf", json={"md": "## Skills\n- **A:** b, c"})
    assert r.status_code == 400


def test_import_template_manual_and_broken():
    ok = c.post(
        "/api/templates/import",
        json={"name": "t-test", "html": "<html><body><h1>{{ name }}</h1></body></html>"},
    )
    assert ok.status_code == 200
    assert c.delete(f"/api/templates/{ok.json()['id']}").status_code == 200
    bad = c.post(
        "/api/templates/import", json={"name": "bad", "html": "<html>{% for x in %}</html>"}
    )
    assert bad.status_code == 400
    assert c.delete("/api/templates/classic").status_code == 404  # built-ins are protected


def test_table_that_cannot_paginate_fails_fast():
    long = "<p>x</p>" * 3000
    with pytest.raises(ValueError):
        render.html_to_pdf(f"<table><tr><td>{long}</td></tr></table>", 2)


def test_target_and_missing_keywords_are_sent_to_ai():
    import json

    from app import service
    from app.config import get_settings
    from app.models import CvOut, Profile

    seen = {}

    class Spy:
        def complete(self, task, schema, inputs):
            seen.update(inputs)
            return CvOut(text="# X")

    prof = Profile.model_validate_json(
        (get_settings().data_dir / "profile.example.json").read_text("utf-8")
    )
    job = JobAnalysis(must=["rust"], nice=[])
    md, m, log, lang = service.generate_cv(Spy(), prof, job, "jd", 93, "en", "aggressive", 0)
    assert seen["target_match"] == 93 and seen["mode"] == "generate"
    assert "AGGRESSIVE" in seen["prompt_text"] and "93" not in seen["prompt_text"]
    assert "## Experience" in seen["md_format"] and lang == "en"
    json.dumps(seen)  # payload must be serialisable for every provider
    # one boost round gets the current md and the missing keywords
    service.generate_cv(Spy(), prof, job, "jd", 93, "en", "aggressive", 1)
    assert seen["mode"] == "boost" and seen["missing_keywords"] == ["rust"]
    assert seen["current_md"] == "# X"


def test_old_profile_format_is_accepted():
    from app.models import Profile

    p = Profile.model_validate(
        {
            "name": "X",
            "theses": [{"text": "Designed APIs", "tags": ["python"]}, "plain"],
            "experience": [
                {"company": "A", "title": "Dev", "start": "2020", "facts": [{"text": "did"}]}
            ],
            "education": ["BSc CS, KPI University, 2014"],
        }
    )
    assert p.theses == ["Designed APIs", "plain"]
    assert p.experience[0].role == "Dev" and p.experience[0].bullets == ["did"]
    assert p.education[0].institution == "KPI University"


def test_top_up_reaches_target():
    from app import match, service

    jd = "Requirements: Python, Docker, Kubernetes, Kafka, Terraform, GraphQL"
    job = match.heuristic_analysis(jd)
    md, m, added = service.top_up(job, cvmd.SAMPLE_MD, 80, "en")
    assert m.score >= 80 and added and "Key skills" in md
