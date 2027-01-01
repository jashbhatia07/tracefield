import { esc, icon, money, time } from "../shared";
import type { Replay, Transaction } from "../types";

type Point = [number, number];
const W = 700;
const H = 300;
const fixturePoints: Record<string, Point> = {
  "AC-8F1": [83, 126], "AC-2K9": [266, 126], "AC-4M2": [469, 66],
  "AC-7R6": [469, 207], "AC-9T3": [620, 207], "AC-5P8": [266, 237],
};
const relation = (replay: Replay, row: Transaction) =>
  replay.trace.edges.find((edge) => edge.eventId === row.eventId)?.relation ?? "context";

export function graphMarkup(replay: Replay, aliases: Record<string, string>, selected: string, showContext: boolean) {
  const rows = replay.ledger.filter((row) => showContext || relation(replay, row) !== "context");
  const nodes = [...new Set(rows.flatMap((row) => [row.fromAlias, row.toAlias]))];
  const seed = rows.find((row) => row.eventId === replay.seedEventId)!;
  const points: Record<string, Point> = {};
  nodes.forEach((node, index) => {
    points[node] = fixturePoints[node] ?? [105 + (index % 4) * 160, 120 + Math.floor(index / 4) * 100];
  });
  const place = (point: Point) => `left:${point[0] / W * 100}%;top:${point[1] / H * 100}%`;
  const events = rows.map((row) => {
    const mode = relation(replay, row);
    const a = points[row.fromAlias];
    const b = points[row.toAlias];
    const center: Point = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - 12];
    if (mode === "reversal") { center[0] -= 4; center[1] -= 32; }
    else if (mode === "context") { center[0] += 56; center[1] += 28; }
    else if (a[0] === 266 && b[1] === 66) center[1] += 20;
    else if (a[0] === 266 && b[1] === 207) center[1] -= 4;
    return `<button class="edge-label ${mode} ${row.eventId === selected ? "is-selected" : ""}"
       style="${place(center)}" data-event="${esc(row.eventId)}" title="${esc(row.eventId)} · ${esc(mode)}">
       ${mode === "reversal" ? icon("replay", 13) : ""}${money(row.amountPaise)}</button>`;
  }).join("");
  return `<div class="graph-scene" id="graph-scene" aria-label="Movement graph">
    <canvas id="graph-lines" aria-hidden="true"></canvas>
    ${events}
    ${nodes.map((node) => {
      const type = node === seed.fromAlias ? "origin" : node === seed.toAlias ? "recipient" :
        !replay.trace.nodes.includes(node) ? "context" : "onward";
      return `<div class="graph-node ${type}" style="${place(points[node])}" title="${esc(node)}">
        <div class="node-orbit"><span>${icon(node === "AC-9T3" ? "case" : "dot", 21)}</span></div>
        <b>${esc(node)}</b><small>${esc(aliases[node] ?? (type === "origin" ? "Reported sender" : "Account alias"))}</small>
      </div>`;
    }).join("")}
    <div class="graph-actions">
      <button type="button" class="icon-button" id="graph-fit" aria-label="Expand movement graph" title="Expand movement graph">${icon("collapse", 16)}</button>
    </div>
  </div>`;
}

export function drawGraph(replay: Replay, showContext: boolean) {
  const canvas = document.querySelector<HTMLCanvasElement>("#graph-lines");
  if (!canvas) return;
  const lines = canvas.getContext("2d");
  if (!lines) return;
  const { width, height } = canvas.getBoundingClientRect();
  if (!width || !height) return;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  lines.scale(dpr, dpr);
  const rows = replay.ledger.filter((row) => showContext || relation(replay, row) !== "context");
  const nodes = [...new Set(rows.flatMap((row) => [row.fromAlias, row.toAlias]))];
  const points = new Map(nodes.map((node, index) => {
    const point = fixturePoints[node] ?? [105 + (index % 4) * 160, 120 + Math.floor(index / 4) * 100];
    return [node, [point[0] / W * width, point[1] / H * height]];
  }));
  const colors: Record<string, string> = {
    seed: "#5bdec4", temporally_connected: "#8b9dcc", reversal: "#f6b871", context: "#637d8d",
  };
  for (const row of rows) {
    const mode = relation(replay, row);
    let [x1, y1] = points.get(row.fromAlias)!;
    let [x2, y2] = points.get(row.toAlias)!;
    const curved = mode === "reversal";
    const controlY = (y1 + y2) / 2 - (curved ? 78 : 0);
    const controlX = (x1 + x2) / 2;
    const angle1 = Math.atan2(controlY - y1, controlX - x1);
    const angle2 = Math.atan2(y2 - controlY, x2 - controlX);
    x1 += Math.cos(angle1) * 22; y1 += Math.sin(angle1) * 22;
    x2 -= Math.cos(angle2) * 24; y2 -= Math.sin(angle2) * 24;
    lines.strokeStyle = colors[mode];
    lines.fillStyle = colors[mode];
    lines.lineWidth = mode === "seed" ? 2 : 1.4;
    lines.setLineDash(mode === "temporally_connected" ? [5, 5] : mode === "context" ? [2, 5] : []);
    lines.beginPath(); lines.moveTo(x1, y1);
    if (curved) lines.quadraticCurveTo(controlX, controlY, x2, y2);
    else lines.lineTo(x2, y2);
    lines.stroke();
    lines.setLineDash([]);
    lines.beginPath(); lines.moveTo(x2, y2);
    lines.lineTo(x2 - 7 * Math.cos(angle2 - .45), y2 - 7 * Math.sin(angle2 - .45));
    lines.lineTo(x2 - 7 * Math.cos(angle2 + .45), y2 - 7 * Math.sin(angle2 + .45));
    lines.closePath(); lines.fill();
  }
}

export function timelineMarkup(replay: Replay, selected: string) {
  return `<div class="timeline">
    <div class="timeline-head"><span>Occurred · IST</span><span>Ledger event</span><span>Movement</span></div>
    ${replay.ledger.map((row) => {
      const mode = relation(replay, row);
      const label = {seed: "Reported payment", temporally_connected: "Possible downstream", reversal: "Linked reversal", context: "Competing inflow"}[mode];
      return `<button class="timeline-row ${row.eventId === selected ? "selected" : ""}" data-event="${esc(row.eventId)}">
        <span class="row-time"><i class="timeline-dot ${mode}"></i>${time(row.occurredAt)}</span>
        <span class="row-event"><strong>${label}</strong><small>${esc(row.fromAlias)} ${icon("arrow", 11)} ${esc(row.toAlias)}</small></span>
        <span class="row-money">${money(row.amountPaise)}</span>
      </button>`;
    }).join("")}
  </div>`;
}
