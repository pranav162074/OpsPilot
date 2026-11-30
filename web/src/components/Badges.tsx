import type { IncidentStatus, InvestigationStatus, Severity } from "@/lib/types";

export function SeverityBadge({ severity }: { severity: Severity }) {
  return <span className={`badge severity-${severity}`}>{severity}</span>;
}

export function StatusBadge({ status }: { status: IncidentStatus | InvestigationStatus | string }) {
  return <span className={`badge status-${status}`}>{status}</span>;
}
