import Link from "next/link";

import { SeverityBadge, StatusBadge } from "@/components/Badges";
import { api } from "@/lib/api";
import { ago } from "@/lib/format";

const FILTERS = [
  { label: "Open", value: "open" },
  { label: "Acknowledged", value: "acknowledged" },
  { label: "Resolved", value: "resolved" },
  { label: "All", value: "" },
];

export default async function IncidentsPage({
  searchParams,
}: {
  searchParams: Promise<{ status?: string }>;
}) {
  const { status = "open" } = await searchParams;
  const valid = FILTERS.some((f) => f.value === status) ? status : "open";
  const incidents = await api.incidents(valid || undefined);
  return (
    <>
      <h1>Incidents</h1>
      <nav className="tabs" aria-label="Filter by status">
        {FILTERS.map((f) => (
          <Link
            key={f.label}
            href={`/incidents?status=${f.value}`}
            aria-current={f.value === valid ? "page" : undefined}
          >
            {f.label}
          </Link>
        ))}
      </nav>
      {incidents.length === 0 ? (
        <p className="muted panel">No {valid || ""} incidents.</p>
      ) : (
        <table className="list">
          <thead>
            <tr>
              <th>Severity</th>
              <th>Incident</th>
              <th>Status</th>
              <th>Alerts</th>
              <th>Last alert</th>
            </tr>
          </thead>
          <tbody>
            {incidents.map((i) => (
              <tr key={i.id}>
                <td>
                  <SeverityBadge severity={i.severity} />
                </td>
                <td>
                  <Link href={`/incidents/${i.id}`}>{i.title}</Link>
                  <div className="muted small">{i.source}</div>
                </td>
                <td>
                  <StatusBadge status={i.status} />
                </td>
                <td>{i.alert_count}</td>
                <td className="muted">{ago(i.last_alert_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
