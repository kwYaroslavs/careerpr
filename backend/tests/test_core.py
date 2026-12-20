import pytest
from fastapi.testclient import TestClient

from app import match, render, textfmt
from app.main import app
from app.models import Block, JobAnalysis

JD = """Senior QA Automation Engineer
Requirements: Python, Playwright, pytest, CI/CD, Docker. Nice to have: Kubernetes, LLM, AWS"""
c = TestClient(app)


def test_parse_roundtrip():
    assert textfmt.parse_skills("A: x, y\nB: z") == [
        {"group": "A", "items": ["x", "y"]},
        {"group": "B", "items": ["z"]},
    ]
    e = textfmt.parse_exp("Dev | Co | 2020 | Wien\n- one\n• two")
    assert e["company"] == "Co" and e["bullets"] == ["one", "two"]
    h = textfmt.parse_header("Ann B\nQA\nemail: a@b.c")
    assert h["contacts"] == {"email": "a@b.c"} and h["title"] == "QA"


def test_match_scoring_and_aliases():
    job = JobAnalysis(must=["kubernetes", "python"], nice=["ci/cd"])
    m = match.score(job, "Used k8s and Python daily")
    assert m.covered == ["kubernetes", "python"] and m.missing == ["ci/cd"]
    assert m.score == round(100 * 4 / 5)
    assert not match.has_term("java", "javascript developer")  # no substring hits


def test_text_is_source_of_truth_for_render():
    blocks = [
        Block(key="header", title="h", text="Ann\nQA\nemail: a@b.c"),
        Block(key="exp_0", title="e", text="Dev | Co | 2020\n- did x"),
    ]
    doc, warn = render.build_document(blocks)
    assert "did x" in render.to_text(doc) and any("навык" in w for w in warn)
    html = render.render_html("<p>{{ name }} {{ experience[0].company }}</p>", doc)
    assert "Ann Co" in html


def test_template_html_is_escaped():
    doc, _ = render.build_document([Block(key="header", title="h", text="<b>X</b>\nT")])
    assert "&lt;b&gt;" in render.render_html("{{ name }}", doc)


def test_full_flow_offline_and_pdf_gate():
    cfg = c.get("/api/config").json()
    job = c.post("/api/analyze", json={"jd": JD}).json()["job"]
    r = c.post(
        "/api/blocks/generate-all",
        json={"jd": JD, "job": job, "blocks": cfg["blocks"], "target": 80},
    ).json()
    assert r["match"]["score"] >= 80 and all(b["text"] for b in r["blocks"])
    body = {"blocks": r["blocks"], "template": "classic"}
    assert c.post("/api/render/pdf", json=body).status_code == 400  # not reviewed yet
    ok = c.post("/api/render/pdf", json={**body, "text_reviewed": True})
    assert ok.status_code == 200 and ok.content.startswith(b"%PDF")


def test_locked_blocks_survive_generate_all():
    cfg = c.get("/api/config").json()
    blocks = cfg["blocks"]
    blocks[1].update(text="MY OWN SUMMARY", locked=True)
    job = c.post("/api/analyze", json={"jd": JD}).json()["job"]
    r = c.post(
        "/api/blocks/generate-all", json={"jd": JD, "job": job, "blocks": blocks, "overwrite": True}
    ).json()
    assert r["blocks"][1]["text"] == "MY OWN SUMMARY"


def test_manual_blocks_render_without_ai():
    blocks = [
        {"key": "header", "title": "h", "text": "Ann B\nDev\nemail: a@b.c"},
        {"key": "skills", "title": "s", "text": "Core: python"},
        {"key": "exp_0", "title": "e", "text": "Dev | Co | 2020 | X\n- did"},
    ]
    r = c.post(
        "/api/render/pdf", json={"blocks": blocks, "template": "modern", "text_reviewed": True}
    )
    assert r.status_code == 200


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
    from app.models import BlockOut, Profile

    seen = {}

    class Spy:
        def complete(self, task, schema, inputs):
            seen.update(inputs)
            return BlockOut(text="x")

    prof = Profile.model_validate_json(
        (get_settings().data_dir / "profile.example.json").read_text("utf-8")
    )
    job = JobAnalysis(must=["rust"], nice=[])
    service.generate_block(
        Spy(), prof, job, "jd", [Block(key="skills", title="s")], "skills", target=93
    )
    assert seen["target_match"] == 93 and seen["missing_keywords"] == ["rust"]
    assert "AGGRESSIVE" in seen["prompt_text"] and "93" not in seen["prompt_text"]
    json.dumps(seen)  # payload must be serialisable for every provider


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
