import { api } from "@/lib/api";

import { Ask } from "@/components/Ask";

export default async function AskPage() {
  const me = await api.me();
  return (
    <>
      <h1>Ask</h1>
      <p className="muted">
        Ask about an incident or a system. The agent searches your runbooks, metrics, logs and recent
        changes, and every statement in its answer links to where it came from.
      </p>
      <Ask canAsk={me.api_key.role !== "viewer"} />
    </>
  );
}
