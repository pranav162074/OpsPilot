"use client";

/**
 * Ask a question and watch the investigation happen: each model and tool call appears as it
 * finishes (Server-Sent Events, relayed by /api/investigations/stream), then the answer
 * with its sources.
 */
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { duration, usd } from "@/lib/format";
import { readSse } from "@/lib/sse";
import type { InvestigationDetail, Step } from "@/lib/types";

import { Answer } from "./Answer";
import { Steps } from "./Steps";

type State =
  | { phase: "idle" }
  | { phase: "running"; id: string | null; steps: Step[] }
  | { phase: "done"; result: InvestigationDetail; steps: Step[] }
  | { phase: "failed"; message: string; id: string | null; steps: Step[] };

export function Ask({ canAsk }: { canAsk: boolean }) {
  const [question, setQuestion] = useState("");
  const [strategy, setStrategy] = useState<"react" | "plan">("react");
  const [state, setState] = useState<State>({ phase: "idle" });
  const abort = useRef<AbortController | null>(null);
  const router = useRouter();

  async function ask(event: React.FormEvent) {
    event.preventDefault();
    const text = question.trim();
    if (text.length < 3) return;
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;
    let id: string | null = null;
    let steps: Step[] = [];
    setState({ phase: "running", id, steps });
    try {
      const res = await fetch("/api/investigations/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: text, strategy }),
        signal: controller.signal,
      });
      if (res.status === 401) {
        router.push("/login?expired=1");
        return;
      }
      if (!res.ok || !res.body) {
        const body = (await res.json().catch(() => null)) as { error?: { message?: string } } | null;
        setState({ phase: "failed", message: body?.error?.message ?? `HTTP ${res.status}`, id, steps });
        return;
      }
      for await (const { event: name, data } of readSse(res.body)) {
        if (name === "investigation") {
          id = (JSON.parse(data) as { id: string }).id;
          setState({ phase: "running", id, steps });
        } else if (name === "step") {
          steps = [...steps, JSON.parse(data) as Step];
          setState({ phase: "running", id, steps });
        } else if (name === "done") {
          setState({ phase: "done", result: JSON.parse(data) as InvestigationDetail, steps });
          return;
        } else if (name === "error") {
          const error = JSON.parse(data) as { message?: string };
          setState({ phase: "failed", message: error.message ?? "The investigation failed", id, steps });
          return;
        }
      }
      setState({ phase: "failed", message: "The stream ended before the answer", id, steps });
    } catch (err) {
      if (controller.signal.aborted) return;
      setState({ phase: "failed", message: err instanceof Error ? err.message : String(err), id, steps });
    }
  }

  const running = state.phase === "running";
  return (
    <div className="ask">
      <form onSubmit={ask} className="panel ask-form">
        <label htmlFor="question" className="sr-only">
          Question
        </label>
        <textarea
          id="question"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) e.currentTarget.form?.requestSubmit();
          }}
          placeholder="Why is checkout returning 502s since 14:00?"
          rows={3}
          maxLength={2000}
          disabled={!canAsk}
        />
        <div className="row">
          <label className="muted small">
            Strategy{" "}
            <select value={strategy} onChange={(e) => setStrategy(e.target.value as "react" | "plan")}>
              <option value="react">react: search as it goes</option>
              <option value="plan">plan: hypotheses, then verify</option>
            </select>
          </label>
          <button type="submit" disabled={!canAsk || running || question.trim().length < 3}>
            {running ? "Investigating..." : "Investigate"}
          </button>
        </div>
        {!canAsk && <p className="muted small">This key is a viewer: it can read, not start investigations.</p>}
      </form>

      {state.phase !== "idle" && (
        <section className="panel" aria-busy={running}>
          {running && (
            <p className="live" role="status">
              <span className="spinner" aria-hidden /> Investigating
              {state.steps.length > 0 && ` · ${state.steps.length} steps so far`}
            </p>
          )}
          {state.phase === "failed" && (
            <p role="alert" className="error">
              {state.message}
            </p>
          )}
          {state.phase === "done" && (
            <>
              {state.result.answer ? (
                <Answer answer={state.result.answer} citations={state.result.citations} />
              ) : (
                <p className="muted">No answer.</p>
              )}
              <p className="muted small meta">
                {duration(state.result.usage.latency_ms)} · {state.result.usage.llm_calls} model calls ·{" "}
                {state.result.usage.tool_calls} tool calls · {usd(state.result.usage.cost_usd)}
                {state.result.budget_exhausted && " · stopped at the token budget"}
                {" · "}
                <Link href={`/investigations/${state.result.id}`}>Open</Link>
              </p>
            </>
          )}
          {state.steps.length > 0 && <Steps steps={state.steps} live={running} />}
        </section>
      )}
    </div>
  );
}
