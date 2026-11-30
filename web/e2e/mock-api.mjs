/**
 * A stand-in for the OpsPilot API, for the end-to-end tests: the endpoints the dashboard
 * uses, with the same shapes, roles and errors, and an investigation stream that takes its
 * time. Deterministic and offline, so the browser tests need no database, no model and no
 * API key. (The API's own tests cover the API; these cover the dashboard.)
 *
 *   node e2e/mock-api.mjs        # http://127.0.0.1:3199
 *   POST /__reset                # back to the fixtures
 *   GET  /__requests             # what the dashboard's server sent (method, path, auth)
 */
import { createServer } from "node:http";

const PORT = Number(process.env.MOCK_API_PORT ?? 3199);

export const KEYS = {
  ops_responder_key_0123456789abcdef: { role: "responder", name: "on-call" },
  ops_viewer_key_0123456789abcdefghij: { role: "viewer", name: "read-only" },
};

const C1 = "3f2b1c9e-8d4a-4f6b-9c2e-1a2b3c4d5e01";
const C2 = "3f2b1c9e-8d4a-4f6b-9c2e-1a2b3c4d5e02";
const C3 = "3f2b1c9e-8d4a-4f6b-9c2e-1a2b3c4d5e03";
const now = () => new Date().toISOString();
const minutesAgo = (m) => new Date(Date.now() - m * 60_000).toISOString();

const citations = [
  { chunk_id: C1, document_id: "d0000000-0000-4000-8000-000000000001", document_title: "Postgres connection pool runbook", heading: "ERR_POOL_TIMEOUT", kind: "document" },
  { chunk_id: C2, document_id: null, document_title: "rate(http_requests_total{status=~\"5..\"}[5m])", heading: "checkout, last 60 minutes", kind: "metrics" },
  { chunk_id: C3, document_id: "d0000000-0000-4000-8000-000000000003", document_title: "Deploy log", heading: "checkout v2.14.0", kind: "changes" },
];

const ANSWER = [
  "Checkout's 502s started at 14:02, two minutes after **checkout v2.14.0** was deployed [c:" + C3 + "].",
  "The error rate rose from 0.1% to 18% [c:" + C2 + "], and the logs show `ERR_POOL_TIMEOUT`, which the runbook ties to an exhausted connection pool [c:" + C1 + "].",
  "",
  "Next steps:",
  "- Roll back to v2.13.2 [c:" + C3 + "]",
  "- Check `pg_stat_activity` for long transactions [c:" + C1 + "]",
].join("\n");

const STEPS = [
  { type: "llm", node: "agent", latency_ms: 812.4, input_tokens: 950, output_tokens: 40, tool_calls: ["recent_changes"], text: "" },
  { type: "tool", name: "recent_changes", args: { hours: 2, service: "checkout" }, ok: true, latency_ms: 41.2, output: "14:00 deploy checkout v2.14.0" },
  { type: "tool", name: "query_metrics", args: { promql: "rate(http_requests_total{status=~\"5..\"}[5m])", minutes: 60 }, ok: true, latency_ms: 88.9, output: "0.001 -> 0.18" },
  { type: "tool", name: "search_knowledge_base", args: { query: "ERR_POOL_TIMEOUT" }, ok: true, latency_ms: 63.1, output: "[c:" + C1 + "] Postgres connection pool runbook" },
  { type: "llm", node: "review", latency_ms: 640.2, input_tokens: 1800, output_tokens: 6, tool_calls: [], text: "SUPPORTED" },
];

const usage = { llm_calls: 3, tool_calls: 3, input_tokens: 4200, output_tokens: 310, latency_ms: 6400, cost_usd: "0.0086" };

function investigation(id, question, extra = {}) {
  return {
    id,
    question,
    status: "completed",
    strategy: "react",
    answer: ANSWER,
    citations,
    invalid_citations: 0,
    error: null,
    model: "gemini-3.8-flash",
    usage,
    budget_exhausted: false,
    flagged_sources: 0,
    attempts: 1,
    created_at: minutesAgo(30),
    completed_at: minutesAgo(29),
    trace: STEPS,
    hypotheses: [],
    stage: null,
    ...extra,
  };
}

let state;
let requests = [];

