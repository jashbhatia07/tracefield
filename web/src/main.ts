import "./style.css";
import { hostedDemo } from "./demo-settings";
import { api, asIST, date, esc, icon, localISO, money, RequestError, time } from "./shared";
import { intakeMarkup } from "./intake";
import { drawGraph, graphMarkup, timelineMarkup } from "./trace/graph";
import { evidenceMarkup, reviewMarkup } from "./review";
import { draftMarkup } from "./draft";
import { benchmarkMarkup, componentMarkup, thresholdMarkup } from "./benchmark";
import type { Benchmark, RankHistory } from "./benchmark";
import type { Complaint, Draft, History, Replay, Showcase, TraceQuery, Transaction } from "./types";

const app = document.querySelector<HTMLDivElement>("#app")!;
let showcase: Showcase;
let complaint: Complaint;
let replay: Replay;
let history: History = { revision: 0, entries: [] };
let draft: Draft | undefined;
let selected = "EV-503";
let panel: "evidence" | "draft" | "review" = "evidence";
let section: "case" | "benchmark" = "case";
let showContext = true;
let graphExpanded = false;
let toastTimer: ReturnType<typeof setTimeout> | undefined;
let intent = 0;
let bench: Benchmark | undefined;
let benchOptions: string[] = [];
let rankingHistory: RankHistory = {revision: 0, entries: []};
let threshold = .5;
let average = "";
let selectedAlert = "";
const path = () => `/cases/${encodeURIComponent(complaint.caseId)}`;
const tabs = [{id: "evidence", label: "Ledger", icon: "layers"}, {id: "draft", label: "Draft", icon: "file"},
  {id: "review", label: "Review", icon: "check"}] as const;

function shell(body: string) {
  return `<header class="masthead">
    <div class="mast-inner">
      <a class="brand" href="/" aria-label="Tracefield home"><span class="brand-logo">${icon("logo", 29)}</span>
        <span><b>Tracefield</b><small>INVESTIGATION WORKBENCH</small></span></a>
      <nav class="nav" aria-label="Workbench views">
        <button data-nav="case" class="${section === "case" ? "active" : ""}" aria-pressed="${section === "case"}">${icon("case", 17)} Case workspace</button>
        <button data-nav="benchmark" class="${section === "benchmark" ? "active" : ""}" aria-pressed="${section === "benchmark"}">${icon("chart", 18)} Benchmarks</button>
      </nav>
      <div class="mast-end"><span class="synthetic"><i></i> ${hostedDemo ? "Public fixture demo" : "Synthetic environment"}</span>
        <span class="avatar" title="Analyst ${esc(complaint?.analystAlias ?? "ANL-07")}">${esc((complaint?.analystAlias ?? "ANL-07").slice(-2))}</span></div>
    </div>
  </header>
  <main class="workspace">${hostedDemo ?
    `<div class="demo-banner"><span>${icon("info", 16)} Public demo · Bundled synthetic replays · Reviews stay in this tab</span>
    <a href="https://github.com/jashbhatia07/tracefield">Source on GitHub</a></div>` : ""}${body}</main>
  <dialog id="intake-dialog"><div class="dialog-head"><h2>Open a case</h2><button aria-label="Close case intake" class="icon-button" id="close-intake">${icon("close")}</button></div>
    <div id="intake-body"></div></dialog>
  <div id="toast" role="status"></div>`;
}

function heading() {
  return `<div class="case-heading"><div>
    <div class="crumb"><button data-showcase>Investigations</button><span>/</span><span class="mono">${esc(complaint.caseId)}</span></div>
    <h1>Payment investigation</h1>
    <div class="case-meta"><span class="badge pending"><i></i> Open case</span>
      <span>Reference <b class="mono">${esc(complaint.referenceAlias)}</b></span>
      <span class="meta-sep"></span><span>Opened ${date(complaint.openedAt)}</span></div>
    </div><div class="heading-actions">
      ${hostedDemo ? "" : `<button class="button" id="new-case">${icon("plus", 17)} New case</button>`}
      <a class="button dark" href="/api${path()}/export/${replay.trace.runId}">${icon("download", 17)} Export replay</a>
    </div></div>`;
}

