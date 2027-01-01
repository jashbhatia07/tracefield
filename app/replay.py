import argparse
import json
from pathlib import Path

from app.ledger import Ledger
from app.schema import TraceQuery, Transaction
from app.trace import trace


def replay(bundle):
    expected = bundle["replay"]
    version = expected["trace"]["datasetVersion"]
    ledger = Ledger()
    try:
        ledger.load(version, [Transaction.model_validate(row) for row in bundle["fixture"]["events"]])
        ledger.index()
        [seed] = ledger.query("eventId = ?", [expected["seedEventId"]])
        result = trace(ledger, seed, TraceQuery.model_validate(expected["trace"]["query"]),
                       expected["settings"]["breadth"], expected["settings"]["resultCap"])
        if expected != result:
            raise ValueError("Exported replay differs from the reproduced replay")
        return result["trace"]["runId"]
    finally:
        ledger.db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("export", type=Path)
    args = parser.parse_args()
    print(f"Replay matched: {replay(json.loads(args.export.read_text()))}")
