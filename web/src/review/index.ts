import { date, exactTime, esc, icon, money, time } from "../shared";
import type { History, Replay, Transaction } from "../types";

const labels: Record<string, string> = {
  retain_as_uncertain: "Retain as uncertain", exclude_from_review: "Exclude from review",
  escalate_to_second_review: "Escalate to second review", reviewed: "Reviewed",
  defer: "Defer", computed: "Replay created", draft_saved: "Draft verification saved",
};
export function evidenceMarkup(row: Transaction, replay: Replay, aliases: Record<string, string>) {
  const edge = replay.trace.edges.find((entry) => entry.eventId === row.eventId);
  const relation = edge?.relation === "temporally_connected" ? "Possible downstream" :
    edge?.relation === "seed" ? "Reported payment" : edge?.relation === "reversal" ? "Linked reversal" : "Competing inflow";
  const outstanding = replay.outstandingPaise[row.eventId];
  const uncertain = edge?.relation === "temporally_connected";
  const isMerchant = [row.fromAlias, row.toAlias].some((item) => aliases[item] === "Adjacent merchant");
  return `<div class="evidence-content">
    <div class="evidence-kicker"><span class="mono">${esc(row.eventId)}</span><span class="badge ledger"><i></i> Observed ledger</span></div>
    <div class="evidence-amount">${money(row.amountPaise)}</div>
    <div class="movement"><span>${esc(row.fromAlias)}</span>${icon("arrow", 16)}<span>${esc(row.toAlias)}</span></div>
    <dl class="evidence-fields">
      <div><dt>Reference</dt><dd class="mono">${esc(row.referenceAlias)}</dd></div>
      <div><dt>Rail</dt><dd>${esc(row.rail.replace("_demo", "").toUpperCase())} demo</dd></div>
      <div><dt>Occurred</dt><dd>${date(row.occurredAt)} · ${exactTime(row.occurredAt)} IST</dd></div>
      <div><dt>Received</dt><dd>${date(row.receivedAt)} · ${exactTime(row.receivedAt)} IST</dd></div>
      <div><dt>Relationship</dt><dd>${relation}</dd></div>
      <div><dt>${row.reversesEventId ? "Adjusts" : "Ledger outstanding"}</dt><dd>${row.reversesEventId ?
        `<button class="text-button" data-event="${esc(row.reversesEventId)}">${esc(row.reversesEventId)}</button>` :
        outstanding !== undefined ? money(outstanding) : "Context only"}</dd></div>
    </dl>
    ${edge ? `<div class="bound-card ${uncertain ? "uncertain" : ""}">
      <div>${icon("info", 17)} <strong>${row.kind === "reversal" ? "Adjustment attribution" :
        uncertain ? "Possible disputed-source attribution" : "Disputed seed amount"}</strong></div>
      <b>${money(edge.attributedPaiseMin)}${edge.attributedPaiseMin === edge.attributedPaiseMax ? "" : ` – ${money(edge.attributedPaiseMax)}`}</b>
      ${edge.limitReason ? `<p>${esc(edge.limitReason)}</p>` : ""}
      ${isMerchant ? "<p>Adjacent merchant · connection remains uncertain.</p>" : ""}
      ${edge.parentEventIds.length ? `<div class="parent-links">Linked evidence ${edge.parentEventIds.map((id) =>
        `<button class="text-button" data-event="${esc(id)}">${esc(id)}</button>`).join("")}</div>` : ""}
    </div>` : `<div class="bound-card uncertain"><div>${icon("info", 17)} <strong>Possible competing funds</strong></div>
      <p>This observed inflow contributes to uncertainty about the source of later payments.</p></div>`}
  </div>`;
}

export function reviewMarkup(history: History, replay: Replay, selected: string) {
  const entries = history.entries.filter((entry) => entry.event.traceRunId === replay.trace.runId);
  return `<div class="panel-content stack">
    <form id="review-form" class="stack">
      <label>Evidence<select name="evidence" required>${replay.ledger.map((row) =>
        `<option value="${esc(row.eventId)}" ${row.eventId === selected ? "selected" : ""}>${esc(row.eventId)} · ${money(row.amountPaise)}</option>`).join("")}</select></label>
      <label>Decision<select name="decision">${Object.entries(labels).slice(0, 3).map(([value, title]) =>
        `<option value="${value}">${title}</option>`).join("")}</select></label>
      <label>Reviewer alias<input name="actor" value="ANL-12" required></label>
      <label>Rationale<textarea name="rationale" required minlength="3" maxlength="1400" placeholder="Record why you made this decision"></textarea></label>
      <button class="button primary" type="submit">${icon("check", 16)} Record decision</button>
    </form>
    <div class="section-rule"></div>
    <h3>Review history</h3>
    ${entries.length ? entries.slice().reverse().map(({revision, event}) =>
      `<article class="history-item">
        <div><b>${esc(labels[event.decision] ?? event.decision)}</b><span class="mono">Rev ${revision}</span></div>
        <small>${esc(event.actorAlias)} · ${date(event.timestamp)} · ${time(event.timestamp)} IST</small>
        <p>${esc(event.rationale)}</p>
        ${event.evidenceIds.map((id) => `<button class="text-button" data-event="${esc(id)}">${esc(id)}</button>`).join(" ")}
      </article>`).join("") : "<p class='subtle'>No entries for this replay.</p>"}
  </div>`;
}
