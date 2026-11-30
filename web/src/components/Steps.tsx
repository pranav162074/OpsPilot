import { duration } from "@/lib/format";
import type { Step } from "@/lib/types";

const LABELS: Record<string, string> = {
  search_knowledge_base: "Searched runbooks and docs",
  read_section: "Read a section",
  query_metrics: "Queried metrics",
  list_metric_names: "Listed metrics",
  search_logs: "Searched logs",
  recent_changes: "Checked recent deploys and changes",
};

export function stepTitle(step: Step): string {
  if (step.type === "tool") return LABELS[step.name] ?? `Ran ${step.name}`;
  if (step.tool_calls.length > 0) return `Decided to use ${step.tool_calls.join(", ")}`;
  return step.node === "review" ? "Checked the draft against its sources" : `Thought (${step.node})`;
}

export function Steps({ steps, live = false }: { steps: Step[]; live?: boolean }) {
  return (
    <ol className="steps" aria-label="How it got there" aria-live={live ? "polite" : undefined}>
      {steps.map((step, i) => (
        <li key={i} className={`step step-${step.type}${step.type === "tool" && !step.ok ? " step-failed" : ""}`}>
          <details>
            <summary>
              <span className="step-title">{stepTitle(step)}</span>
              <span className="muted step-meta">
                {duration(step.latency_ms)}
                {step.type === "llm" && ` · ${step.input_tokens + step.output_tokens} tokens`}
                {step.type === "tool" && !step.ok && " · failed"}
              </span>
            </summary>
            {step.type === "tool" ? (
              <>
                <pre className="step-args">{JSON.stringify(step.args, null, 2)}</pre>
                <pre className="step-output">{step.output}</pre>
              </>
            ) : (
              step.text && <p className="step-text">{step.text}</p>
            )}
          </details>
        </li>
      ))}
    </ol>
  );
}
