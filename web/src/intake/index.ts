import { date, esc, icon, localISO, money } from "../shared";
import type { Transaction } from "../types";

export function intakeMarkup(asOf: string, candidates: Transaction[] = [], reference = "REF-7Q2M",
                             analyst = "ANL-07", error = "") {
  return `<form id="intake-form" class="stack">
    <p class="subtle">Open a case against a fictional prepaid payment reference.</p>
    <label>Payment reference<input required name="reference" value="${esc(reference)}" pattern="[A-Z][A-Z0-9_\\-]{1,47}"></label>
    <label>Analyst alias<input required name="analyst" value="${esc(analyst)}" pattern="[A-Z][A-Z0-9_\\-]{1,47}"></label>
    <label>Opening time · IST<input required name="opened" type="datetime-local" step="1" value="${localISO(asOf)}"></label>
    ${candidates.length ? `<fieldset><legend>Select the payment by date and amount</legend>
      ${candidates.map((row) => `<label class="option"><input type="radio" name="seed" required value="${esc(row.eventId)}">
        <span><b>${money(row.amountPaise)}</b> · ${date(row.occurredAt)}<small>${esc(row.eventId)} · ${esc(row.fromAlias)} → ${esc(row.toAlias)}</small></span>
      </label>`).join("")}</fieldset>` : ""}
    ${error ? `<p class="error" role="alert">${esc(error)}</p>` : ""}
    <button class="button primary" type="submit">${icon("case", 17)} Open case</button>
  </form>`;
}
