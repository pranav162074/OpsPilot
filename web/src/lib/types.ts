/** The parts of the OpsPilot API's responses the dashboard reads. */

export type Role = "viewer" | "responder" | "admin";

export type Me = {
  workspace: { id: string; name: string };
  api_key: { id: string; name: string; role: Role; prefix: string };
};

export type Citation = {
  chunk_id: string;
  document_id: string | null;
  document_title: string;
  heading: string;
  /** "document", or "metrics" / "logs" / "changes" for telemetry the agent looked at */
  kind: string;
};

export type Usage = {
  llm_calls: number;
  tool_calls: number;
  input_tokens: number;
  output_tokens: number;
  latency_ms: number | null;
  cost_usd: string | null;
};

export type InvestigationStatus = "running" | "completed" | "failed";

export type Investigation = {
  id: string;
  question: string;
  status: InvestigationStatus;
  strategy: string;
  answer: string | null;
  citations: Citation[];
  invalid_citations: number;
  error: string | null;
  model: string | null;
  usage: Usage;
  budget_exhausted: boolean;
  flagged_sources: number;
  created_at: string;
  completed_at: string | null;
};

export type Step =
  | {
      type: "llm";
      node: string;
      latency_ms: number;
      input_tokens: number;
      output_tokens: number;
      tool_calls: string[];
      text: string;
    }
  | {
      type: "tool";
      name: string;
      args: Record<string, unknown>;
      ok: boolean;
      latency_ms: number;
      output: string;
    };

export type Hypothesis = {
  statement: string;
  likelihood: string;
  evidence: string[];
  verdict: string | null;
  reason: string | null;
};

export type InvestigationDetail = Investigation & {
  trace: Step[];
  hypotheses: Hypothesis[];
  stage: string | null;
};

export type Severity = "critical" | "high" | "medium" | "low";
export type IncidentStatus = "open" | "acknowledged" | "resolved";

export type Incident = {
  id: string;
  title: string;
  description: string | null;
  severity: Severity;
  status: IncidentStatus;
  source: string;
  labels: Record<string, unknown>;
  alert_count: number;
  first_alert_at: string;
  last_alert_at: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
  investigation_id: string | null;
  created_at: string;
};

export type IncidentDetail = Incident & {
  timeline: { type: string; data: Record<string, unknown>; created_at: string }[];
  investigation: Pick<Investigation, "id" | "status" | "answer" | "citations" | "error"> | null;
};

export type Action = {
  id: string;
  investigation_id: string;
  title: string;
  command: string | null;
  rationale: string | null;
  risk: string;
  citations: string[];
  verified: boolean;
  flags: string[];
  status: "proposed" | "approved" | "rejected" | "executed" | "failed";
  decided_by: string | null;
  decision_note: string | null;
  created_at: string;
};
