from contextlib import asynccontextmanager
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import re
from threading import RLock
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AwareDatetime, Field

from app.audit import CaseStore, RevisionConflict
from app.draft import Candidate, build_draft, memo
from app.ledger import Ledger
from app.schema import Alias, Complaint, Record, TraceQuery, Transaction
from app.trace import trace

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures/showcase/case.json"
ARTIFACTS = ROOT / "artifacts"


class Intake(Record):
    referenceAlias: Alias
    analystAlias: Alias
    openedAt: AwareDatetime
    seedEventId: Alias | None = None


class DraftRequest(Record):
    traceRunId: str
    actorAlias: Alias
    previousRevision: int = Field(ge=0)
    proposals: list[Candidate] = Field(default_factory=list, max_length=30)
    useLocalModel: bool = False


class ReviewRequest(Record):
    traceRunId: str
    actorAlias: Alias
    previousRevision: int = Field(ge=0)
    type: Literal["review_override", "alert_review"] = "review_override"
    decision: Literal["retain_as_uncertain", "exclude_from_review", "escalate_to_second_review",
                      "reviewed", "defer"]
    rationale: str = Field(min_length=3, max_length=1400, pattern=r"\S")
    evidenceIds: list[Alias] = Field(min_length=1, max_length=20)


class RankingReview(Record):
    actorAlias: Alias
    alertId: Alias
    threshold: float = Field(ge=0, le=1)
    previousRevision: int = Field(ge=0)
    decision: Literal["reviewed", "defer"]
    rationale: str = Field(min_length=3, max_length=1400, pattern=r"\S")


