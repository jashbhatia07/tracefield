import argparse
from collections import defaultdict
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import platform
from random import Random
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter_ns
import tomllib

import duckdb
import numpy as np

from app.generate import generate
from app.ledger import Ledger
from app.rank import BASELINE_VERSION, FEATURES, MODEL_VERSION, baseline, feature_row
from app.schema import TraceQuery
from app.trace import ALGORITHM_VERSION, DEFAULT_BREADTH, DEFAULT_CAP, trace

ROOT = Path(__file__).resolve().parents[1]


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def cohorts(dataset):
    events = {event.eventId: event for event in dataset["events"]}
    adjacency = defaultdict(set)
    for row in events.values():
        adjacency[row.fromAlias].add(row.toAlias)
        adjacency[row.toAlias].add(row.fromAlias)
    membership = {}
    for alias in sorted(adjacency):
        waiting = [alias]
        while waiting:
            current = waiting.pop()
            if current not in membership:
                membership[current] = alias
                waiting.extend(adjacency[current] - membership.keys())
    components = defaultdict(list)
    for row in events.values():
        components[membership[row.fromAlias]].append(row)

    assignments, features, excluded = [], {}, defaultdict(int)
    split_components = defaultdict(set)
    for item in sorted(dataset["alerts"], key=lambda alert: alert["asOf"]):
        event = events.get(item["eventId"])
        cutoff = datetime.fromisoformat(item["asOf"])
        if not event or event.kind != "payment" or event.receivedAt > cutoff:
            excluded["seed_unavailable"] += 1
            continue
        component = membership[event.fromAlias]
        month = cutoff.month
        split = "train" if month == 1 else "validation" if month == 2 else "test"
        record = {**item, "split": split, "component": component}
        assignments.append(record)
        split_components[split].add(component)
        features[item["alertId"]] = feature_row(components[component], event, cutoff)

    train, validation, test = ([item for item in assignments if item["split"] == name]
                               for name in ("train", "validation", "test"))
    group_disjoint = sum(map(len, split_components.values())) == len(set().union(*split_components.values()))
    chronological = bool(train and validation and test
                         and train[-1]["asOf"] < validation[0]["asOf"]
                         and validation[-1]["asOf"] < test[0]["asOf"])
    families = defaultdict(set)
    for item in assignments:
        families[item["family"]].add(item["component"])
    component_families = {item["component"] for item in assignments}
    checks = {
        "candidateAlerts": len(dataset["alerts"]), "eligibleAlerts": len(assignments),
        "excluded": dict(excluded), "duplicatesRemoved": len(dataset["events"]) - len(events),
        "connectedComponentsDisjoint": group_disjoint,
        "chronologicalBoundary": chronological,
        "connectedFamilyIntegrity": all(len(group) == 1 for group in families.values())
                                    and len(component_families) == len(families),
        "labelAndIdentifiersInFeatureMatrix": False,
        "featureWindow": "24 hours before the alert seed in stable order, received at or before alert cutoff",
        "support": {name: {"alerts": len(group), "positive": sum(row["label"] for row in group),
                           "knownLinkedBenign": sum(row["knownLinkedBenign"] for row in group),
                           "families": len({row["family"] for row in group})}
                    for name, group in [("train", train), ("validation", validation), ("test", test)]},
    }
    if not (group_disjoint and chronological and checks["connectedFamilyIntegrity"]
            and {r["label"] for r in train} == {0, 1}
            and {r["label"] for r in test} == {0, 1}
            and checks["support"]["test"]["knownLinkedBenign"]):
        raise ValueError(f"Eligibility/leakage checks failed: {checks}")
    return assignments, features, checks, events


def metrics(rows, selected):
    reviewed = [row for row in rows if row["alertId"] in selected]
    positives = [row for row in rows if row["label"]]
    tp = sum(row["label"] for row in reviewed)
    families = {row["family"] for row in positives}
    covered = {row["family"] for row in reviewed if row["label"]}
    return {
        "precision": tp / len(reviewed) if reviewed else None,
        "recall": tp / len(positives) if positives else None, "alertsReviewed": len(reviewed),
        "coveredPositiveFamilies": len(covered), "positiveFamilies": len(families),
        "caseFamilyCoverage": len(covered) / len(families) if families else None,
        "tp": tp, "fp": len(reviewed) - tp, "fn": len(positives) - tp,
        "tn": len(rows) - len(positives) - len(reviewed) + tp,
    }


def compare(rows, capacity):
    rankings = {method: sorted(rows, key=lambda r: (-r[method], r["alertId"]))
                for method in ("baseline", "model")}

    def at(method, count):
        return metrics(rows, {row["alertId"] for row in rankings[method][:count]})

    fixed = {method: at(method, capacity) for method in rankings}
    target = fixed["baseline"]["tp"]
    matched = {}
    for method, items in rankings.items():
        total, count = 0, 0
        # Evaluate only complete score groups for a threshold-attainable comparison.
        while count < len(items) and total < target:
            value = items[count][method]
            while count < len(items) and items[count][method] == value:
                total += items[count]["label"]
                count += 1
        matched[method] = {**at(method, count), "exact": total == target,
                           "threshold": items[count - 1][method] if count else None}
    return {"capacity": capacity, "fixedCapacity": fixed,
            "matchedRecall": {"target": fixed["baseline"]["recall"], **matched}}


