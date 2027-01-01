from collections import Counter, defaultdict
from datetime import datetime, timedelta

from app.schema import Transaction

FEATURES = (
    "amount_rupees", "recipient_out_count", "recipient_in_count", "recipient_unique_out",
    "recipient_reciprocal_degree", "sender_recipient_prior", "two_hop_degree", "outbound_density",
)
MODEL_VERSION = "lgbm-graph-v1"
BASELINE_VERSION = "amount-velocity-v1"


def feature_row(events: list[Transaction], seed: Transaction, cutoff: datetime):
    lower = seed.occurredAt - timedelta(days=1)
    history = [row for row in events if row.kind == "payment" and lower <= row.occurredAt
               and row.order < seed.order and row.receivedAt <= cutoff]
    out, incoming = defaultdict(set), defaultdict(set)
    pairs = Counter()
    for row in history:
        out[row.fromAlias].add(row.toAlias)
        incoming[row.toAlias].add(row.fromAlias)
        pairs[row.fromAlias, row.toAlias] += 1
    recipient, sender = seed.toAlias, seed.fromAlias
    neighbors = out[recipient]
    second = set().union(*(out[alias] for alias in neighbors)) - {recipient}
    links = sum(len(out[alias] & neighbors) for alias in neighbors)
    return [
        seed.amountPaise / 100, sum(pairs[recipient, alias] for alias in neighbors),
        sum(pairs[alias, recipient] for alias in incoming[recipient]), len(neighbors),
        len(neighbors & incoming[recipient]), pairs[sender, recipient], len(second),
        links / max(1, len(neighbors) * (len(neighbors) - 1)),
    ]


def baseline(values):
    amount, outbound, *_ = values
    components = {"amount_rupees": .45 * min(amount / 4500, 1),
                  "recipient_out_count": .55 * min(outbound / 12, 1)}
    return sum(components.values()), components
