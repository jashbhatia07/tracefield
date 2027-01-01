from datetime import UTC, datetime, timedelta
from random import Random

from app.schema import Transaction

GENERATOR_VERSION = 1


def generate(seed, families, payments_per_family):
    if families < 12 or payments_per_family < 16:
        raise ValueError("At least 12 families and 16 payments per family are required")
    rng = Random(seed)
    version = f"SIM-V{GENERATOR_VERSION}-{seed}-{families}-{payments_per_family}"
    base = datetime(2026, 1, 1, tzinfo=UTC)
    events, alerts, devices = [], [], []
    rails = ["upi_demo", "imps_demo", "neft_demo", "cash_demo"]

    for index in range(families):
        family = f"FAM-{index:04X}"
        accounts = [f"AC-{index:04X}-{slot:02X}" for slot in range(14)]
        devices.extend({"accountAlias": account, "deviceAlias": f"DV-{index:04X}-{slot // 2:02X}"}
                       for slot, account in enumerate(accounts))
        period = 0 if index < families * .55 else 1 if index < families * .75 else 2
        start = base + timedelta(days=period * 32 + index % 20)
        # Scenario assignments come from a separate RNG before any ledger activity is sampled.
        draw = Random(seed * 7919 + index * 3457).random()
        label = int(draw < .32)
        busy_benign = .32 <= draw < .53
        strength = (rng.uniform(.48, .96) if label else rng.uniform(.54, .97) if busy_benign
                    else rng.uniform(.05, .72))
        slots = sorted(rng.sample(list(range(0, 270)), payments_per_family - 7))
        ordinal = 0

        def add(minute, sender, receiver, amount, *, reference=None, reverses=None):
            nonlocal ordinal
            ordinal += 1
            event_id = f"EV-{index:04X}-{ordinal:04X}"
            occurred = start + timedelta(minutes=minute)
            row = Transaction(
                eventId=event_id, referenceAlias=reference or f"RF-{index:04X}-{ordinal:04X}",
                occurredAt=occurred, receivedAt=occurred + timedelta(seconds=rng.choice([4, 10, 20, 82])),
                fromAlias=accounts[sender], toAlias=accounts[receiver], amountPaise=amount,
                rail=rng.choice(rails), kind="reversal" if reverses else "payment",
                reversesEventId=reverses, datasetVersion=version
            )
            events.append(row)
            return row

        # Every account belongs to a connected family. Active benign families can share counterparties.
        for slot in range(13):
            add(slot - 15, slot, slot + 1, rng.randrange(1_000, 100_000))
        for minute in slots:
            if rng.random() < strength:
                source, target = rng.choice([0, 1, 2, 3, 4]), rng.choice([0, 1, 2, 3, 4])
                if label and rng.random() < .47:
                    source, target = rng.choice([(1, 2), (2, 3), (3, 1), (0, 1), (1, 3)])
                elif busy_benign and rng.random() < .60:
                    source, target = rng.choice([(1, 2), (1, 3), (4, 1), (2, 1)])
                if source == target:
                    target = (target + 1) % 5
            else:
                source, target = rng.sample(range(14), 2)
            add(minute, source, target, rng.randrange(2_000, 450_000))

        marker_amount = int(rng.uniform(30_000, 180_000) + strength * rng.uniform(30_000, 260_000))
        seed_event = add(275, 0, 1, marker_amount)
        onward = add(283, 1, 2, max(1, marker_amount // 2))
        add(291, 1, 3, max(1, marker_amount // 3))
        add(306, 2, 0, max(1, marker_amount // 4))
        add(315, 2, 1, max(1, marker_amount // 5), reverses=onward.eventId)
        add(319, 4, 5, rng.randrange(10_000, 250_000),
            reference=seed_event.referenceAlias if index % 9 == 0 else None)
        if index % 7 == 0:
            events.append(onward)
        alerts.append({
            "alertId": f"ALT-{index:04X}", "family": family, "label": label,
            "knownLinkedBenign": busy_benign, "eventId": seed_event.eventId,
            "asOf": seed_event.receivedAt.isoformat(),
        })

    rng.shuffle(events)
    return {"datasetVersion": version, "events": events, "alerts": alerts, "devices": devices}