function replayBar() {
  const query = replay.trace.query;
  const before = new Date(showcase.replays.before).getTime() === new Date(query.asOf).getTime();
  const after = new Date(showcase.replays.after).getTime() === new Date(query.asOf).getTime();
  return `<form class="replay-bar" id="replay-form">
    <div class="replay-title"><div class="replay-icon">${icon("clock", 21)}</div><div><b>As-of replay</b><small>Receipt cutoff · IST</small></div></div>
    <div class="replay-controls">
      ${complaint.caseId === showcase.complaint.caseId ? `<div class="segmented" aria-label="Replay presets">
        <button class="${before ? "active" : ""}" type="button" data-preset="before" aria-pressed="${before}">Before reversal</button>
        <button class="${after ? "active" : ""}" type="button" data-preset="after" aria-pressed="${after}">After reversal</button></div>` : ""}
      ${hostedDemo ? `<span class="demo-cutoff mono">${time(query.asOf)} IST</span>` : `<input aria-label="Replay date and time in IST" type="datetime-local" step="1" name="asOf" value="${localISO(query.asOf)}" required>
      <details class="trace-options"><summary class="button">${icon("sliders", 16)}<span>Settings</span></summary><div class="stack">
        <label>Horizon · minutes <input name="horizon" type="number" min="1" max="28800" value="${query.horizonMinutes}"></label>
        <label>Maximum hops <input name="hops" type="number" min="0" max="8" value="${query.maxHops}"></label></div>
      </details>
      <button class="button primary" type="submit">${icon("play", 14)} Run replay</button>`}
    </div>
  </form>`;
}

function caseMarkup() {
  const seed = replay.ledger.find((row) => row.eventId === replay.seedEventId)!;
  const reversals = replay.trace.edges.filter((row) => row.relation === "reversal").length;
  const stats = [
    ["Reported amount", money(seed.amountPaise), "case", esc(seed.eventId)],
    ["Trace movements", replay.trace.edges.length, "graph", `${replay.trace.edges.length - reversals} payments · ${reversals} reversal${reversals === 1 ? "" : "s"}`],
    ["Trace accounts", replay.trace.nodes.length, "layers", "In the traced movements"],
    ["Linked reversals", reversals, "replay", reversals ? "Visible at this cutoff" : "None received in replay"],
  ];
  const row = replay.ledger.find((item) => item.eventId === selected) ?? seed;
  return `${heading()}${replayBar()}
    <div class="stats">${stats.map(([label, value, symbol, note]) =>
      `<article class="stat"><div><span>${label}</span><i>${icon(String(symbol), 18)}</i></div>
      <strong>${value}</strong><small>${note}</small></article>`).join("")}</div>
    <div class="work-grid ${graphExpanded ? "expanded" : ""}">
      <div class="left-stack">
        <section class="card graph-card">
          <div class="card-header"><div><h2>Movement graph</h2><p>Follow the reported payment and inspect each movement.</p></div>
            <label class="toggle"><input type="checkbox" id="context-toggle" ${showContext ? "checked" : ""}>
              <span></span> Context</label></div>
          ${graphMarkup(replay, showcase.aliases, selected, showContext)}
          <div class="graph-legend"><span><i class="legend seed"></i> Reported payment</span>
            <span><i class="legend downstream"></i> Possible downstream</span>
            <span><i class="legend reverse"></i> Reversal</span>
            <span><i class="legend context"></i> Competing inflow</span></div>
        </section>
        <section class="card timeline-card">
          <div class="card-header"><div><h2>Event timeline</h2><p>Ordered by occurrence, filtered by receipt.</p></div>
            <span class="badge neutral">${replay.ledger.length} visible records</span></div>
          ${timelineMarkup(replay, selected)}
        </section>
      </div>
      <aside class="card inspector">
        <div class="card-header"><div><h2>Evidence review</h2><p>Inspect ledger records and record decisions.</p></div><span class="inspector-icon">${icon("file", 21)}</span></div>
        <div class="panel-tabs" aria-label="Review panels">${tabs.map((tab) => `<button data-panel="${tab.id}" aria-pressed="${panel === tab.id}"
          class="${panel === tab.id ? "active" : ""}">${icon(tab.icon, 16)} ${tab.label}</button>`).join("")}</div>
        ${panel === "evidence" ? evidenceMarkup(row, replay, showcase.aliases) : panel === "draft" ?
          draftMarkup(draft, replay, selected) : reviewMarkup(history, replay, selected)}
      </aside>
    </div>
    <details class="trace-details">
      <summary>${icon("info", 17)} Replay details <span class="mono">${esc(replay.trace.runId)} ${icon("chevron", 16)}</span></summary>
      <div><p>${esc(replay.trace.datasetVersion)} · ${esc(replay.trace.algorithmVersion)} · ${replay.trace.query.maxHops} hops ·
      ${replay.trace.query.horizonMinutes} minutes · ${time(replay.trace.query.asOf)} IST cutoff</p>
      ${replay.trace.truncated ? '<p class="warning">Replay scope was truncated.</p>' : ""}
      <ul>${replay.trace.limits.map((item) => `<li>${esc(item)}</li>`).join("")}</ul></div>
    </details>`;
}

