from datetime import datetime, timedelta
import json

import pytest
from pydantic import ValidationError

from app.api import ROOT
from app.ledger import Ledger
from app.schema import Transaction
from app.trace import trace


def find(rows, event_id):
    return next(row for row in rows if row.eventId == event_id)


def test_showcase_expected_replays(ledger, rows, fixture, query):
    expected = json.loads((ROOT / "fixtures/expected/showcase.json").read_text())
    for mode, as_of in fixture["replays"].items():
        recorded = trace(ledger, find(rows, "EV-501"),
                         query.model_copy(update={"asOf": datetime.fromisoformat(as_of)}))
        assert [edge["eventId"] for edge in recorded["trace"]["edges"]] == expected[mode]["edges"]
        assert recorded["outstandingPaise"]["EV-503"] == expected[mode]["cOutstandingPaise"]
        assert recorded["contextEvidenceIds"] == [expected["competingEvidenceId"]]
        edges = {edge["eventId"]: edge for edge in recorded["trace"]["edges"]}
        downstream = edges["EV-503"]
        assert downstream["attributedPaiseMin"] == 0
        assert [downstream["attributedPaiseMin"], downstream["attributedPaiseMax"]] == expected["after"]["cAttributionPaise"]
        assert "EV-502" in downstream["limitReason"]
        if mode == "before":
            assert "EV-506" not in {row["eventId"] for row in recorded["ledger"]}
        else:
            reversal = edges["EV-506"]
            assert reversal["parentEventIds"] == ["EV-503"]
            assert [reversal["attributedPaiseMin"], reversal["attributedPaiseMax"]] == expected["after"]["reversalAttributionPaise"]


def test_sealed_version_and_repeated_import(ledger, rows, fixture):
    version = fixture["datasetVersion"]
    ledger.load(version, list(reversed(rows)) + [rows[0]])
    assert len(ledger.query("datasetVersion = ?", [version])) == len(rows)
    with pytest.raises(ValueError, match="already sealed"):
        ledger.load(version, rows[:-1])
    with pytest.raises(ValueError, match="Conflicting import"):
        ledger.load(version, [*rows, rows[0].model_copy(update={"amountPaise": 12})])


def test_strict_order_and_cycle(rows, fixture, query):
    a = find(rows, "EV-501")
    b = find(rows, "EV-503")
    same_time = b.occurredAt
    back = b.model_copy(update={"eventId": "EV-507", "occurredAt": same_time,
                                "fromAlias": b.toAlias, "toAlias": a.fromAlias})
    onward = a.model_copy(update={"eventId": "EV-508", "occurredAt": same_time,
                                  "receivedAt": b.receivedAt})
    before_tie = onward.model_copy(update={"eventId": "EV-500"})
    db = Ledger()
    try:
        db.load(fixture["datasetVersion"], [onward, before_tie, back, *rows])
        db.index()
        result = trace(db, a, query)
        items = [edge["eventId"] for edge in result["trace"]["edges"]]
        assert len(items) == len(set(items))
        assert items.index("EV-503") < items.index("EV-507") < items.index("EV-508")
        assert "EV-500" not in items
    finally:
        db.db.close()


@pytest.mark.parametrize(("settings", "message"), [
    ({"cap": 2}, "Result limit"), ({"breadth": 1}, "Breadth limit"), ({"hops": 0}, "Hop limit"),
])
def test_truncation(ledger, rows, query, settings, message):
    options = settings.copy()
    if "hops" in options:
        query = query.model_copy(update={"maxHops": options.pop("hops")})
    result = trace(ledger, find(rows, "EV-501"), query, **options)["trace"]
    assert result["truncated"]
    assert any(message in limit for limit in result["limits"])
    if "cap" in options:
        assert len(result["edges"]) <= options["cap"]


def test_partial_reversals_are_deduplicated_and_capped(rows, fixture, query):
    original = find(rows, "EV-506")
    next_reversal = original.model_copy(update={"eventId": "EV-509", "amountPaise": 100_000,
                                                "occurredAt": original.occurredAt + timedelta(minutes=1)})
    db = Ledger()
    try:
        db.load(fixture["datasetVersion"], [*rows, next_reversal, next_reversal])
        payload = trace(db, find(rows, "EV-501"), query)
        assert payload["outstandingPaise"]["EV-503"] == 300_000
        assert sum(row["relation"] == "reversal" for row in payload["trace"]["edges"]) == 2
    finally:
        db.db.close()
    invalid = Ledger()
    try:
        with pytest.raises(ValueError, match="exceed"):
            invalid.load(fixture["datasetVersion"],
                         [*rows, next_reversal.model_copy(update={"amountPaise": 400_001})])
    finally:
        invalid.db.close()


def test_amount_and_time_contract(fixture):
    row = fixture["events"][0]
    for field, value in [("amountPaise", 200000.0), ("occurredAt", "2026-04-18T09:00:00"),
                         ("receivedAt", "2026-04-18T09:00:00+05:30")]:
        with pytest.raises(ValidationError):
            Transaction.model_validate({**row, field: value})


def test_received_reversal_outside_horizon_adjusts_ledger_only(ledger, rows, query):
    short = query.model_copy(update={"horizonMinutes": 10})
    payload = trace(ledger, find(rows, "EV-501"), short)
    assert "EV-506" not in [item["eventId"] for item in payload["trace"]["edges"]]
    assert payload["outstandingPaise"]["EV-503"] == 400_000
    assert any("outside the horizon" in limit for limit in payload["trace"]["limits"])
