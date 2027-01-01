export interface Transaction {
  eventId: string;
  referenceAlias: string;
  occurredAt: string;
  receivedAt: string;
  fromAlias: string;
  toAlias: string;
  amountPaise: number;
  rail: "upi_demo" | "imps_demo" | "neft_demo" | "cash_demo";
  kind: "payment" | "reversal";
  reversesEventId: string | null;
  datasetVersion: string;
}
export interface Complaint {
  caseId: string;
  referenceAlias: string;
  openedAt: string;
  analystAlias: string;
}
export interface TraceQuery {
  caseId: string;
  asOf: string;
  horizonMinutes: number;
  maxHops: number;
}
export interface TraceEdge {
  eventId: string;
  hop: number;
  parentEventIds: string[];
  relation: "seed" | "temporally_connected" | "reversal";
  attributedPaiseMin: number;
  attributedPaiseMax: number;
  limitReason: string | null;
}
export interface TraceResult {
  runId: string;
  datasetVersion: string;
  query: TraceQuery;
  algorithmVersion: string;
  nodes: string[];
  edges: TraceEdge[];
  limits: string[];
  truncated: boolean;
}
export interface Replay {
  trace: TraceResult;
  seedEventId: string;
  settings: { breadth: number; resultCap: number; contextCap: number };
  ledger: Transaction[];
  contextEvidenceIds: string[];
  outstandingPaise: Record<string, number>;
}
export interface Showcase {
  complaint: Complaint;
  datasetVersion: string;
  defaultQuery: TraceQuery;
  replays: { before: string; after: string };
  aliases: Record<string, string>;
}
export interface AnalystEvent {
  auditId: string;
  caseId: string;
  traceRunId: string;
  timestamp: string;
  type: "trace_run" | "alert_review" | "draft_verify" | "review_override";
  actorAlias: string;
  previousRevision: number;
  decision: string;
  rationale: string;
  evidenceIds: string[];
}
export interface History {
  revision: number;
  entries: {revision: number; event: AnalystEvent}[];
}
export interface DraftStatement {
  statementId: string;
  kind: "ledger_fact" | "inference" | "review_note";
  factId: string | null;
  evidenceIds: string[];
  text: string;
  status: "verified" | "rejected" | "needs_review";
  reasons: string[];
}
export interface Draft {
  reviewStatus: string;
  mode: string;
  statements: DraftStatement[];
  openQuestions: string[];
  facts: {factId: string; evidenceIds: string[]; ledger: Transaction; wordings: string[]}[];
}