async function run(query: TraceQuery, caseToOpen = complaint) {
  const request = ++intent;
  const casePath = `/cases/${encodeURIComponent(caseToOpen.caseId)}`;
  const result = await api<Replay>(`${casePath}/trace`, query);
  const nextHistory = await api<History>(`${casePath}/review`);
  if (request !== intent) return;
  complaint = caseToOpen;
  replay = result;
  history = nextHistory;
  draft = undefined;
  if (!replay.ledger.some((row) => row.eventId === selected)) selected = replay.seedEventId;
  window.history.replaceState(null, "", `?case=${encodeURIComponent(complaint.caseId)}&run=${replay.trace.runId}`);
  render();
  if (panel === "draft") await loadDraft();
}

async function loadDraft() {
  const runId = replay.trace.runId;
  const result = await api<Draft>(`${path()}/draft/${runId}`);
  if (replay.trace.runId !== runId) return;
  draft = result;
  if (panel === "draft" && section === "case") render();
}

function notify(message: string, error = false) {
  const toast = document.querySelector<HTMLElement>("#toast")!;
  toast.className = error ? "visible error-toast" : "visible";
  toast.textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toast.className = ""; }, 5000);
}

async function safe(action: () => Promise<unknown>) {
  try { await action(); }
  catch (reason) { notify(reason instanceof Error ? reason.message : "Request failed.", true); }
}

async function openBench(requested?: string) {
  if (!benchOptions.length) benchOptions = (await api<{runs: string[]}>("/benchmarks")).runs;
  const target = requested ?? bench?.runId ?? benchOptions.slice().sort((a, b) =>
    a.localeCompare(b, undefined, {numeric: true})).at(-1);
  if (!target) { render(); return; }
  const [result, recorded] = await Promise.all([
    api<Benchmark>(`/benchmarks/${target}`), api<RankHistory>(`/benchmarks/${target}/review`),
  ]);
  bench = result;
  rankingHistory = recorded;
  if (requested || !selectedAlert) { threshold = result.defaultThreshold; selectedAlert = result.alerts[0]?.alertId ?? ""; }
  if (section === "benchmark") render();
}

function repaintGraph() {
  if (replay && section === "case") drawGraph(replay, showContext);
}
window.addEventListener("resize", repaintGraph);

