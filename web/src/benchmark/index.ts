import { esc, icon } from "../shared";

interface Alert {
  alertId: string;
  family: string;
  label: 0 | 1;
  baseline: number;
  model: number;
  eventId: string;
  knownLinkedBenign: boolean;
  contributions: Record<string, number>;
}
type Measure = {precision: number | null; recall: number | null; alertsReviewed: number;
  coveredPositiveFamilies: number; positiveFamilies: number; caseFamilyCoverage: number | null; exact?: boolean};
type RunStats = {p50Ms: number; p95Ms: number; samples: number};
export interface Benchmark {
  runId: string;
  datasetVersion: string;
  modelVersion: string;
  baselineVersion: string;
  defaultThreshold: number;
  alerts: Alert[];
  comparison: {
    capacity: number;
    fixedCapacity: { baseline: Measure; model: Measure };
    matchedRecall: { target: number; baseline: Measure; model: Measure };
  };
  eligibility: {
    candidateAlerts: number;
    eligibleAlerts: number;
    duplicatesRemoved: number;
    connectedComponentsDisjoint: boolean;
    chronologicalBoundary: boolean;
    support: Record<string, {alerts: number; positive: number; knownLinkedBenign: number; families: number}>;
  };
  latency: {
    transactions: number; maxHops: number; horizonMinutes: number; breadth: number; resultCap: number;
    hardware: { os: string; cpu?: string; memory?: string; architecture: string; duckdbThreads: number };
    setup: {warm: string; cold_connection: string};
    summary: {warm: RunStats; cold_connection: RunStats};
  };
  targets: {warmP95Ms: number};
}
export interface RankHistory {
  revision: number;
  entries: {revision: number; alertId: string; decision: string; rationale: string; actorAlias: string;
    threshold: number; score: number; modelVersion: string; thresholdVersion: string}[];
}
const pct = (n: number | null) => n === null ? "—" : `${(n * 100).toFixed(1)}%`;
const fmt = (n: number) => n.toLocaleString("en-IN");
const metricsRow = (title: string, value: Measure) => `<tr><th scope="row">${title}</th>
  <td>${pct(value.precision)}</td><td>${pct(value.recall)}</td><td>${value.alertsReviewed}</td>
  <td>${value.coveredPositiveFamilies} / ${value.positiveFamilies}${value.exact === false ? " · next threshold at or above target" : ""}</td></tr>`;