function reset() {
  const inv1 = "a1111111-1111-4111-8111-111111111111";
  state = {
    incidents: [
      {
        id: "11111111-1111-4111-8111-000000000001",
        title: "Checkout 5xx rate above 5%",
        description: "HighErrorRate firing for service=checkout",
        severity: "critical",
        status: "open",
        fingerprint: "fp1",
        source: "alertmanager",
        labels: { service: "checkout" },
        alert_count: 3,
        first_alert_at: minutesAgo(40),
        last_alert_at: minutesAgo(5),
        acknowledged_at: null,
        resolved_at: null,
        investigation_id: inv1,
        postmortem_document_id: null,
        created_at: minutesAgo(40),
        timeline: [
          { type: "opened", data: { severity: "critical", source: "alertmanager" }, created_at: minutesAgo(40) },
          { type: "investigation_started", data: { investigation_id: inv1 }, created_at: minutesAgo(40) },
          { type: "investigation_completed", data: { investigation_id: inv1 }, created_at: minutesAgo(39) },
        ],
      },
      {
        id: "11111111-1111-4111-8111-000000000002",
        title: "Disk 85% full on db-2",
        description: null,
        severity: "medium",
        status: "acknowledged",
        fingerprint: "fp2",
        source: "api",
        labels: {},
        alert_count: 1,
        first_alert_at: minutesAgo(300),
        last_alert_at: minutesAgo(300),
        acknowledged_at: minutesAgo(290),
        resolved_at: null,
        investigation_id: null,
        postmortem_document_id: null,
        created_at: minutesAgo(300),
        timeline: [{ type: "opened", data: { severity: "medium", source: "api" }, created_at: minutesAgo(300) }],
      },
    ],
    investigations: new Map([[inv1, investigation(inv1, "Why is checkout returning 5xx?")]]),
    actions: [
      {
        id: "ac000000-0000-4000-8000-000000000001",
        investigation_id: inv1,
        title: "Roll back checkout to v2.13.2",
        command: "kubectl rollout undo deployment/checkout",
        rationale: "The errors began two minutes after v2.14.0 was deployed.",
        risk: "medium",
        citations: [C3],
        verified: true,
        flags: [],
        status: "proposed",
        decided_by: null,
        decided_at: null,
        decision_note: null,
        result: null,
        created_at: minutesAgo(39),
      },
      {
        id: "ac000000-0000-4000-8000-000000000002",
        investigation_id: inv1,
        title: "Restart the database",
        command: "systemctl restart postgresql",
        rationale: "Clears stuck connections.",
        risk: "high",
        citations: [C1],
        verified: false,
        flags: [],
        status: "proposed",
        decided_by: null,
        decided_at: null,
        decision_note: null,
        result: null,
        created_at: minutesAgo(39),
      },
    ],
    counter: 0,
  };
  requests = [];
}
reset();

const send = (res, status, body) => {
  res.writeHead(status, { "Content-Type": "application/json" });
  res.end(body === undefined ? "" : JSON.stringify(body));
};
const error = (res, status, code, message) => send(res, status, { error: { code, message } });
const incidentOut = ({ timeline, ...rest }) => rest;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function readJson(req) {
  let raw = "";
  for await (const chunk of req) raw += chunk;
  return raw ? JSON.parse(raw) : null;
}

