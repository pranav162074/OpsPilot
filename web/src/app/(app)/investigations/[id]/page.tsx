import Link from "next/link";
import { notFound } from "next/navigation";

import { Answer } from "@/components/Answer";
import { StatusBadge } from "@/components/Badges";
import { ProposedActions } from "@/components/ProposedActions";
import { Steps } from "@/components/Steps";
import { ApiError, api } from "@/lib/api";
import { duration, usd } from "@/lib/format";

export default async function InvestigationPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const inv = await api.investigation(id).catch((err: unknown) => {
    if (err instanceof ApiError && (err.status === 404 || err.status === 422)) notFound();
    throw err;
  });
  const actions = await api.actions(inv.id).catch(() => []);
  return (
    <>
      <p className="muted small">
        <Link href="/investigations">Investigations</Link> /
      </p>
      <div className="title-row">
        <h1>{inv.question}</h1>
        <StatusBadge status={inv.status} />
      </div>
      <dl className="facts">
        <div>
          <dt>Strategy</dt>
          <dd>{inv.strategy}</dd>
        </div>
        <div>
          <dt>Time</dt>
          <dd>{duration(inv.usage.latency_ms)}</dd>
        </div>
        <div>
          <dt>Model calls</dt>
          <dd>{inv.usage.llm_calls}</dd>
        </div>
        <div>
          <dt>Tokens</dt>
          <dd>{(inv.usage.input_tokens + inv.usage.output_tokens).toLocaleString("en-IN")}</dd>
        </div>
        <div>
          <dt>Cost</dt>
          <dd>{usd(inv.usage.cost_usd)}</dd>
        </div>
        {inv.model && (
          <div>
            <dt>Model</dt>
            <dd>{inv.model}</dd>
          </div>
        )}
      </dl>
      {(inv.budget_exhausted || inv.flagged_sources > 0 || inv.invalid_citations > 0) && (
        <ul className="notes">
          {inv.budget_exhausted && <li>It reached its token budget and answered with what it had.</li>}
          {inv.flagged_sources > 0 && (
            <li>{inv.flagged_sources} source(s) it read looked like prompt injection; they were treated as data.</li>
          )}
          {inv.invalid_citations > 0 && (
            <li>{inv.invalid_citations} citation(s) to sources it never read were removed.</li>
          )}
        </ul>
      )}
      <section className="panel" aria-label="Answer">
        <h2>Answer</h2>
        {inv.status === "failed" && <p className="error">{inv.error ?? "The investigation failed."}</p>}
        {inv.status === "running" && <p className="muted">Still running{inv.stage ? `: ${inv.stage}` : ""}.</p>}
        {inv.answer && <Answer answer={inv.answer} citations={inv.citations} />}
      </section>
      {inv.hypotheses.length > 0 && (
        <section className="panel" aria-label="Hypotheses">
          <h2>Hypotheses</h2>
          <ol className="hypotheses">
            {inv.hypotheses.map((h, i) => (
              <li key={i}>
                <strong>{h.statement}</strong>{" "}
                <span className={`badge verdict-${h.verdict ?? "unchecked"}`}>{h.verdict ?? "unchecked"}</span>
                {h.reason && <p className="muted small">{h.reason}</p>}
              </li>
            ))}
          </ol>
        </section>
      )}
      <ProposedActions actions={actions} back={`/investigations/${inv.id}`} />
      <section className="panel" aria-label="Steps">
        <h2>How it got there</h2>
        <Steps steps={inv.trace} />
      </section>
    </>
  );
}
