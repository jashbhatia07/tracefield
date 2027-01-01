import { RequestError } from "./shared";
import type { AnalystEvent, Draft, DraftStatement, History, Replay, Showcase, Transaction } from "./types";
import type { Benchmark, RankHistory } from "./benchmark";

type Profile = { replay: Replay; draft: Draft; memo: string };
type HostedData = {
  fixture: Showcase & { events: Transaction[] };
  profiles: Record<string, Profile>;
  benchmarks: Record<string, { evaluation: Benchmark; latency: unknown }>;
};
type Input = Record<string, unknown>;
const drafts = new Map<string, Draft>();
const caseHistory: History = {revision: 0, entries: []};
const rankHistory = new Map<string, RankHistory>();
let data: Promise<HostedData> | undefined;

function fixtureData() {
  data ??= fetch(new URL("hosted-data.json", document.baseURI)).then((response) => {
    if (!response.ok) throw new Error("The synthetic demo fixture could not be loaded.");
    return response.json() as Promise<HostedData>;
  });
  return data;
}

function findProfile(all: HostedData, runId: unknown) {
  const profile = Object.values(all.profiles).find((item) => item.replay.trace.runId === runId);
  if (!profile) throw new RequestError(404, "Replay is unavailable in the public demo.");
  return profile;
}

function append(profile: Profile, actorAlias: string, type: AnalystEvent["type"], decision: string,
                rationale: string, evidenceIds: string[], previousRevision = caseHistory.revision) {
  if (caseHistory.revision !== previousRevision) throw new RequestError(409, "The demo review has changed.");
  const event: AnalystEvent = {auditId: `DEMO-${crypto.randomUUID()}`,
    caseId: profile.replay.trace.query.caseId, traceRunId: profile.replay.trace.runId,
    timestamp: new Date().toISOString(), type, actorAlias, previousRevision, decision, rationale, evidenceIds};
  caseHistory.entries.push({revision: ++caseHistory.revision, event});
}

function annotation(candidate: Input, profile: Profile, index: number): DraftStatement {
  const visible = new Set(profile.replay.ledger.map((row) => row.eventId));
  const ids = Array.isArray(candidate.evidenceIds) ? candidate.evidenceIds.map(String) : [];
  const text = String(candidate.text ?? "").trim();
  const reasons: string[] = [];
  if (!ids.length || !ids.every((id) => visible.has(id))) reasons.push("Select evidence visible in this replay.");
  if (candidate.kind !== "inference" || candidate.factId) reasons.push("The demo accepts analyst inferences.");
  if (!text || text.length > 1200) reasons.push("Enter an inference within 1,200 characters.");
  return {statementId: `DEMO-PROP-${index}`, kind: "inference", factId: null, evidenceIds: ids, text,
    status: reasons.length ? "rejected" : "needs_review", reasons};
}

export async function hostedRequest(path: string, input?: unknown): Promise<unknown> {
  const all = await fixtureData();
  const body = (input ?? {}) as Input;
  if (path === "/showcase") {
    const {events: _events, ...showcase} = all.fixture;
    return showcase;
  }
  if (path === "/benchmarks") return {runs: Object.keys(all.benchmarks)};

  const [, group, id, action, runId] = path.split("/").map(decodeURIComponent);
  if (group === "benchmarks" && all.benchmarks[id]) {
    const run = all.benchmarks[id];
    if (!action) return run.evaluation;
    if (action === "latency") return run.latency;
    if (action === "review") {
      const history = rankHistory.get(id) ?? {revision: 0, entries: []};
      if (input !== undefined) {
        if (body.previousRevision !== history.revision) throw new RequestError(409, "The demo review has changed.");
        const alert = run.evaluation.alerts.find((row) => row.alertId === body.alertId);
        if (!alert) throw new RequestError(422, "Select a held-out alert.");
        history.entries.push({revision: ++history.revision, alertId: alert.alertId,
          actorAlias: String(body.actorAlias), rationale: String(body.rationale), decision: String(body.decision),
          threshold: Number(body.threshold), score: alert.model, modelVersion: run.evaluation.modelVersion,
          thresholdVersion: "score-gte-v1"});
        rankHistory.set(id, history);
        return {revision: history.revision};
      }
      return history;
    }
  }

  const complaint = all.fixture.complaint;
  if (group !== "cases" || id !== complaint.caseId) throw new RequestError(404, "Case is unavailable in the public demo.");
  if (!action) return {complaint};
  if (action === "trace") {
    if (runId) return findProfile(all, runId).replay;
    const profile = Object.values(all.profiles).find((item) =>
      Date.parse(item.replay.trace.query.asOf) === Date.parse(String(body.asOf)) &&
      item.replay.trace.query.horizonMinutes === body.horizonMinutes && item.replay.trace.query.maxHops === body.maxHops);
    if (!profile) throw new RequestError(422, "Choose one of the bundled replay presets.");
    if (!caseHistory.entries.some(({event}) => event.traceRunId === profile.replay.trace.runId)) {
      append(profile, complaint.analystAlias, "trace_run", "computed", "Opened the bundled Python replay.",
        [profile.replay.seedEventId]);
    }
    return profile.replay;
  }
  if (action === "review" && input === undefined) return caseHistory;
  const profile = findProfile(all, runId ?? body.traceRunId);
  const traceId = profile.replay.trace.runId;
  const draft = drafts.get(traceId) ?? profile.draft;
  if (action === "review") {
    const ids = Array.isArray(body.evidenceIds) ? body.evidenceIds.map(String) : [];
    if (!ids.length || ids.some((id) => !profile.replay.ledger.some((row) => row.eventId === id))) {
      throw new RequestError(422, "Select evidence visible in this replay.");
    }
    append(profile, String(body.actorAlias), "review_override", String(body.decision),
      String(body.rationale).trim(), ids, Number(body.previousRevision));
    return {revision: caseHistory.revision};
  }
  if (action === "draft") {
    if (input === undefined) return draft;
    const statements = [...draft.statements];
    for (const proposal of Array.isArray(body.proposals) ? body.proposals : []) {
      const next = annotation(proposal as Input, profile, statements.length + 1);
      if (!statements.some((row) => row.text === next.text && row.evidenceIds.join() === next.evidenceIds.join())) {
        statements.push(next);
      }
    }
    const nextDraft = {...draft, statements};
    append(profile, String(body.actorAlias), "draft_verify", "draft_saved", "Saved a browser demo draft.",
      draft.facts.flatMap((fact) => fact.evidenceIds).filter((id, index, ids) => ids.indexOf(id) === index),
      Number(body.previousRevision));
    drafts.set(traceId, nextDraft);
    return nextDraft;
  }
  if (action === "export") return {formatVersion: 1, complaint, fixture: all.fixture,
    replay: profile.replay, draft, history: caseHistory.entries};
  if (action === "memo") {
    const lines = ["", "## Demo review notes", ""];
    for (const item of draft.statements.filter((row) => row.status === "needs_review")) {
      lines.push(`- Inference · ${item.text.replace(/\s+/g, " ")} · ${item.evidenceIds.join(", ")}`);
    }
    for (const {event} of caseHistory.entries) {
      if (event.traceRunId === traceId && event.type === "review_override") {
        lines.push(`- ${event.decision} · ${event.rationale.replace(/\s+/g, " ")} · ${event.evidenceIds.join(", ")}`);
      }
    }
    return lines.length > 3 ? profile.memo + lines.join("\n") + "\n" : profile.memo;
  }
  throw new RequestError(404, "This route is unavailable in the public demo.");
}
