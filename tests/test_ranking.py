from datetime import datetime, timedelta

from app.evaluate import cohorts, compare
from app.generate import generate
from app.rank import FEATURES, feature_row


def test_no_future_information_or_label_features():
    data = generate(42, 36, 30)
    splits, values, checks, unique = cohorts(data)
    assert checks["connectedComponentsDisjoint"]
    assert checks["chronologicalBoundary"]
    assert checks["connectedFamilyIntegrity"]
    assert checks["support"]["test"]["knownLinkedBenign"] > 0
    assert checks["duplicatesRemoved"] > 0
    family = next(row for row in splits if row["split"] == "test")
    seed = unique[family["eventId"]]
    cutoff = datetime.fromisoformat(family["asOf"])
    prefix = seed.fromAlias.rsplit("-", 1)[0]
    family_events = [row for row in unique.values() if row.fromAlias.startswith(prefix + "-")]
    baseline = feature_row(family_events, seed, cutoff)
    future = seed.model_copy(update={"eventId": "EV-FUTURE", "occurredAt": cutoff + timedelta(seconds=1),
                                     "receivedAt": cutoff + timedelta(seconds=2), "amountPaise": 999999999})
    late = future.model_copy(update={"eventId": "EV-LATE", "occurredAt": seed.occurredAt - timedelta(minutes=2)})
    altered_labels = {**data, "alerts": [{**row, "label": 1 - row["label"]} for row in data["alerts"]]}
    _, flipped_values, _, _ = cohorts(altered_labels)
    assert baseline == feature_row([*family_events, late, future], seed, cutoff)
    assert values == flipped_values
    assert len(baseline) == len(FEATURES)


def test_metrics_include_support_and_compared_capacity():
    rows = [
        {"alertId": "A", "family": "F1", "label": 1, "baseline": .9, "model": .7},
        {"alertId": "B", "family": "F2", "label": 0, "baseline": .8, "model": .7},
        {"alertId": "C", "family": "F3", "label": 1, "baseline": .7, "model": .7},
        {"alertId": "D", "family": "F4", "label": 0, "baseline": .6, "model": .1},
    ]
    report = compare(rows, 2)
    assert report["fixedCapacity"]["baseline"]["alertsReviewed"] == 2
    assert report["fixedCapacity"]["baseline"]["positiveFamilies"] == 2
    assert report["matchedRecall"]["target"] == .5
    assert report["matchedRecall"]["model"]["exact"] is False
    assert report["matchedRecall"]["model"]["alertsReviewed"] == 3
