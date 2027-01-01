import { esc, icon } from "../shared";
import type { Draft, Replay } from "../types";

export function draftMarkup(draft: Draft | undefined, replay: Replay, selected: string) {
  if (!draft) return '<p class="panel-content subtle">Loading evidence-linked draft…</p>';
  const states = { verified: "Verified", needs_review: "Needs review", rejected: "Rejected" };
  return `<div class="panel-content stack">
    <div class="draft-meta"><span class="badge pending">${esc(draft.reviewStatus)}</span><span>${esc(draft.mode)}</span></div>
    ${draft.statements.map((statement) => `<article class="statement ${statement.status}">
      <div><span>${statement.kind === "ledger_fact" ? "Ledger fact" : statement.kind === "inference" ? "Analyst inference" : "Review note"}</span>
         <b>${esc(states[statement.status])}</b></div>
      <p>${esc(statement.text)}</p>
      ${statement.reasons.map((reason) => `<small>${esc(reason)}</small>`).join("")}
      ${statement.evidenceIds.filter((id) => replay.ledger.some((row) => row.eventId === id)).map((id) =>
        `<button data-event="${esc(id)}" class="text-button">${esc(id)}</button>`).join(" ")}
    </article>`).join("")}
    <div class="section-rule"></div>
    <h3>Open questions</h3><ul class="question-list">${draft.openQuestions.map((question) => `<li>${esc(question)}</li>`).join("")}</ul>
    <form id="draft-form" class="stack">
      <label>Analyst inference<textarea name="inference" maxlength="1200" placeholder="Optional observation for a second reviewer"></textarea></label>
      <label>Linked evidence<select name="evidence">${replay.ledger.map((row) => `<option value="${esc(row.eventId)}"
        ${row.eventId === selected ? "selected" : ""}>${esc(row.eventId)}</option>`).join("")}</select></label>
      <button class="button primary" type="submit">${icon("check", 16)} Verify and save draft</button>
    </form>
    <a class="button" href="/api/cases/${encodeURIComponent(replay.trace.query.caseId)}/memo/${replay.trace.runId}">
      ${icon("download", 16)} Download draft memo</a>
  </div>`;
}
