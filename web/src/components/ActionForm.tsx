"use client";

import { useActionState, type ReactNode } from "react";

import type { ActionState } from "@/app/(app)/incidents/actions";

/** A form for a server action that shows its error, and disables itself while it runs */
export function ActionForm({
  action,
  children,
  label,
  pendingLabel,
  variant = "primary",
}: {
  action: (state: ActionState, form: FormData) => Promise<ActionState>;
  children?: ReactNode;
  label: string;
  pendingLabel: string;
  variant?: "primary" | "secondary" | "danger";
}) {
  const [state, run, pending] = useActionState<ActionState, FormData>(action, { error: null });
  return (
    <form action={run} className="action-form">
      {children}
      <button type="submit" disabled={pending} className={variant}>
        {pending ? pendingLabel : label}
      </button>
      {state.error && (
        <span role="alert" className="error small">
          {state.error}
        </span>
      )}
    </form>
  );
}
