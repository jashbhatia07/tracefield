from app.schema import DraftStatement


def verify(candidate, facts, visible, statement_id):
    evidence = candidate.evidenceIds
    reasons = []
    if not evidence or len(set(evidence)) != len(evidence) or not set(evidence) <= visible:
        reasons.append("Evidence IDs must uniquely identify records visible in this replay.")
    if candidate.kind == "ledger_fact":
        fact = facts.get(candidate.factId)
        if fact is None:
            reasons.append("Fact ID is outside the replay's verified bundle.")
        else:
            if evidence != fact["evidenceIds"]:
                reasons.append("Evidence does not match the structured fact.")
            if candidate.text.strip() not in fact["wordings"]:
                reasons.append("Wording differs from the approved templates for the visible ledger fields.")
    elif candidate.factId is not None:
        reasons.append("Analyst annotations cannot carry a ledger fact ID.")
    status = "rejected" if reasons else "verified" if candidate.kind == "ledger_fact" else "needs_review"
    return DraftStatement(statementId=statement_id, kind=candidate.kind, factId=candidate.factId,
                          evidenceIds=evidence, text=candidate.text, status=status, reasons=reasons)
