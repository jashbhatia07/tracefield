import json
from datetime import timedelta, timezone
from pathlib import Path
import subprocess
from typing import Literal

from pydantic import Field

from app.schema import Alias, Record, Transaction
from app.verify import verify

IST = timezone(timedelta(hours=5, minutes=30))
OPEN_QUESTIONS = [
    "What were the opening balances and other available funds at the onward accounts?",
    "What additional records would corroborate or rule out disputed-source attribution?",
]


class Candidate(Record):
    kind: Literal["ledger_fact", "inference", "review_note"]
    factId: str | None = None
    evidenceIds: list[Alias] = Field(max_length=12)
    text: str = Field(min_length=1, max_length=1200)


def rupees(paise):
    return f"₹{paise // 100:,}.{paise % 100:02d}"


def fact_bundle(payload):
    facts = {}
    for item in payload["ledger"]:
        row = Transaction.model_validate(item)
        at = row.occurredAt.astimezone(IST).strftime("%Y-%m-%d %H:%M:%S IST")
        amount = rupees(row.amountPaise)
        date = f"{at}, {row.fromAlias} → {row.toAlias}"
        evidence = [row.eventId]
        if row.kind == "reversal":
            detail = f"reversed against {row.reversesEventId}"
            evidence.append(row.reversesEventId)
        else:
            detail = "prepaid payment"
        fact_id = f"FACT-{row.eventId}"
        facts[fact_id] = {
            "factId": fact_id, "evidenceIds": evidence, "ledger": item,
            "wordings": [
                f"{date}. {amount} {detail} · reference {row.referenceAlias}.",
                f"Reference {row.referenceAlias} records {amount} ({detail}) at {date}.",
            ],
        }
    return facts


def local_wording(executable: Path, model: Path, facts):
    prompt = ("Choose one approved wording for each fact. Return only JSON matching "
              '[{"kind":"ledger_fact","factId":"…","evidenceIds":["…"],"text":"…"}]. '
              "Copy wording and evidence verbatim. Facts: " +
              json.dumps([{k: v for k, v in fact.items() if k != "ledger"} for fact in facts.values()]))
    result = subprocess.run([str(executable), "-m", str(model), "--simple-io", "--no-display-prompt",
                             "--single-turn", "-n", "1600", "-p", prompt], cwd=model.parent,
                            capture_output=True, text=True, timeout=90, check=True)
    proposals = json.loads(result.stdout)
    if not isinstance(proposals, list) or len(proposals) > len(facts) * 2:
        raise ValueError("Unexpected model response")
    candidates = [Candidate.model_validate(item) for item in proposals]
    if any(candidate.kind != "ledger_fact" for candidate in candidates):
        raise ValueError("Model may propose factual wording only")
    return candidates


def build_draft(payload, proposals=(), local_model=None):
    facts = fact_bundle(payload)
    visible = {row["eventId"] for row in payload["ledger"]}
    templates = {
        fact_id: verify(Candidate(kind="ledger_fact", factId=fact_id, evidenceIds=fact["evidenceIds"],
                                  text=fact["wordings"][0]), facts, visible, fact_id)
        for fact_id, fact in facts.items()
    }
    model_status = "Template"
    candidates = list(proposals)
    if local_model:
        if any(statement.status != "verified" for statement in templates.values()):
            model_status = "Template · fact bundle requires review"
        else:
            try:
                candidates.extend(local_wording(*local_model, facts))
                model_status = "Local model · approved wordings checked"
            except (OSError, ValueError, subprocess.SubprocessError):
                model_status = "Template fallback · local model response unavailable"

    extras = []
    for index, proposal in enumerate(candidates, start=1):
        statement = verify(proposal, facts, visible, f"PROP-{index}")
        if statement.status == "verified":
            templates[statement.factId] = statement
        else:
            extras.append(statement)
    return {
        "reviewStatus": "Draft · second review pending",
        "mode": model_status,
        "facts": list(facts.values()),
        "statements": [statement.model_dump(mode="json")
                       for statement in [*templates.values(), *extras]],
        "openQuestions": OPEN_QUESTIONS,
    }


def memo(complaint, payload, draft, history):
    trace = payload["trace"]
    text = [
        f"# Investigation memo · {complaint.caseId}", "",
        f"**{draft['reviewStatus']}**", "",
        f"Reference `{complaint.referenceAlias}` · Replay `{trace['runId']}` · "
        f"Cutoff `{trace['query']['asOf']}`", "", "## Chronological ledger facts", "",
    ]
    for statement in draft["statements"]:
        if statement["kind"] != "ledger_fact" or statement["status"] != "verified":
            continue
        links = ", ".join(f"[{i}](#evidence-{i.lower()})" for i in statement["evidenceIds"])
        text.append(f"- {statement['text']} Evidence: {links}")
    notes = [row for row in draft["statements"] if row["status"] == "needs_review"]
    if notes:
        text.extend(["", "## Analyst annotations · second review pending", ""])
        for statement in notes:
            kind = "Inference" if statement["kind"] == "inference" else "Review note"
            note = " ".join(statement["text"].splitlines())
            links = ", ".join(f"[{i}](#evidence-{i.lower()})" for i in statement["evidenceIds"])
            text.append(f"- **{kind}.** {note} Evidence: {links}")
    text.extend(["", "## Open questions", ""])
    text.extend(f"- {question}" for question in draft["openQuestions"])
    text.extend(["", "## Review history", ""])
    for entry in history:
        event = entry["event"]
        if event["traceRunId"] == trace["runId"] and event["type"] in {"review_override", "alert_review"}:
            rationale = " ".join(event["rationale"].splitlines())
            links = ", ".join(f"[{i}](#evidence-{i.lower()})" for i in event["evidenceIds"])
            text.append(f"- Revision {entry['revision']} · {event['actorAlias']} · "
                        f"{event['decision']} · {rationale} · {links}")
    text.extend(["", "## Evidence index", ""])
    for row in payload["ledger"]:
        text.extend([f'<a id="evidence-{row["eventId"].lower()}"></a>',
                     f"- `{row['eventId']}` · occurred `{row['occurredAt']}` · "
                     f"received `{row['receivedAt']}` · `{row['referenceAlias']}`"])
    return "\n".join(text) + "\n"
