import { decideAction } from "@/app/(app)/incidents/actions";
import type { Action } from "@/lib/types";

import { ActionForm } from "./ActionForm";
import { StatusBadge } from "./Badges";

/**
 * Remediation the agent proposed. Nothing runs until a person approves it, and an action
 * that isn't backed by its sources (the command appears in none of them) or whose sources
 * look like prompt injection needs an explicit confirmation on top.
 */
export function ProposedActions({ actions, back }: { actions: Action[]; back: string }) {
  if (actions.length === 0) return null;
  return (
    <section className="panel" aria-label="Proposed actions">
      <h2>Proposed actions</h2>
      <ul className="actions">
        {actions.map((a) => {
          const risky = !a.verified || a.flags.length > 0;
          return (
            <li key={a.id} className="action" data-testid="action">
              <div className="row">
                <strong>{a.title}</strong>
                <span className={`badge risk-${a.risk}`}>{a.risk} risk</span>
                <StatusBadge status={a.status} />
              </div>
              {a.command && <pre className="command">{a.command}</pre>}
              {a.rationale && <p>{a.rationale}</p>}
              {risky && (
                <p className="warning" role="note">
                  {!a.verified && "This command doesn't appear in any of the sources it cites. "}
                  {a.flags.length > 0 && `Its sources look like prompt injection (${a.flags.join(", ")}). `}
                  Check it yourself before approving.
                </p>
              )}
              {a.status === "proposed" ? (
                <div className="row">
                  <ActionForm action={decideAction} label="Approve" pendingLabel="Approving..." >
                    <input type="hidden" name="action_id" value={a.id} />
                    <input type="hidden" name="decision" value="approve" />
                    <input type="hidden" name="back" value={back} />
                    {risky && (
                      <label className="small">
                        <input type="checkbox" name="confirm_unverified" /> I checked it
                      </label>
                    )}
                  </ActionForm>
                  <ActionForm action={decideAction} label="Reject" pendingLabel="Rejecting..." variant="secondary">
                    <input type="hidden" name="action_id" value={a.id} />
                    <input type="hidden" name="decision" value="reject" />
                    <input type="hidden" name="back" value={back} />
                  </ActionForm>
                </div>
              ) : (
                a.decided_by && (
                  <p className="muted small">
                    {a.status} by {a.decided_by}
                    {a.decision_note && `: ${a.decision_note}`}
                  </p>
                )
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
