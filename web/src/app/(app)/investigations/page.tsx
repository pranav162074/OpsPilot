import Link from "next/link";

import { StatusBadge } from "@/components/Badges";
import { api } from "@/lib/api";
import { ago, duration, usd } from "@/lib/format";

export default async function InvestigationsPage() {
  const rows = await api.investigations();
  return (
    <>
      <h1>Investigations</h1>
      {rows.length === 0 ? (
        <p className="muted panel">
          None yet. <Link href="/">Ask a question</Link>.
        </p>
      ) : (
        <table className="list">
          <thead>
            <tr>
              <th>Question</th>
              <th>Status</th>
              <th>Strategy</th>
              <th>Time</th>
              <th>Cost</th>
              <th>When</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>
                  <Link href={`/investigations/${r.id}`}>{r.question}</Link>
                </td>
                <td>
                  <StatusBadge status={r.status} />
                </td>
                <td>{r.strategy}</td>
                <td>{duration(r.usage.latency_ms)}</td>
                <td>{usd(r.usage.cost_usd)}</td>
                <td className="muted">{ago(r.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
