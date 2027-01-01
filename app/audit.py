from datetime import UTC, datetime
import json
from uuid import uuid4

from app.schema import AnalystEvent, Complaint


class RevisionConflict(Exception):
    pass


class CaseStore:
    def __init__(self, db):
        self.db = db
        db.execute("""
            CREATE TABLE IF NOT EXISTS cases (
                id VARCHAR PRIMARY KEY, version VARCHAR NOT NULL, seed VARCHAR NOT NULL, record JSON NOT NULL
            );
            CREATE TABLE IF NOT EXISTS runs (
                id VARCHAR PRIMARY KEY, case_id VARCHAR NOT NULL, record JSON NOT NULL
            );
            CREATE TABLE IF NOT EXISTS review_events (
                case_id VARCHAR NOT NULL, revision INTEGER NOT NULL, record JSON NOT NULL,
                details JSON NOT NULL, PRIMARY KEY (case_id, revision)
            );
            CREATE TABLE IF NOT EXISTS ranking_reviews (
                run_id VARCHAR NOT NULL, revision INTEGER NOT NULL, record JSON NOT NULL,
                PRIMARY KEY (run_id, revision)
            );
        """)

    def create(self, complaint: Complaint, version: str, seed: str):
        self.db.execute("INSERT INTO cases VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
                        [complaint.caseId, version, seed, complaint.model_dump_json()])

    def get(self, case_id):
        row = self.db.execute("SELECT version, seed, record FROM cases WHERE id = ?", [case_id]).fetchone()
        return (Complaint.model_validate_json(row[2]), row[0], row[1]) if row else None

    def run(self, case_id, run_id):
        row = self.db.execute("SELECT record FROM runs WHERE case_id = ? AND id = ?",
                              [case_id, run_id]).fetchone()
        return json.loads(row[0]) if row else None

    def save_run(self, case_id, payload):
        run_id = payload["trace"]["runId"]
        self.db.execute("INSERT INTO runs VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                        [run_id, case_id, json.dumps(payload)])

    def history(self, case_id):
        rows = self.db.execute("SELECT revision, record, details FROM review_events "
                               "WHERE case_id = ? ORDER BY revision", [case_id]).fetchall()
        return [{"revision": revision, "event": json.loads(record), "details": json.loads(details)}
                for revision, record, details in rows]

    def revision(self, case_id):
        return self.db.execute("SELECT coalesce(max(revision), 0) FROM review_events WHERE case_id = ?",
                               [case_id]).fetchone()[0]

    def append(self, case_id, run_id, actor, event_type, decision, rationale, evidence, details=None,
               previous=None):
        revision = self.revision(case_id)
        if previous is not None and previous != revision:
            raise RevisionConflict(revision)
        event = AnalystEvent(auditId="AUD-" + uuid4().hex.upper(), caseId=case_id, traceRunId=run_id,
                             timestamp=datetime.now(UTC), type=event_type, actorAlias=actor,
                             previousRevision=revision, decision=decision, rationale=rationale,
                             evidenceIds=evidence)
        self.db.execute("INSERT INTO review_events VALUES (?, ?, ?, ?)",
                        [case_id, revision + 1, event.model_dump_json(), json.dumps(details or {})])
        return revision + 1


    def ranking_history(self, run_id):
        rows = self.db.execute("SELECT revision, record FROM ranking_reviews "
                               "WHERE run_id = ? ORDER BY revision", [run_id]).fetchall()
        return {"revision": rows[-1][0] if rows else 0,
                "entries": [{"revision": revision, **json.loads(record)} for revision, record in rows]}

    def append_ranking(self, run_id, previous, record):
        revision = self.db.execute("SELECT coalesce(max(revision), 0) FROM ranking_reviews "
                                   "WHERE run_id = ?", [run_id]).fetchone()[0]
        if previous != revision:
            raise RevisionConflict(revision)
        self.db.execute("INSERT INTO ranking_reviews VALUES (?, ?, ?)",
                        [run_id, revision + 1, json.dumps(record)])
        return revision + 1
