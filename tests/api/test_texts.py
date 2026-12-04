"""The incident in words: the narrative and the one-click report, in English and Bangla."""

from __future__ import annotations

from fastapi.testclient import TestClient

from cha_bagan.adapters.store.sqlite import Store
from cha_bagan.api.main import create_app
from cha_bagan.worker.jobs import process_next_job

SRE = {"X-Actor": "sumaiya", "X-Role": "sre"}
ENGINEER = {"X-Actor": "rafi", "X-Role": "platform_engineer"}


def _incident(tmp_path) -> tuple[TestClient, str]:
    db = tmp_path / "platform.db"
    client = TestClient(create_app(db_path=db))
    client.put("/api/settings", json={"reasoning_adapter": "rules"}, headers=ENGINEER)
    client.post("/api/runs", json={"scenario": "A"}, headers=SRE)
    process_next_job(Store(db))
    [incident] = client.get("/api/incidents").json()
    return client, incident["id"]


def test_the_narrative_comes_in_english_and_bangla(tmp_path):
    client, incident_id = _incident(tmp_path)

    en = client.get(f"/api/incidents/{incident_id}/narrative", params={"lang": "en"}).json()
    bn = client.get(f"/api/incidents/{incident_id}/narrative", params={"lang": "bn"}).json()

    assert en["lang"] == "en" and "14.2% of user requests are failing" in en["text"]
    assert bn["lang"] == "bn" and "১৪.২%" in bn["text"]
    assert "ledger-service" in bn["text"]  # identifiers stay as written


def test_the_default_language_is_the_platform_setting(tmp_path):
    client, incident_id = _incident(tmp_path)
    client.put("/api/settings", json={"language": "bn"}, headers=ENGINEER)

    assert client.get(f"/api/incidents/{incident_id}/narrative").json()["lang"] == "bn"


def test_the_report_is_markdown_and_can_be_downloaded(tmp_path):
    client, incident_id = _incident(tmp_path)

    body = client.get(f"/api/incidents/{incident_id}/report", params={"lang": "bn"}).json()
    assert body["markdown"].startswith("# ")
    assert body["filename"] == f"{incident_id}-report-bn.md"

    file = client.get(f"/api/incidents/{incident_id}/report", params={"lang": "en", "download": "true"})
    assert file.headers["content-type"].startswith("text/markdown")
    assert f'filename="{incident_id}-report-en.md"' in file.headers["content-disposition"]
    assert "ledger-service" in file.text


def test_unknown_language_and_incident_use_the_error_shape(tmp_path):
    client, incident_id = _incident(tmp_path)

    bad = client.get(f"/api/incidents/{incident_id}/narrative", params={"lang": "fr"})
    missing = client.get("/api/incidents/INC-9999/report")

    assert bad.status_code == 422 and bad.json()["error"] == "VALIDATION_ERROR"
    assert missing.status_code == 404 and missing.json()["error"] == "NOT_FOUND"


def test_the_narrative_follows_the_fix_once_a_person_approves_it(tmp_path):
    client, incident_id = _incident(tmp_path)
    plan = client.get(f"/api/incidents/{incident_id}").json()["plan"]
    action = plan["actions"][0]
    before = client.get(f"/api/incidents/{incident_id}/narrative", params={"lang": "en"}).json()["text"]
    assert "held for human approval" in before

    client.post(
        f"/api/incidents/{incident_id}/approvals",
        json={"plan_id": plan["id"], "action_id": action["id"], "decision": "approve",
              "action_hash": action["action_hash"], "rationale": "checked the dry run"},
        headers=SRE,
    )
    en = client.get(f"/api/incidents/{incident_id}/narrative", params={"lang": "en"}).json()["text"]
    bn = client.get(f"/api/incidents/{incident_id}/narrative", params={"lang": "bn"}).json()["text"]
    assert "approved, not run yet" in en and "ready to run" not in en and "Stopped at gate" not in en
    assert "অনুমোদিত, এখনও চালানো হয়নি" in bn