function render() {
  const scroll = window.scrollY;
  app.innerHTML = shell(section === "case" ? caseMarkup() : `
    <div class="case-heading"><div><div class="crumb">Evaluation</div><h1>Benchmarks</h1>
      <p class="bench-subheading">Synthetic ranking quality and trace performance.</p></div></div>
      ${bench ? benchmarkMarkup(bench, benchOptions, threshold, average, selectedAlert, rankingHistory) :
        "<div class='card panel-content'>No measured benchmark loaded.</div>"}`);
  repaintGraph();
  window.scrollTo(0, scroll);
}

function intake(asOf: string, candidates?: Transaction[], reference?: string, analyst?: string, error?: string) {
  const dialog = document.querySelector<HTMLDialogElement>("#intake-dialog")!;
  dialog.querySelector("#intake-body")!.innerHTML = intakeMarkup(asOf, candidates, reference, analyst, error);
  if (!dialog.open) dialog.showModal();
}

app.addEventListener("click", (event) => {
  const clicked = event.target as HTMLElement;
  const link = clicked.closest<HTMLAnchorElement>('a[href^="/api/"]');
  if (hostedDemo && link) {
    event.preventDefault();
    void safe(async () => {
      const route = new URL(link.href).pathname.slice(4);
      const data = await api<unknown>(route);
      const markdown = typeof data === "string";
      const content = markdown ? data : JSON.stringify(data, null, 2);
      const download = URL.createObjectURL(new Blob([content],
        {type: markdown ? "text/markdown;charset=utf-8" : "application/json"}));
      const anchor = document.createElement("a");
      anchor.href = download;
      anchor.download = link.download || (markdown ? `${complaint.caseId}-memo.md` : `${complaint.caseId}-replay.json`);
      anchor.click();
      setTimeout(() => URL.revokeObjectURL(download), 1000);
    });
    return;
  }
  const element = (event.target as HTMLElement).closest<HTMLElement>("button");
  if (!element) return;
  const data = element.dataset;
  if (data.nav) {
    section = data.nav as typeof section;
    window.scrollTo(0, 0);
    render();
    if (section === "benchmark") void safe(() => openBench());
  } else if ("showcase" in data) {
    selected = "EV-503";
    panel = "evidence";
    void safe(() => run(showcase.defaultQuery, showcase.complaint));
  } else if (data.preset) {
    const key = data.preset as keyof Showcase["replays"];
    void safe(() => run({...replay.trace.query, asOf: showcase.replays[key]}));
  } else if (data.event) {
    selected = data.event;
    panel = "evidence";
    render();
  } else if (data.panel) {
    panel = data.panel as typeof panel;
    render();
    if (panel === "draft" && !draft) void safe(loadDraft);
  } else if (data.rankAlert && bench) {
    selectedAlert = data.rankAlert;
    const select = document.querySelector<HTMLSelectElement>("#rank-alert")!;
    select.value = selectedAlert;
    document.querySelector("#rank-components")!.innerHTML = componentMarkup(bench, selectedAlert);
    select.focus();
  } else if (element.id === "new-case") {
    intake(showcase.replays.after);
  } else if (element.id === "close-intake") {
    document.querySelector<HTMLDialogElement>("#intake-dialog")!.close();
  } else if (element.id === "graph-fit") {
    graphExpanded = !graphExpanded;
    render();
  }
});

app.addEventListener("input", (event) => {
  const target = event.target as HTMLInputElement;
  if (target.id === "context-toggle") {
    showContext = target.checked;
    render();
    document.querySelector<HTMLInputElement>("#context-toggle")?.focus();
  }
  if (!bench) return;
  if (target.id === "threshold") threshold = Number(target.value);
  else if (target.id === "review-time") average = target.value;
  else return;
  document.querySelector("#threshold-results")!.innerHTML = thresholdMarkup(bench, threshold, average);
});

