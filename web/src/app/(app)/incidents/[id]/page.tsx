import Link from "next/link";
import { notFound } from "next/navigation";

import { ActionForm } from "@/components/ActionForm";
import { Answer } from "@/components/Answer";
import { SeverityBadge, StatusBadge } from "@/components/Badges";
import { ProposedActions } from "@/components/ProposedActions";
import { ApiError, api } from "@/lib/api";
import { ago } from "@/lib/format";
import type { Action } from "@/lib/types";

import { investigateIncident, moveIncident } from "../actions";

const EVENT_LABELS: Record<string, string> = {
  opened: "Opened",
  alert: "Alert",
  acknowledged: "Acknowledged",
  resolved: "Resolved",
  reopened: "Reopened",
  investigation_started: "Investigation started",
  investigation_completed: "Investigation finished",
  investigation_failed: "Investigation failed",
  postmortem_drafted: "Postmortem drafted",
  postmortem_published: "Postmortem published",
};

function eventDetail(data: Record<string, unknown>): string | null {
  for (const key of ["title", "status", "by", "error", "note"]) {
    const value = data[key];
    if (typeof value === "string" && value) return value;
  }
  return null;
}

export default async function IncidentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const incident = await api.incident(id).catch((err: unknown) => {
    if (err instanceof ApiError && (err.status === 404 || err.status === 422)) notFound();
    throw err;
  });
  const actions: Action[] = incident.investigation_id
    ? await api.actions(incident.investigation_id).catch(() => [])
    : [];
  const back = `/incidents/${incident.id}`;

  return (
    <>
      <p className="muted small">
        <Link href="/incidents">Incidents</Link> /
      </p>
      <div className="title-row">
        <h1>{incident.title}</h1>
        <SeverityBadge severity={incident.severity} />
        <StatusBadge status={incident.status} />
      </div>
      {incident.description && <p>{incident.description}</p>}
      <p className="muted small">
        {incident.alert_count} alert{incident.alert_count === 1 ? "" : "s"} from {incident.source} · first{" "}
        {ago(incident.first_alert_at)} · last {ago(incident.last_alert_at)}
      </p>

      <div className="row actions-row">
        {incident.status === "open" && (
          <ActionForm action={moveIncident} label="Acknowledge" pendingLabel="Acknowledging...">
            <input type="hidden" name="id" value={incident.id} />
            <input type="hidden" name="to" value="acknowledge" />
          </ActionForm>
        )}
        {incident.status !== "resolved" && (
          <ActionForm action={moveIncident} label="Resolve" pendingLabel="Resolving..." variant="secondary">
            <input type="hidden" name="id" value={incident.id} />
            <input type="hidden" name="to" value="resolve" />
          </ActionForm>
        )}
        <ActionForm
          action={investigateIncident}
          label={incident.investigation ? "Investigate again" : "Investigate"}
          pendingLabel="Starting..."
          variant="secondary"
        >
          <input type="hidden" name="id" value={incident.id} />
        </ActionForm>
      </div>

      <div className="columns">
        <section className="panel" aria-label="Investigation">
          <h2>Investigation</h2>
          {!incident.investigation && <p className="muted">Not investigated yet.</p>}
          {incident.investigation?.status === "running" && (
            <p className="live" role="status">
              <span className="spinner" aria-hidden /> Running. Refresh to see the answer.
            </p>
          )}
          {incident.investigation?.status === "failed" && (
            <p className="error">{incident.investigation.error ?? "The investigation failed."}</p>
          )}
          {incident.investigation?.answer && (
            <Answer answer={incident.investigation.answer} citations={incident.investigation.citations} />
          )}
          {incident.investigation && (
            <p className="small">
              <Link href={`/investigations/${incident.investigation.id}`}>How it got there</Link>
            </p>
          )}
        </section>

        <section className="panel" aria-label="Timeline">
          <h2>Timeline</h2>
          <ol className="timeline">
            {incident.timeline.map((e, i) => {
              const detail = eventDetail(e.data);
              return (
                <li key={i} className={`event event-${e.type}`}>
                  <span className="event-type">{EVENT_LABELS[e.type] ?? e.type.replaceAll("_", " ")}</span>
                  {detail && <span className="event-detail"> · {detail}</span>}
                  <time className="muted small" dateTime={e.created_at}>
                    {" "}
                    {ago(e.created_at)}
                  </time>
                </li>
              );
            })}
          </ol>
        </section>
      </div>

      <ProposedActions actions={actions} back={back} />
    </>
  );
}
