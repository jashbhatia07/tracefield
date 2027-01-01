from collections import defaultdict
from datetime import UTC, timedelta
from hashlib import sha256
import json

from app.ledger import Ledger
from app.schema import TraceEdge, TraceQuery, TraceResult, Transaction

ALGORITHM_VERSION = "forward-bfs-v1"
DEFAULT_BREADTH = 16
DEFAULT_CAP = 70
CONTEXT_CAP = 24


def trace(ledger: Ledger, seed: Transaction, query: TraceQuery,
          breadth: int = DEFAULT_BREADTH, cap: int = DEFAULT_CAP) -> dict:
    if breadth < 1 or cap < 1:
        raise ValueError("Breadth and cap must be positive")
    if seed.receivedAt > query.asOf or seed.occurredAt > query.asOf:
        raise ValueError("Seed is unavailable at this cutoff")
    query = query.model_copy(update={"asOf": query.asOf.astimezone(UTC)})
    deadline = min(seed.occurredAt + timedelta(minutes=query.horizonMinutes), query.asOf)
    selected = {seed.eventId: seed}
    hops = {seed.eventId: 0}
    parents: dict[str, set[str]] = defaultdict(set)
    frontier = [seed]
    omitted = set()
    for hop in range(query.maxHops + 1):
        candidates: dict[str, Transaction] = {}
        connections: dict[str, set[str]] = defaultdict(set)
        for parent in frontier:
            rows = ledger.outbound(parent, query.asOf, deadline, breadth + 1)
            if hop == query.maxHops:
                if any(row.eventId not in selected for row in rows) or len(rows) > breadth:
                    omitted.add(f"Hop limit ({query.maxHops}) omits later movements.")
                continue
            if len(rows) > breadth:
                omitted.add(f"Breadth limit ({breadth} outgoing candidates per event) omits scope.")
            for row in rows[:breadth]:
                if row.eventId in selected:
                    parents[row.eventId].add(parent.eventId)
                else:
                    candidates[row.eventId] = row
                    connections[row.eventId].add(parent.eventId)
        frontier = []
        for row in sorted(candidates.values(), key=lambda event: event.order):
            if len(selected) == cap:
                omitted.add(f"Result limit ({cap} movements) omits scope.")
                break
            selected[row.eventId] = row
            hops[row.eventId] = hop + 1
            parents[row.eventId].update(connections[row.eventId])
            frontier.append(row)
        if not frontier:
            break

    payments = sorted(selected.values(), key=lambda event: event.order)
    reversal_rows = []
    outstanding = {}
    for payment in payments:
        visible, reversed_paise, outside_horizon = ledger.reversal_snapshot(
            payment, query.asOf, deadline, cap + 1
        )
        outstanding[payment.eventId] = payment.amountPaise - reversed_paise
        reversal_rows.extend(visible)
        if outside_horizon:
            omitted.add("Linked reversals outside the horizon are reflected in outstanding paise only.")

    for row in sorted(reversal_rows, key=lambda event: event.order):
        if len(selected) == cap:
            omitted.add(f"Result limit ({cap} movements) omits scope.")
            break
        target = row.reversesEventId
        selected[row.eventId] = row
        hops[row.eventId] = hops[target]
        parents[row.eventId].add(target)

    destinations = {row.fromAlias for row in payments if row.eventId != seed.eventId}
    context = []
    if destinations:
        aliases = sorted(destinations)
        placeholders = ",".join("?" for _ in aliases)
        context = [row for row in ledger.query(
            f"datasetVersion = ? AND toAlias IN ({placeholders}) AND receivedAt <= ? "
            "AND occurredAt BETWEEN ? AND ? AND kind = 'payment' "
            f"AND eventId NOT IN ({','.join('?' for _ in selected)})",
            [seed.datasetVersion, *aliases, query.asOf, seed.occurredAt, deadline, *selected],
            CONTEXT_CAP + 1
        ) if row.eventId not in selected]
        if len(context) > CONTEXT_CAP:
            omitted.add(f"Context limit ({CONTEXT_CAP} inflows) omits scope.")
        context = context[:CONTEXT_CAP]

    bounds: dict[str, tuple[int, int]] = {}
    edges = []
    events = sorted(selected.values(), key=lambda event: event.order)
    for row in events:
        event_id = row.eventId
        parent_ids = sorted(parents[event_id], key=lambda event_id: selected[event_id].order)
        if row.kind == "reversal":
            relation = "reversal"
            target = selected[row.reversesEventId]
            target_lower, target_upper = bounds[target.eventId]
            upper = min(row.amountPaise, target_upper)
            lower = max(0, row.amountPaise - (target.amountPaise - target_lower))
            reason = "Linked ledger adjustment. It adds no disputed inflow."
        elif event_id == seed.eventId:
            relation = "seed"
            lower = upper = row.amountPaise
            reason = None
        else:
            relation = "temporally_connected"
            upper = min(row.amountPaise, seed.amountPaise, sum(bounds[parent][1] for parent in parent_ids))
            lower = 0
            competing = [item.eventId for item in context
                         if item.toAlias == row.fromAlias and item.order < row.order]
            reason = "Opening balance is unknown."
            if competing:
                reason = f"Opening balance is unknown. Visible competing inflow: {', '.join(competing)}."
        bounds[event_id] = lower, upper
        edges.append(TraceEdge(eventId=event_id, hop=hops[event_id], parentEventIds=parent_ids,
                               relation=relation, attributedPaiseMin=lower,
                               attributedPaiseMax=upper, limitReason=reason))

    settings = {"breadth": breadth, "resultCap": cap, "contextCap": CONTEXT_CAP}
    fingerprint = [seed.datasetVersion, seed.eventId, query.model_dump(mode="json"),
                   ALGORITHM_VERSION, settings]
    run_id = "RUN-" + sha256(json.dumps(fingerprint, sort_keys=True).encode()).hexdigest()[:20].upper()
    limits = ["Downstream attribution ranges are alternative, overlapping estimates.",
              "Outstanding paise reflects linked ledger reversals received by the cutoff.",
              *sorted(omitted)]
    result = TraceResult(
        runId=run_id, datasetVersion=seed.datasetVersion, query=query,
        algorithmVersion=ALGORITHM_VERSION,
        nodes=list(dict.fromkeys(alias for row in events for alias in (row.fromAlias, row.toAlias))),
        edges=edges, limits=limits,
        truncated=any("omits scope" in item or "omits later" in item for item in omitted),
    )
    return {
        "trace": result.model_dump(mode="json"),
        "seedEventId": seed.eventId,
        "settings": settings,
        "ledger": [row.model_dump(mode="json") for row in sorted(events + context, key=lambda item: item.order)],
        "contextEvidenceIds": [row.eventId for row in context],
        "outstandingPaise": outstanding,
    }
