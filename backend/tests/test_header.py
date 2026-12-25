from fastapi.testclient import TestClient

from app.main import app

c = TestClient(app)
JD = "Backend developer. Requirements: Node.js, Docker, PostgreSQL, Redis"


def test_example_data_only_on_request():
    md = c.post("/api/generate", json={"jd": JD}).json()["md"]
    assert (
        "ivan" not in md.lower() and "Company A" not in md and "Node" in md.replace("node", "Node")
    )
    md = c.post("/api/generate", json={"jd": JD, "test": True}).json()["md"]
    assert "Company A" in md


def test_saved_header_wins(tmp_path, monkeypatch):
    monkeypatch.setattr("app.main.DATA", tmp_path)
    mine = {"name": "Ann B", "email": "a@b.c", "city": "Kyiv", "country": "Ukraine"}
    old = "# Old\n**Dev**\nold@x.y\n\n## Skills\n- **A:** b\n"
    md = c.put("/api/me", json={"me": mine, "md": old}).json()["md"]
    assert md.startswith("# Ann B\n**Dev**\na@b.c · Kyiv, Ukraine\n") and "## Skills" in md
    assert c.get("/api/me").json()["country"] == "Ukraine"
