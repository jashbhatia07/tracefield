"""Build the public demo from the same trace and draft code used by FastAPI."""

import argparse
import json
from pathlib import Path

from app.api import ARTIFACTS, FIXTURE
from app.draft import build_draft, memo
from app.ledger import Ledger
from app.replay import replay
from app.schema import Complaint, TraceQuery, Transaction
from app.trace import trace


def build():
    fixture = json.loads(FIXTURE.read_text())
    complaint = Complaint.model_validate(fixture["complaint"])
    ledger = Ledger()
    profiles = {}
    try:
        ledger.load(fixture["datasetVersion"], [Transaction.model_validate(row) for row in fixture["events"]])
        ledger.index()
        [seed] = ledger.query("eventId = ?", [fixture["seedEventId"]])
        for key, as_of in fixture["replays"].items():
            query = TraceQuery.model_validate({**fixture["defaultQuery"], "asOf": as_of})
            payload = trace(ledger, seed, query)
            draft = build_draft(payload)
            bundle = {"formatVersion": 1, "complaint": fixture["complaint"],
                      "fixture": fixture, "replay": payload, "draft": draft, "history": []}
            assert replay(bundle) == payload["trace"]["runId"]
            profiles[key] = {"replay": payload, "draft": draft,
                             "memo": memo(complaint, payload, draft, [])}
    finally:
        ledger.db.close()

    benchmarks = {}
    for path in sorted(ARTIFACTS.glob("BENCH-*/evaluation.json")):
        evaluation = json.loads(path.read_text())
        benchmarks[evaluation["runId"]] = {
            "evaluation": evaluation,
            "latency": json.loads(path.with_name("latency.json").read_text()),
        }
    return {"fixture": fixture, "profiles": profiles, "benchmarks": benchmarks}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(build(), separators=(",", ":")) + "\n")