def create_app(db_path=None):
    fixture = json.loads(FIXTURE.read_text())
    version = fixture["datasetVersion"]
    lock = RLock()

    @asynccontextmanager
    async def lifespan(app):
        path = db_path or os.getenv("WORKBENCH_DB") or ROOT / ".state/workbench.duckdb"
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        ledger = Ledger(path)
        try:
            ledger.load(version, [Transaction.model_validate(row) for row in fixture["events"]])
            ledger.index()
            store = CaseStore(ledger.db)
            complaint = Complaint.model_validate(fixture["complaint"])
            store.create(complaint, version, fixture["seedEventId"])
            app.state.ledger = ledger
            app.state.store = store
            yield
        finally:
            ledger.db.close()

    app = FastAPI(title="Banking Investigation Workbench", version="1.0", lifespan=lifespan,
                  docs_url=None, redoc_url=None)
    app.state.lock = lock

    def existing(case_id):
        case = app.state.store.get(case_id)
        if not case:
            raise HTTPException(404, "Case alias was not found")
        return case

    def saved(case_id, run_id):
        payload = app.state.store.run(case_id, run_id)
        if not payload:
            raise HTTPException(404, "Replay was not found for this case")
        return payload

    def artifact(run_id):
        if not re.fullmatch(r"BENCH-[A-Z0-9-]{1,70}", run_id):
            raise HTTPException(404, "Benchmark was not found")
        file = ARTIFACTS / run_id / "evaluation.json"
        if not file.is_file():
            raise HTTPException(404, "Benchmark was not found")
        return json.loads(file.read_text())

    def public_draft(case_id, payload):
        history = app.state.store.history(case_id)
        result = next((item["details"]["draft"] for item in reversed(history)
                       if item["event"]["traceRunId"] == payload["trace"]["runId"]
                       and item["event"]["type"] == "draft_verify"), None)
        return result or build_draft(payload)

    @app.exception_handler(RevisionConflict)
    async def conflict(_request, error):
        return JSONResponse({"detail": "Case changed. Reload the review history before saving.",
                             "revision": error.args[0]}, status_code=409)

    @app.get("/api/showcase")
    def showcase():
        return {key: value for key, value in fixture.items() if key != "events"}

    @app.post("/api/cases", response_model=Complaint, status_code=201)
    def open_case(body: Intake):
        with lock:
            candidates = app.state.ledger.seeds(version, body.referenceAlias, body.openedAt)
            if not candidates:
                raise HTTPException(404, "No received payment matches this reference at the opening time")
            if body.seedEventId is None and len(candidates) > 1:
                raise HTTPException(409, {"message": "Select the fixture date and amount.",
                                          "candidates": [row.model_dump(mode="json") for row in candidates]})
            seed = next((row for row in candidates if body.seedEventId in (row.eventId, None)), None)
            if seed is None:
                raise HTTPException(422, "Selected seed does not match this reference and cutoff")
            complaint = Complaint(caseId="CASE-" + uuid4().hex[:12].upper(),
                                  referenceAlias=body.referenceAlias, openedAt=body.openedAt,
                                  analystAlias=body.analystAlias)
            app.state.store.create(complaint, version, seed.eventId)
            return complaint

    @app.get("/api/cases/{case_id}")
    def get_case(case_id: str):
        with lock:
            complaint, dataset, seed = existing(case_id)
            return {"complaint": complaint, "datasetVersion": dataset, "seedEventId": seed}

    @app.post("/api/cases/{case_id}/trace")
    def run_trace(case_id: str, query: TraceQuery):
        if case_id != query.caseId:
            raise HTTPException(422, "Path and query case IDs differ")
        with lock:
            complaint, dataset, seed_id = existing(case_id)
            candidates = app.state.ledger.seeds(dataset, complaint.referenceAlias, query.asOf)
            seed = next((row for row in candidates if row.eventId == seed_id), None)
            if seed is None:
                raise HTTPException(422, "Selected seed was not visible at this cutoff")
            payload = trace(app.state.ledger, seed, query)
            run_id = payload["trace"]["runId"]
            if app.state.store.run(case_id, run_id) is None:
                db = app.state.ledger.db
                db.begin()
                try:
                    app.state.store.save_run(case_id, payload)
                    app.state.store.append(case_id, run_id, complaint.analystAlias, "trace_run",
                                           "computed", "Ran the stored trace configuration.",
                                           [seed_id], {"query": payload["trace"]["query"]})
                    db.commit()
                except BaseException:
                    db.rollback()
                    raise
            return payload

    @app.get("/api/cases/{case_id}/trace/{run_id}")
    def get_run(case_id: str, run_id: str):
        with lock:
            return saved(case_id, run_id)

    @app.get("/api/cases/{case_id}/review")
    def history(case_id: str):
        with lock:
            existing(case_id)
            return {"revision": app.state.store.revision(case_id), "entries": app.state.store.history(case_id)}

    @app.post("/api/cases/{case_id}/review")
    def review(case_id: str, body: ReviewRequest):
        with lock:
            payload = saved(case_id, body.traceRunId)
            visible = {row["eventId"] for row in payload["ledger"]}
            if len(set(body.evidenceIds)) != len(body.evidenceIds) or not set(body.evidenceIds) <= visible:
                raise HTTPException(422, "Select unique evidence visible in this replay")
            decision_is_alert = body.decision in {"reviewed", "defer"}
            if decision_is_alert != (body.type == "alert_review"):
                raise HTTPException(422, "Decision does not match the review type")
            revision = app.state.store.append(case_id, body.traceRunId, body.actorAlias, body.type,
                                              body.decision, body.rationale.strip(), body.evidenceIds,
                                              previous=body.previousRevision)
            return {"revision": revision}

    @app.get("/api/cases/{case_id}/draft/{run_id}")
    def get_draft(case_id: str, run_id: str):
        with lock:
            return public_draft(case_id, saved(case_id, run_id))

    @app.post("/api/cases/{case_id}/draft")
    def draft(case_id: str, body: DraftRequest):
        with lock:
            payload = saved(case_id, body.traceRunId)
            latest = public_draft(case_id, payload)
        previous = [Candidate.model_validate({key: row[key] for key in Candidate.model_fields})
                    for row in latest["statements"] if row["status"] != "verified"]
        candidates = list({item.model_dump_json(): item for item in [*previous, *body.proposals]}.values())
        if len(candidates) > 100:
            raise HTTPException(422, "This draft has reached its proposal limit")
        model = None
        if body.useLocalModel:
            executable = os.getenv("WORKBENCH_LLAMA_CLI")
            weights = os.getenv("WORKBENCH_QWEN_GGUF")
            if not executable or not weights:
                raise HTTPException(422, "Local Qwen executable and weights are not configured")
            model = (Path(executable).resolve(), Path(weights).resolve())
        result = build_draft(payload, candidates, model)
        with lock:
            rejected = sum(item["status"] == "rejected" for item in result["statements"])
            revision = app.state.store.append(
                case_id, body.traceRunId, body.actorAlias, "draft_verify", "draft_saved",
                f"{rejected} proposed statements rejected by the verifier.",
                [row["eventId"] for row in payload["ledger"]], {"draft": result},
                previous=body.previousRevision
            )
            return {**result, "revision": revision}

    @app.get("/api/cases/{case_id}/export/{run_id}")
    def export(case_id: str, run_id: str):
        with lock:
            complaint, _dataset, _seed = existing(case_id)
            payload = saved(case_id, run_id)
            bundle = {"formatVersion": 1, "complaint": complaint.model_dump(mode="json"),
                      "fixture": fixture,
                      "replay": payload, "draft": public_draft(case_id, payload),
                      "history": app.state.store.history(case_id)}
            return JSONResponse(bundle, headers={"Content-Disposition":
                                                 f'attachment; filename="{case_id}-{run_id}.json"'})

    @app.get("/api/cases/{case_id}/memo/{run_id}", response_class=PlainTextResponse)
    def download_memo(case_id: str, run_id: str):
        with lock:
            complaint, _dataset, _seed = existing(case_id)
            payload = saved(case_id, run_id)
            text = memo(complaint, payload, public_draft(case_id, payload), app.state.store.history(case_id))
            return PlainTextResponse(text, media_type="text/markdown",
                                     headers={"Content-Disposition": f'attachment; filename="{case_id}-memo.md"'})

    @app.get("/api/benchmarks")
    def benchmarks():
        return {"runs": sorted(folder.name for folder in ARTIFACTS.glob("BENCH-*")
                               if (folder / "evaluation.json").is_file())}

    @app.get("/api/benchmarks/{run_id}")
    def get_benchmark(run_id: str):
        return artifact(run_id)

    @app.get("/api/benchmarks/{run_id}/latency")
    def get_latency(run_id: str):
        artifact(run_id)
        return json.loads((ARTIFACTS / run_id / "latency.json").read_text())

    @app.get("/api/benchmarks/{run_id}/review")
    def ranking_history(run_id: str):
        artifact(run_id)
        with lock:
            return app.state.store.ranking_history(run_id)

    @app.post("/api/benchmarks/{run_id}/review")
    def ranking_review(run_id: str, body: RankingReview):
        benchmark = artifact(run_id)
        alert = next((row for row in benchmark["alerts"] if row["alertId"] == body.alertId), None)
        if alert is None:
            raise HTTPException(422, "Select an alert from this benchmark")
        record = {"auditId": "AUD-" + uuid4().hex.upper(), "timestamp": datetime.now(UTC).isoformat(),
                  "benchmarkRunId": run_id, "modelVersion": benchmark["modelVersion"],
                  "thresholdVersion": benchmark["thresholdVersion"], "score": alert["model"],
                  "scoreComponents": alert["contributions"], "evidenceIds": [alert["eventId"]],
                  **body.model_dump(mode="json")}
        with lock:
            revision = app.state.store.append_ranking(run_id, body.previousRevision, record)
            return {"revision": revision}

    if (ROOT / "web/dist/index.html").is_file():
        app.mount("/", StaticFiles(directory=ROOT / "web/dist", html=True))
    return app


app = create_app()