def hardware():
    info = {"architecture": platform.machine(), "os": platform.platform(),
            "logicalCpusReported": os.cpu_count(), "python": platform.python_version(),
            "duckdb": duckdb.__version__, "duckdbThreads": 1}
    if platform.system() == "Darwin":
        try:
            result = subprocess.check_output(["system_profiler", "SPHardwareDataType", "-json"],
                                             text=True, timeout=10, stderr=subprocess.DEVNULL)
            entry = json.loads(result)["SPHardwareDataType"][0]
            info.update({"cpu": entry.get("chip_type") or entry.get("cpu_type"),
                         "memory": entry.get("physical_memory")})
        except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError):
            pass
    return info


def time_replays(dataset, rows, events, config):
    samples = config["samples"]
    rng = Random(config["seed"])
    chosen = rng.sample(rows, min(samples, len(rows)))
    chosen.extend(rng.choices(rows, k=samples - len(chosen)))
    raw = []
    with TemporaryDirectory() as temp:
        file = Path(temp) / "latency.duckdb"
        ledger = Ledger(file)
        ledger.load(dataset["datasetVersion"], dataset["events"])
        ledger.index()
        ledger.db.close()

        def run(connection, item):
            seed = events[item["eventId"]]
            query = TraceQuery(caseId=item["alertId"], asOf=seed.receivedAt + timedelta(minutes=90),
                               horizonMinutes=config["horizon_minutes"], maxHops=config["max_hops"])
            return trace(connection, seed, query)["trace"]

        warm = Ledger(file)
        for item in chosen[:5]:
            run(warm, item)
        for item in chosen:
            start = perf_counter_ns()
            result = run(warm, item)
            raw.append({"setup": "warm", "alertId": item["alertId"],
                        "milliseconds": (perf_counter_ns() - start) / 1e6, "edges": len(result["edges"])})
        warm.db.close()
        for item in chosen:
            start = perf_counter_ns()
            cold = Ledger(file)
            result = run(cold, item)
            cold.db.close()
            raw.append({"setup": "cold_connection", "alertId": item["alertId"],
                        "milliseconds": (perf_counter_ns() - start) / 1e6, "edges": len(result["edges"])})
    summary = {}
    for setup in ("warm", "cold_connection"):
        values = [row["milliseconds"] for row in raw if row["setup"] == setup]
        p50, p95 = np.percentile(values, [50, 95])
        summary[setup] = {"p50Ms": float(p50), "p95Ms": float(p95), "samples": len(values)}
    return {"transactions": len(events), "hardware": hardware(), "maxHops": config["max_hops"],
            "horizonMinutes": config["horizon_minutes"], "breadth": DEFAULT_BREADTH,
            "resultCap": DEFAULT_CAP, "algorithmVersion": ALGORITHM_VERSION,
            "setup": {"warm": "Reused connection after five untimed traces",
                      "cold_connection": "Fresh DuckDB connection per trace, including open and close. OS caches retained."},
            "summary": summary, "samples": raw}


def evaluate(config, output):
    dataset = generate(config["seed"], config["families"], config["payments_per_family"])
    run_id = (f"BENCH-V1-S{config['seed']}-F{config['families']}-P{config['payments_per_family']}"
              f"-N{config['samples']}-H{config['max_hops']}-W{config['horizon_minutes']}"
              f"-C{round(config['review_fraction'] * 10000)}")
    folder = output / run_id
    folder.mkdir(parents=True, exist_ok=True)
    assignments, values, checks, events = cohorts(dataset)
    write_json(folder / "eligibility.json", checks)
    write_json(folder / "splits.json", assignments)
    write_json(folder / "device-aliases.json", dataset["devices"])
    print(json.dumps(checks, indent=2), flush=True)

    import lightgbm as lgb

    def matrix(group):
        return np.asarray([values[row["alertId"]] for row in group], dtype=float)

    train, test = ([item for item in assignments if item["split"] == name]
                   for name in ("train", "test"))
    model = lgb.train(
        {"objective": "binary", "num_threads": 1, "seed": config["seed"], "verbosity": -1,
         "num_leaves": 7, "min_data_in_leaf": 5, "learning_rate": .075, "deterministic": True,
         "force_col_wise": True},
        lgb.Dataset(matrix(train), label=[row["label"] for row in train], feature_name=list(FEATURES)),
        num_boost_round=45,
    )
    model.save_model(str(folder / "lightgbm.txt"))
    scores = model.predict(matrix(test))
    explanations = model.predict(matrix(test), pred_contrib=True)
    rows = []
    for item, score, explanation in zip(test, scores, explanations):
        base, components = baseline(values[item["alertId"]])
        rows.append({**item, "baseline": base, "baselineComponents": components, "model": float(score),
                     "contributions": {k: float(v) for k, v in zip([*FEATURES, "intercept"], explanation)}})
    capacity = max(1, round(config["review_fraction"] * len(test)))
    latency = time_replays(dataset, test, events, config)
    result = {
        "runId": run_id, "datasetVersion": dataset["datasetVersion"], "modelVersion": MODEL_VERSION,
        "lightgbmVersion": lgb.__version__, "baselineVersion": BASELINE_VERSION,
        "thresholdVersion": "score-gte-v1", "defaultThreshold": .5, "config": config,
        "eligibility": checks, "comparison": compare(rows, capacity), "alerts": rows,
        "latency": {key: value for key, value in latency.items() if key != "samples"},
        "targets": {"warmP95Ms": 100, "ranking": "Compare at matched capacity and recall"},
    }
    write_json(folder / "latency.json", latency)
    write_json(folder / "evaluation.json", result)
    print(f"{run_id}: {latency['transactions']} transactions, "
          f"warm p95 {latency['summary']['warm']['p95Ms']:.2f} ms", flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=ROOT / "configs/smoke.toml")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts")
    args = parser.parse_args()
    with args.config.open("rb") as config:
        evaluate(tomllib.load(config), args.output)