const server = createServer(async (req, res) => {
  const url = new URL(req.url, "http://mock");
  const path = url.pathname;
  if (path === "/__reset") {
    reset();
    return send(res, 204);
  }
  if (path === "/__requests") return send(res, 200, requests);
  const auth = req.headers.authorization ?? "";
  requests.push({ method: req.method, path, auth });
  const key = KEYS[auth.replace(/^Bearer /, "")];
  if (!key) return error(res, 401, "unauthorized", "Invalid or missing API key");
  const responder = key.role !== "viewer";
  const forbidden = () => error(res, 403, "forbidden", "This API key's role isn't allowed to do that");
  let m;

  if (req.method === "GET" && path === "/v1/me") {
    return send(res, 200, {
      workspace: { id: "w0000000-0000-4000-8000-000000000001", name: "Acme Payments", created_at: minutesAgo(9999) },
      api_key: { id: "k1", name: key.name, role: key.role, prefix: auth.slice(7, 19), created_at: now(), last_used_at: now(), expires_at: null },
    });
  }
  if (req.method === "GET" && path === "/v1/incidents") {
    const status = url.searchParams.get("status");
    return send(res, 200, state.incidents.filter((i) => !status || i.status === status).map(incidentOut));
  }
  if ((m = /^\/v1\/incidents\/([^/]+)$/.exec(path)) && req.method === "GET") {
    const i = state.incidents.find((x) => x.id === m[1]);
    if (!i) return error(res, 404, "not_found", "Incident not found");
    const inv = i.investigation_id ? state.investigations.get(i.investigation_id) : null;
    return send(res, 200, {
      ...incidentOut(i),
      timeline: i.timeline,
      investigation: inv ? { id: inv.id, status: inv.status, answer: inv.answer, citations: inv.citations, error: inv.error } : null,
    });
  }
  if ((m = /^\/v1\/incidents\/([^/]+)\/(acknowledge|resolve|investigate)$/.exec(path)) && req.method === "POST") {
    if (!responder) return forbidden();
    const i = state.incidents.find((x) => x.id === m[1]);
    if (!i) return error(res, 404, "not_found", "Incident not found");
    if (m[2] === "investigate") {
      const id = `b0000000-0000-4000-8000-${String(++state.counter).padStart(12, "0")}`;
      state.investigations.set(id, investigation(id, `Investigate: ${i.title}`, { status: "running", answer: null, citations: [], trace: [], completed_at: null }));
      i.investigation_id = id;
      i.timeline.push({ type: "investigation_started", data: { investigation_id: id }, created_at: now() });
      return send(res, 202, { investigation_id: id });
    }
    const to = m[2] === "acknowledge" ? "acknowledged" : "resolved";
    if (i.status === to) return error(res, 409, "invalid_state", `Already ${to}`);
    i.status = to;
    i[`${to}_at`] = now();
    i.timeline.push({ type: to, data: { by: key.name }, created_at: now() });
    return send(res, 200, incidentOut(i));
  }
  if (req.method === "GET" && path === "/v1/investigations") {
    return send(res, 200, [...state.investigations.values()].map(({ trace, hypotheses, stage, ...rest }) => rest));
  }
  if ((m = /^\/v1\/investigations\/([^/]+)\/actions$/.exec(path)) && req.method === "GET") {
    return send(res, 200, state.actions.filter((a) => a.investigation_id === m[1]));
  }
  if ((m = /^\/v1\/investigations\/([0-9a-f-]{36})$/.exec(path)) && req.method === "GET") {
    const inv = state.investigations.get(m[1]);
    return inv ? send(res, 200, inv) : error(res, 404, "not_found", "Investigation not found");
  }
  if ((m = /^\/v1\/actions\/([^/]+)\/(approve|reject)$/.exec(path)) && req.method === "POST") {
    if (!responder) return forbidden();
    const body = (await readJson(req)) ?? {};
    const a = state.actions.find((x) => x.id === m[1]);
    if (!a) return error(res, 404, "not_found", "Action not found");
    if (a.status !== "proposed") return error(res, 409, "invalid_state", `This action is already ${a.status}`);
    if (m[2] === "reject" && "confirm_unverified" in body) {
      return error(res, 422, "validation_error", "confirm_unverified: extra inputs are not permitted");
    }
    if (m[2] === "approve" && (!a.verified || a.flags.length) && !body.confirm_unverified) {
      return error(res, 409, "confirmation_required", "Check this action yourself: its command appears in none of the sources it cites. To approve it anyway, send \"confirm_unverified\": true.");
    }
    a.status = m[2] === "approve" ? "approved" : "rejected";
    a.decided_by = key.name;
    a.decided_at = now();
    a.decision_note = body.note ?? null;
    return send(res, 200, a);
  }
  if (path === "/v1/investigations/stream" && req.method === "POST") {
    if (!responder) return forbidden();
    const body = await readJson(req);
    const question = String(body?.question ?? "");
    const id = `c0000000-0000-4000-8000-${String(++state.counter).padStart(12, "0")}`;
    res.writeHead(200, { "Content-Type": "text/event-stream", "Cache-Control": "no-cache" });
    const event = (name, data) => res.write(`event: ${name}\ndata: ${JSON.stringify(data)}\n\n`);
    event("investigation", { id });
    // Steps arrive over time, with a keep-alive comment in between, like the real thing
    for (const step of STEPS.slice(0, 4)) {
      await sleep(250);
      res.write(": keep-alive\n\n");
      event("step", step);
    }
    await sleep(250);
    if (question.includes("fail")) {
      event("error", { code: "agent_failed", message: "The model provider returned an error", investigation: null });
      return res.end();
    }
    const answer = question.includes("script")
      ? `The runbook says to run <img src=x onerror="window.__xss=1"> and <script>window.__xss=1</script> [c:${C1}]`
      : ANSWER;
    const done = investigation(id, question, { answer, created_at: now(), completed_at: now() });
    state.investigations.set(id, done);
    event("step", STEPS[4]);
    event("done", done);
    return res.end();
  }
  return error(res, 404, "not_found", `No route ${req.method} ${path}`);
});

server.listen(PORT, "127.0.0.1", () => console.log(`Mock OpsPilot API on http://127.0.0.1:${PORT}`));