export function benchmarkMarkup(data: Benchmark, options: string[], threshold: number, average: string,
                                selected: string, history: RankHistory) {
  return `<div class="benchmark-page">
    <div class="bench-row"><label>Measured benchmark<select id="bench-run">${options.map((id) =>
      `<option value="${esc(id)}" ${id === data.runId ? "selected" : ""}>${esc(id)}</option>`).join("")}</select></label>
      <a class="button" href="/api/benchmarks/${encodeURIComponent(data.runId)}/latency" download="trace-latency.json">${icon("download", 16)} Raw latency samples</a>
    </div>
    <div class="bench-grid">
      <section class="card bench-card">
        <div class="card-header"><div><h2>Ranking comparison</h2><p>Held-out synthetic alert families</p></div>
          <span class="badge ledger">${data.alerts.length} test alerts</span></div>
        <div class="panel-content bench-table">
          <table><thead><tr><th scope="col">Fixed capacity · ${data.comparison.capacity}</th><th>Precision</th><th>Recall</th><th>Reviewed</th><th>Families</th></tr></thead>
            <tbody>${metricsRow("Interpretable baseline", data.comparison.fixedCapacity.baseline)}
              ${metricsRow("Graph-assisted LightGBM", data.comparison.fixedCapacity.model)}</tbody></table>
          <table><thead><tr><th>Matched recall · ${pct(data.comparison.matchedRecall.target)}</th><th>Precision</th><th>Recall</th><th>Reviewed</th><th>Families</th></tr></thead>
            <tbody>${metricsRow("Interpretable baseline", data.comparison.matchedRecall.baseline)}
              ${metricsRow("Graph-assisted LightGBM", data.comparison.matchedRecall.model)}</tbody></table>
        </div>
      </section>
      <section class="card bench-card">
        <div class="card-header"><div><h2>Trace latency</h2><p>${fmt(data.latency.transactions)} unique transactions · ${data.latency.maxHops} hops</p></div>${icon("clock", 22)}</div>
        <div class="panel-content bench-table">
          <table><thead><tr><th>Setup</th><th>p50</th><th>p95</th><th>Samples</th></tr></thead>
            <tbody>${(["warm", "cold_connection"] as const).map((setup) => {
              const values = data.latency.summary[setup];
              return `<tr><th>${setup === "warm" ? "Warm connection" : "Fresh connection"}</th>
                <td>${values.p50Ms.toFixed(2)} ms</td><td>${values.p95Ms.toFixed(2)} ms</td><td>${values.samples}</td></tr>`;
            }).join("")}</tbody></table>
          <p class="subtle">${esc(data.latency.hardware.cpu ?? data.latency.hardware.architecture)}
            ${data.latency.hardware.memory ? `· ${esc(data.latency.hardware.memory)}` : ""} ·
            ${data.latency.hardware.duckdbThreads} DuckDB thread · ${data.latency.horizonMinutes} min horizon</p>
          <p class="subtle">${esc(data.latency.setup.warm)}. ${esc(data.latency.setup.cold_connection)}</p>
          <p class="subtle">Warm p95 target · ${data.targets.warmP95Ms} ms</p>
        </div>
      </section>
      <section class="card bench-card">
        <div class="card-header"><div><h2>Threshold explorer</h2><p>${esc(data.modelVersion)} · Score at or above threshold</p></div>${icon("sliders", 22)}</div>
        <div class="panel-content stack">
          <label>Decision threshold <input type="range" id="threshold" min="0" max="1" step=".01" value="${threshold}"></label>
          <div id="threshold-results">${thresholdMarkup(data, threshold, average)}</div>
          <label>Average review time per alert · minutes<input id="review-time" type="number" min="0" step=".25" value="${esc(average)}" placeholder="Enter minutes to model a scenario"></label>
        </div>
      </section>
      <section class="card bench-card">
        <div class="card-header"><div><h2>Eligibility and split checks</h2><p>${data.eligibility.eligibleAlerts} / ${data.eligibility.candidateAlerts} eligible alerts</p></div>${icon("check", 22)}</div>
        <div class="panel-content bench-table">
          <table><thead><tr><th>Cohort</th><th>Alerts</th><th>Positive</th><th>Linked benign</th><th>Families</th></tr></thead>
            <tbody>${Object.entries(data.eligibility.support).map(([split, n]) =>
              `<tr><th>${esc(split)}</th><td>${n.alerts}</td><td>${n.positive}</td><td>${n.knownLinkedBenign}</td><td>${n.families}</td></tr>`).join("")}</tbody></table>
          <p class="subtle">Connected families disjoint · ${data.eligibility.connectedComponentsDisjoint ? "Pass" : "Fail"}</p>
          <p class="subtle">Chronological holdout · ${data.eligibility.chronologicalBoundary ? "Pass" : "Fail"}</p>
          <p class="subtle">${data.eligibility.duplicatesRemoved} repeated import rows removed.</p>
        </div>
      </section>
      <section class="card bench-card wide">
        <div class="card-header"><div><h2>Ranked alert review</h2><p>Contributions explain the raw model score. Review evidence to assess the alert.</p></div>${icon("file", 22)}</div>
        <div class="panel-content bench-review">
          <form id="rank-review" class="stack">
            <label>Held-out alert<select id="rank-alert" name="alert">${data.alerts.map((row) =>
              `<option value="${esc(row.alertId)}" ${selected === row.alertId ? "selected" : ""}>${esc(row.alertId)} · ${row.model.toFixed(3)}</option>`).join("")}</select></label>
            <div id="rank-components">${componentMarkup(data, selected)}</div>
            <label>Decision<select name="decision"><option value="reviewed">Reviewed</option><option value="defer">Defer</option></select></label>
            <label>Reviewer alias<input name="actor" value="ANL-12" required></label>
            <label>Rationale<textarea name="rationale" required minlength="3" maxlength="1400"></textarea></label>
            <button class="button primary" type="submit">${icon("check", 16)} Record model review</button>
          </form>
          <div><h3>Ranking review history</h3>${history.entries.length ? history.entries.slice().reverse().map((row) =>
            `<article class="history-item"><div><b>${esc(row.alertId)} · ${esc(row.decision)}</b><span class="mono">Rev ${row.revision}</span></div>
                <small>${esc(row.actorAlias)} · ${esc(row.modelVersion)} · ${esc(row.thresholdVersion)} · threshold ${row.threshold.toFixed(2)} · score ${row.score.toFixed(3)}</small>
                <p>${esc(row.rationale)}</p></article>`).join("") :
            "<p class='subtle'>No reviews recorded for this benchmark.</p>"}</div>
        </div>
      </section>
    </div>
  </div>`;
}

export function thresholdMarkup(data: Benchmark, threshold: number, average: string) {
  const tp = data.alerts.filter((row) => row.label && row.model >= threshold);
  const fp = data.alerts.filter((row) => !row.label && row.model >= threshold);
  const fn = data.alerts.filter((row) => row.label && row.model < threshold);
  const tn = data.alerts.filter((row) => !row.label && row.model < threshold);
  const examples = (rows: Alert[]) => rows.slice(0, 3).map((row) =>
    `<button type="button" class="text-button" data-rank-alert="${esc(row.alertId)}">${esc(row.alertId)} · ${row.model.toFixed(3)}</button>`).join("") || "None at this threshold";
  const minutes = Number(average);
  return `<div class="threshold-caption"><strong>${threshold.toFixed(2)}</strong><span>${tp.length + fp.length} alerts reviewed</span></div>
    <div class="matrix">${[["True positives", tp.length], ["False positives", fp.length],
      ["Misses", fn.length], ["True negatives", tn.length]].map(([label, value]) =>
        `<div><small>${label}</small><b>${value}</b></div>`).join("")}</div>
    <p class="subtle">Precision ${pct(tp.length + fp.length ? tp.length / (tp.length + fp.length) : null)}
      · Recall ${pct(tp.length / (tp.length + fn.length))}</p>
    <div class="bench-examples"><b>False positives</b>${examples(fp)}<b>Misses</b>${examples(fn)}</div>
    ${average !== "" && Number.isFinite(minutes) && minutes >= 0 ?
      `<p class="scenario">Scenario · ${((tn.length + fn.length) * minutes / 60).toFixed(2)} hours less review time than reviewing every test alert.</p>` : ""}`;
}

export function componentMarkup(data: Benchmark, selected: string) {
  const alert = data.alerts.find((row) => row.alertId === selected) ?? data.alerts[0];
  if (!alert) return "";
  return `<div class="components"><p class="subtle">${esc(alert.eventId)} · ${esc(alert.family)}
    ${alert.knownLinkedBenign ? "· linked benign example" : ""}</p>
    ${Object.entries(alert.contributions).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1])).map(([key, value]) =>
      `<div><span>${esc(key.replaceAll("_", " "))}</span><b>${value >= 0 ? "+" : ""}${value.toFixed(3)}</b></div>`).join("")}</div>`;
}
