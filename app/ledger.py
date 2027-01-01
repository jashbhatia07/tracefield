from collections import defaultdict
from datetime import datetime
from pathlib import Path

import duckdb

from app.schema import Transaction

EVENT_FIELDS = ", ".join(Transaction.model_fields)


class Ledger:
    def __init__(self, path: str | Path = ":memory:"):
        self.db = duckdb.connect(str(path), config={"threads": 1})
        self.db.execute("SET TimeZone = 'UTC'")
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS datasets (version VARCHAR PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS events (
                eventId VARCHAR PRIMARY KEY, referenceAlias VARCHAR NOT NULL,
                occurredAt TIMESTAMPTZ NOT NULL, receivedAt TIMESTAMPTZ NOT NULL,
                fromAlias VARCHAR NOT NULL, toAlias VARCHAR NOT NULL,
                amountPaise BIGINT NOT NULL, rail VARCHAR NOT NULL, kind VARCHAR NOT NULL,
                reversesEventId VARCHAR, datasetVersion VARCHAR NOT NULL
            );
        """)

    def index(self):
        for field in ("referenceAlias", "fromAlias", "toAlias", "reversesEventId"):
            self.db.execute(f"CREATE INDEX IF NOT EXISTS lookup_{field} ON events ({field})")

    def load(self, version: str, transactions: list[Transaction]):
        unique: dict[str, Transaction] = {}
        for event in transactions:
            if event.datasetVersion != version:
                raise ValueError("Mixed dataset versions")
            if event.eventId in unique and event != unique[event.eventId]:
                raise ValueError(f"Conflicting import for {event.eventId}")
            unique[event.eventId] = event

        if self.db.execute("SELECT 1 FROM datasets WHERE version = ?", [version]).fetchone():
            current = self.query("datasetVersion = ?", [version])
            if {event.eventId: event for event in current} != unique:
                raise ValueError("Dataset version is already sealed")
            return

        totals: dict[str, int] = defaultdict(int)
        for event in sorted(unique.values(), key=lambda row: row.order):
            if event.kind != "reversal":
                continue
            parent = unique.get(event.reversesEventId or "")
            if (parent is None or parent.kind != "payment" or event.order <= parent.order
                    or (event.fromAlias, event.toAlias) != (parent.toAlias, parent.fromAlias)):
                raise ValueError(f"Invalid reversal linkage for {event.eventId}")
            totals[parent.eventId] += event.amountPaise
            if totals[parent.eventId] > parent.amountPaise:
                raise ValueError(f"Reversals exceed {parent.eventId}")

        self.db.begin()
        try:
            if unique:
                rows = [list(row.model_dump().values()) for row in unique.values()]
                self.db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
            self.db.execute("INSERT INTO datasets VALUES (?)", [version])
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def query(self, where: str, args: list, limit: int | None = None) -> list[Transaction]:
        sql = f"SELECT {EVENT_FIELDS} FROM events WHERE {where} ORDER BY occurredAt, eventId"
        if limit is not None:
            sql += " LIMIT ?"
            args = [*args, limit]
        return [Transaction(**dict(zip(Transaction.model_fields, row)))
                for row in self.db.execute(sql, args).fetchall()]

    def seeds(self, version: str, reference: str, cutoff: datetime):
        return self.query(
            "datasetVersion = ? AND referenceAlias = ? AND kind = 'payment' "
            "AND occurredAt <= ? AND receivedAt <= ?", [version, reference, cutoff, cutoff]
        )

    def outbound(self, event, cutoff, deadline, limit):
        return self.query(
            "fromAlias = ? AND datasetVersion = ? AND (occurredAt, eventId) > (?, ?) "
            "AND receivedAt <= ? AND occurredAt <= ? AND kind = 'payment'",
            [event.toAlias, event.datasetVersion, *event.order, cutoff, deadline], limit
        )

    def reversal_snapshot(self, event, cutoff, deadline, limit):
        rows = self.db.execute(
            f"""SELECT {EVENT_FIELDS}, sum(amountPaise) OVER (), max(occurredAt) OVER ()
                FROM events
                WHERE reversesEventId = ? AND datasetVersion = ? AND receivedAt <= ?
                ORDER BY occurredAt, eventId LIMIT ?""",
            [event.eventId, event.datasetVersion, cutoff, limit],
        ).fetchall()
        if not rows:
            return [], 0, False
        visible = [Transaction(**dict(zip(Transaction.model_fields, row[:-2])))
                   for row in rows if row[2] <= deadline]
        return visible, rows[0][-2], rows[0][-1] > deadline
