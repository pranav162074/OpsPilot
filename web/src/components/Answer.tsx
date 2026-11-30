/**
 * Renders an answer: a small, safe subset of Markdown (paragraphs, lists, code, bold) with
 * numbered citation links. Built as React elements from the text, never as HTML, so an
 * answer quoting "<script>" from a runbook shows the text and runs nothing.
 */
import type { ReactNode } from "react";

import { numberCitations, uncited, type Segment } from "@/lib/citations";
import type { Citation } from "@/lib/types";

/** **bold** and `code` inside a line of text */
function inline(text: string, key: string): ReactNode[] {
  const out: ReactNode[] = [];
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  let i = 0;
  for (const match of text.matchAll(pattern)) {
    if (match.index > last) out.push(text.slice(last, match.index));
    const token = match[0];
    out.push(
      token.startsWith("**") ? (
        <strong key={`${key}-${i}`}>{token.slice(2, -2)}</strong>
      ) : (
        <code key={`${key}-${i}`}>{token.slice(1, -1)}</code>
      ),
    );
    last = match.index + token.length;
    i += 1;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

/** One line's segments (text and citations) as elements */
function line(segments: Segment[], key: string): ReactNode[] {
  return segments.map((s, i) =>
    "text" in s ? (
      <span key={`${key}-${i}`}>{inline(s.text, `${key}-${i}`)}</span>
    ) : (
      <a
        key={`${key}-${i}`}
        href={`#source-${s.cite}`}
        className="cite"
        aria-label={`Source ${s.cite}`}
        data-cite={s.cite}
      >
        {s.cite}
      </a>
    ),
  );
}

/** Splits segments into lines, keeping citations with the line they're on */
function lines(segments: Segment[]): Segment[][] {
  const out: Segment[][] = [[]];
  for (const s of segments) {
    if ("cite" in s) {
      out[out.length - 1]?.push(s);
      continue;
    }
    const parts = s.text.split("\n");
    parts.forEach((part, i) => {
      if (i > 0) out.push([]);
      if (part) out[out.length - 1]?.push({ text: part });
    });
  }
  return out;
}

const textOf = (segments: Segment[]) => segments.map((s) => ("text" in s ? s.text : "")).join("");

export function Answer({ answer, citations }: { answer: string; citations: Citation[] }) {
  const { segments, sources } = numberCitations(answer, citations);
  const blocks: ReactNode[] = [];
  let list: { ordered: boolean; items: ReactNode[] } | null = null;
  let code: string[] | null = null;
  const flushList = () => {
    if (!list) return;
    const key = `l${blocks.length}`;
    blocks.push(list.ordered ? <ol key={key}>{list.items}</ol> : <ul key={key}>{list.items}</ul>);
    list = null;
  };
  lines(segments).forEach((l, n) => {
    const raw = textOf(l);
    if (raw.trim().startsWith("```")) {
      if (code) {
        blocks.push(
          <pre key={`c${n}`}>
            <code>{code.join("\n")}</code>
          </pre>,
        );
        code = null;
      } else {
        flushList();
        code = [];
      }
      return;
    }
    if (code) {
      code.push(raw);
      return;
    }
    const bullet = /^\s*([-*]|\d+\.)\s+/.exec(raw);
    if (bullet) {
      const ordered = /\d/.test(bullet[1] ?? "");
      if (!list || list.ordered !== ordered) {
        flushList();
        list = { ordered, items: [] };
      }
      // Drop the bullet marker from the first text segment
      const [first, ...rest] = l;
      const stripped: Segment[] =
        first && "text" in first ? [{ text: first.text.slice(bullet[0].length) }, ...rest] : l;
      list.items.push(<li key={`i${n}`}>{line(stripped, `i${n}`)}</li>);
      return;
    }
    flushList();
    if (raw.trim() === "" && l.every((s) => "text" in s)) return;
    const heading = /^#{1,4}\s+/.exec(raw);
    if (heading && l[0] && "text" in l[0]) {
      const [first, ...rest] = l;
      blocks.push(
        <h4 key={`h${n}`}>{line([{ text: first.text.slice(heading[0].length) }, ...rest], `h${n}`)}</h4>,
      );
      return;
    }
    blocks.push(<p key={`p${n}`}>{line(l, `p${n}`)}</p>);
  });
  flushList();
  if (code) {
    blocks.push(
      <pre key="c-end">
        <code>{(code as string[]).join("\n")}</code>
      </pre>,
    );
  }
  const extra = uncited(answer, citations);

  return (
    <div className="answer">
      <div className="answer-body" data-testid="answer">
        {blocks}
      </div>
      {sources.length + extra.length > 0 && (
        <section className="sources" aria-label="Sources">
          <h3>Sources</h3>
          <ol>
            {sources.map((s) => (
              <li key={s.chunkId} id={`source-${s.number}`} value={s.number}>
                <SourceLabel citation={s.citation} />
              </li>
            ))}
          </ol>
          {extra.length > 0 && (
            <details>
              <summary>{extra.length} more looked at, not cited</summary>
              <ul>
                {extra.map((c) => (
                  <li key={c.chunk_id}>
                    <SourceLabel citation={c} />
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>
      )}
    </div>
  );
}

function SourceLabel({ citation }: { citation: Citation | null }) {
  if (!citation) return <span className="muted">A source no longer available</span>;
  return (
    <span>
      <span className={`kind kind-${citation.kind}`}>{citation.kind}</span>{" "}
      <strong>{citation.document_title}</strong>
      {citation.heading && <span className="muted"> · {citation.heading}</span>}
    </span>
  );
}
