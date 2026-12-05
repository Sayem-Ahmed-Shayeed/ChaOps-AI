"""The `sardar` command: the same pipeline as the web app, printed in the terminal."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from cha_bagan import cli
from cha_bagan.cli.web import with_web


def test_investigate_prints_the_four_answers(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CHA_BAGAN_DB", str(tmp_path / "cli.db"))
    monkeypatch.setenv("NO_COLOR", "1")
    code = cli.main(["investigate", "A", "--ai", "rules", "--no-input"])
    out = capsys.readouterr().out
    assert code == 0
    for question in ("Are real users hurt?", "What exactly broke?", "How bad is it?", "What fix is safe?"):
        assert question in out
    assert "is the victim, not the cause" in out
    assert "Safety gates" in out


def test_unknown_scenario_is_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CHA_BAGAN_DB", str(tmp_path / "cli.db"))
    assert cli.main(["investigate", "no-such-scenario", "--no-input"]) == 1
    assert "No scenario" in capsys.readouterr().out


def test_web_app_and_api_share_one_port(tmp_path):
    (tmp_path / "index.html").write_text("<html>app</html>", encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("js", encoding="utf-8")
    app = FastAPI()

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    client = TestClient(with_web(app, tmp_path))
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/assets/app.js").text == "js"
    assert "app" in client.get("/incidents/INC-0001").text  # a browser URL gets the web app
    assert client.get("/api/no-such-route").status_code == 404  # an unknown API path is not the web app
    assert "app" in client.get("/../../etc/passwd").text  # never a file outside the web app


def test_json_output_is_one_clean_document(tmp_path, monkeypatch, capsys):
    import json

    monkeypatch.setenv("CHA_BAGAN_DB", str(tmp_path / "cli.db"))
    assert cli.main(["investigate", "B", "--ai", "rules", "--json"]) == 0
    captured = capsys.readouterr()
    incidents = json.loads(captured.out)  # nothing but JSON on stdout
    assert incidents[0]["attribution"]["cause"]["object_name"]
    assert "analysed in" in captured.err


def test_ask_answers_from_the_incident_record(tmp_path, monkeypatch, capsys):
    import json

    monkeypatch.setenv("CHA_BAGAN_DB", str(tmp_path / "cli.db"))
    assert cli.main(["investigate", "A", "--ai", "rules", "--json"]) == 0
    incident_id = json.loads(capsys.readouterr().out)[0]["id"]
    assert cli.main(["ask", incident_id, "what", "broke?", "--json"]) == 0
    reply = json.loads(capsys.readouterr().out)  # the same shape as POST /api/incidents/{id}/chat
    assert reply["source"] == "rules" and reply["answer"]
    assert cli.main(["ask", "INC-9999", "what broke?"]) == 1
    assert "No incident" in capsys.readouterr().out
