import { hostedDemo } from "./demo-settings";

export const esc = (input: string | number | null | undefined): string =>
  String(input ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char] ?? char);

const currency = new Intl.NumberFormat("en-IN", {
  style: "currency", currency: "INR", maximumFractionDigits: 2, minimumFractionDigits: 0,
});
export const money = (n: number): string => currency.format(n / 100);
const india = { timeZone: "Asia/Kolkata" };
const timeFormat = new Intl.DateTimeFormat("en-GB", { ...india, hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const dateFormat = new Intl.DateTimeFormat("en-GB", { ...india, day: "numeric", month: "short", year: "numeric" });
export const time = (value: string): string => timeFormat.format(new Date(value));
const preciseTime = new Intl.DateTimeFormat("en-GB", { ...india, hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" });
export const exactTime = (value: string): string => preciseTime.format(new Date(value));
export const date = (value: string): string => dateFormat.format(new Date(value));
export function localISO(value: string): string {
  const date = new Date(value);
  return new Date(date.getTime() + 330 * 60_000).toISOString().slice(0, 19);
}

export const asIST = (value: string): string => `${value.length === 16 ? value + ":00" : value}+05:30`;

export class RequestError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(typeof detail === "string" ? detail : typeof detail === "object" && detail !== null && "message" in detail
      ? String(detail.message) : Array.isArray(detail) ? detail.map((item) => item.msg).join(". ") : "Request could not be completed.");
  }
}
export async function api<T>(path: string, body?: unknown): Promise<T> {
  if (hostedDemo) {
    const { hostedRequest } = await import("./hosted");
    return await hostedRequest(path, body) as T;
  }
  const value = await fetch(`/api${path}`, body === undefined ? undefined : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const json = await value.json();
  if (!value.ok) throw new RequestError(value.status, json.detail);
  return json as T;
}

const paths: Record<string, string> = {
  logo: '<rect x="2.5" y="2.5" width="19" height="19" rx="5"/><path d="M5.5 14.5h4l2.8-5 2.1 6 2.1-3H19"/>',
  case: '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M3 12h18m-11 0v2h4v-2"/>',
  chart: '<path d="M4 19h16M7 15v-4m5 4V6m5 9V9"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  download: '<path d="M12 3v12m-4-4 4 4 4-4M4 16v4h16v-4"/>',
  clock: '<circle cx="12" cy="12" r="8"/><path d="M12 7v5l3 2"/>',
  graph: '<circle cx="5" cy="12" r="2"/><circle cx="18" cy="5" r="2"/><circle cx="18" cy="19" r="2"/><path d="m7 11 9-5m-9 7 9 5"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5"/>',
  file: '<path d="M6 3h8l4 4v14H6zM14 3v5h4M9 12h6m-6 4h6"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  chevron: '<path d="m7 10 5 5 5-5"/>',
  sliders: '<path d="M4 7h16M4 17h16"/><circle cx="9" cy="7" r="2" fill="currentColor"/><circle cx="15" cy="17" r="2" fill="currentColor"/>',
  play: '<path d="m8 4 12 8-12 8z"/>',
  arrow: '<path d="M4 12h15m-5-5 5 5-5 5"/>',
  info: '<circle cx="12" cy="12" r="8"/><path d="M12 11v5m0-8h.01"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  replay: '<path d="M5 9a8 8 0 1 1 0 7M5 4v5h5"/>',
  dot: '<circle cx="12" cy="12" r="3" fill="currentColor"/>',
  collapse: '<path d="M4 4h6M4 4v6m16-6h-6m6 0v6M4 20h6m-6 0v-6m16 6h-6m6 0v-6"/>',
  minus: '<path d="M5 12h14"/>',
};
export const icon = (name: string, size = 18): string =>
  `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${paths[name] ?? ""}</svg>`;
