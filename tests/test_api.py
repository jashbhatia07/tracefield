import json

from fastapi.testclient import TestClient

from app.api import ROOT, create_app
from app.replay import replay

CASE = "/api/cases/CASE-1042"


def post_trace(client, fixture, mode="after"):
    query = {**fixture["defaultQuery"], "asOf": fixture["replays"][mode]}
    response = client.post(f"{CASE}/trace", json=query)
    assert response.status_code == 200
    return response.json()


def test_duplicate_reference_requires_explicit_selection(client, fixture):
    body = {key: fixture["complaint"][key] for key in ("referenceAlias", "analystAlias", "openedAt")}
    response = client.post("/api/cases", json=body)
    assert response.status_code == 409
    expected = json.loads((ROOT / "fixtures/expected/showcase.json").read_text())
    candidates = response.json()["detail"]["candidates"]
    assert [row["eventId"] for row in candidates] == expected["duplicateSeedIds"]
    assert [row["amountPaise"] for row in candidates] == [275_000, 1_000_000]
    assert client.post("/api/cases", json={**body, "seedEventId": "EV-505"}).status_code == 422
    response = client.post("/api/cases", json={**body, "seedEventId": "EV-490"})
    assert response.status_code == 201
    case = response.json()
    assert client.get(f"/api/cases/{case['caseId']}").json()["seedEventId"] == "EV-490"


def test_export_replays_same_trace_and_reuses_run(client, fixture):
    initial = post_trace(client, fixture)
    run_id = initial["trace"]["runId"]
    assert post_trace(client, fixture) == initial
    assert client.get(f"{CASE}/trace/{run_id}").json() == initial
    bundle = client.get(f"{CASE}/export/{run_id}").json()
    assert bundle["fixture"] == fixture
    assert replay(bundle) == run_id
    assert len(bundle["history"]) == 1


def test_late_seed_is_not_visible(client, fixture):
    response = client.post(f"{CASE}/trace", json={**fixture["defaultQuery"],
                                                  "asOf": "2026-04-18T09:58:04+05:30"})
    assert response.status_code == 422
    assert client.get(f"{CASE}/review").json()["revision"] == 0


def test_replay_and_review_survive_restart(tmp_path, fixture):
    path = tmp_path / "persist.duckdb"
    with TestClient(create_app(path)) as client:
        payload = post_trace(client, fixture, "before")
        run_id = payload["trace"]["runId"]
        request = {"traceRunId": run_id, "actorAlias": "ANL-12", "previousRevision": 1,
                   "decision": "retain_as_uncertain", "rationale": "Opening balance unknown.",
                   "evidenceIds": ["EV-503"]}
        response = client.post(f"{CASE}/review", json=request)
        assert response.json() == {"revision": 2}
        assert client.post(f"{CASE}/review", json=request).status_code == 409
        response = client.post(f"{CASE}/review", json={**request, "previousRevision": 2,
                                                      "evidenceIds": ["EV-506"]})
        assert response.status_code == 422
    with TestClient(create_app(path)) as client:
        result = client.get(f"{CASE}/review").json()
        assert result["revision"] == 2
        entry = result["entries"][1]["event"]
        assert entry["rationale"] == request["rationale"]
        assert entry["evidenceIds"] == ["EV-503"]
        assert entry["previousRevision"] == 1
        assert client.get(f"{CASE}/trace/{run_id}").json() == payload


def test_injected_fabrications_are_rejected_and_saved(client, fixture):
    trace_id = post_trace(client, fixture, "before")["trace"]["runId"]
    proposals = json.loads((ROOT / "fixtures/expected/fabrications.json").read_text())
    assert len(proposals) == 7
    inference = {"kind": "inference", "factId": None, "evidenceIds": ["EV-503"],
                 "text": "Check whether competing funds contributed to the movement."}
    payload = {"traceRunId": trace_id, "previousRevision": 1, "actorAlias": "ANL-12",
               "proposals": [*proposals, inference]}
    result = client.post(f"{CASE}/draft", json=payload)
    assert result.status_code == 200
    rejected = [item for item in result.json()["statements"] if item["status"] == "rejected"]
    assert [row["text"] for row in rejected] == [row["text"] for row in proposals]
    assert all(row["reasons"] for row in rejected)
    assert sum(row["status"] == "needs_review" for row in result.json()["statements"]) == 1
    saved = client.get(f"{CASE}/draft/{trace_id}").json()
    assert saved["statements"] == result.json()["statements"]
    memo = client.get(f"{CASE}/memo/{trace_id}").text
    assert "[EV-501](#evidence-ev-501)" in memo and "₹90,000" not in memo
    assert "second review pending" in memo and inference["text"] in memo
    revision = client.get(f"{CASE}/review").json()["revision"]
    second = client.post(f"{CASE}/draft", json={**payload, "previousRevision": revision, "proposals": []})
    assert second.json()["statements"] == saved["statements"]


def test_ranked_adjustment_keeps_score_components(client, monkeypatch, tmp_path):
    monkeypatch.setattr("app.api.ARTIFACTS", tmp_path)
    folder = tmp_path / "BENCH-TEST"
    folder.mkdir()
    (folder / "evaluation.json").write_text(json.dumps({
        "modelVersion": "lgbm-graph-v1", "thresholdVersion": "score-gte-v1",
        "alerts": [{"alertId": "ALT-001", "eventId": "EV-AAA", "model": .42,
                    "contributions": {"amount_rupees": -.13, "intercept": -.19}}],
    }))
    request = {"actorAlias": "ANL-12", "alertId": "ALT-001", "threshold": .45,
               "previousRevision": 0, "decision": "defer", "rationale": "Await additional evidence."}
    route = "/api/benchmarks/BENCH-TEST/review"
    assert client.post(route, json=request).json() == {"revision": 1}
    assert client.post(route, json=request).status_code == 409
    entry = client.get(route).json()["entries"][0]
    assert entry["score"] == .42 and entry["threshold"] == .45
    assert entry["scoreComponents"]["amount_rupees"] == -.13
    assert entry["evidenceIds"] == ["EV-AAA"]