app.addEventListener("change", (event) => {
  const target = event.target as HTMLSelectElement;
  if (target.id === "bench-run") void safe(() => openBench(target.value));
  if (target.id === "rank-alert" && bench) {
    selectedAlert = target.value;
    document.querySelector("#rank-components")!.innerHTML = componentMarkup(bench, selectedAlert);
  }
});

app.addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.target as HTMLFormElement;
  const body = Object.fromEntries(new FormData(form)) as Record<string, string>;
  const submitter = (event as SubmitEvent).submitter as HTMLButtonElement | null;
  if (submitter) submitter.disabled = true;
  const task = async () => {
    switch (form.id) {
      case "replay-form":
        await run({caseId: complaint.caseId, asOf: asIST(body.asOf),
          horizonMinutes: Number(body.horizon), maxHops: Number(body.hops)});
        break;
      case "intake-form": {
        const openedAt = asIST(body.opened);
        try {
          const next = await api<Complaint>("/cases", {referenceAlias: body.reference, analystAlias: body.analyst,
            openedAt, seedEventId: body.seed || null});
          panel = "evidence";
          await run({...showcase.defaultQuery, caseId: next.caseId, asOf: openedAt}, next);
        } catch (error) {
          if (error instanceof RequestError && error.status === 409 && typeof error.detail === "object" &&
              error.detail !== null && "candidates" in error.detail) {
            intake(openedAt, error.detail.candidates as Transaction[], body.reference, body.analyst, error.message);
          } else if (error instanceof Error) {
            intake(openedAt, undefined, body.reference, body.analyst, error.message);
          } else throw error;
        }
        break;
      }
      case "review-form":
        await api(`${path()}/review`, {traceRunId: replay.trace.runId, actorAlias: body.actor,
          previousRevision: history.revision, type: "review_override", decision: body.decision,
          rationale: body.rationale, evidenceIds: [body.evidence]});
        history = await api<History>(`${path()}/review`);
        render();
        notify("Review decision recorded.");
        break;
      case "draft-form": {
        const proposals = body.inference.trim() ? [{
          kind: "inference", factId: null, evidenceIds: [body.evidence], text: body.inference.trim(),
        }] : [];
        draft = await api<Draft>(`${path()}/draft`, {traceRunId: replay.trace.runId,
          actorAlias: complaint.analystAlias, previousRevision: history.revision, proposals});
        history = await api<History>(`${path()}/review`);
        render();
        notify("Draft verification recorded.");
        break;
      }
      case "rank-review":
        if (!bench) return;
        await api(`/benchmarks/${bench.runId}/review`, {actorAlias: body.actor, alertId: body.alert,
          previousRevision: rankingHistory.revision, decision: body.decision, rationale: body.rationale, threshold});
        await openBench();
        notify("Ranking review recorded.");
    }
  };
  void safe(task).finally(() => { if (submitter) submitter.disabled = false; });
});

async function start() {
  try {
    showcase = await api<Showcase>("/showcase");
    complaint = showcase.complaint;
    const params = new URLSearchParams(location.search);
    const requestedCase = params.get("case");
    const requestedRun = params.get("run");
    if (requestedCase && requestedRun) {
      try {
        const route = `/cases/${encodeURIComponent(requestedCase)}`;
        const [info, saved, logged] = await Promise.all([
          api<{complaint: Complaint}>(route), api<Replay>(`${route}/trace/${encodeURIComponent(requestedRun)}`),
          api<History>(`${route}/review`),
        ]);
        complaint = info.complaint; replay = saved; history = logged;
        if (!replay.ledger.some((row) => row.eventId === selected)) selected = replay.seedEventId;
        render();
        return;
      } catch { /* The preloaded fixture remains available if a saved link is missing. */ }
    }
    await run(showcase.defaultQuery);
  } catch (error) {
    app.innerHTML = `<main class="workspace"><h1>Workbench unavailable</h1><p>${esc(error instanceof Error ? error.message : "Startup failed")}</p>
      <a href="/" class="button">Retry</a></main>`;
  }
}
void start();
