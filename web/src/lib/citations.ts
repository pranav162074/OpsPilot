/**
 * The agent cites sources inline as [c:<chunk id>]. For reading, each distinct source gets
 * a number in order of first mention ([1], [2]...) and the answer becomes a list of text
 * and citation segments, so the page renders them as elements, never as HTML.
 */
import type { Citation } from "./types";

const MARKER = /\[c:([0-9a-fA-F-]{36})\]/g;

export type Segment = { text: string } | { cite: number; chunkId: string };

export type Numbered = { number: number; citation: Citation | null; chunkId: string };

export function numberCitations(answer: string, citations: Citation[]): {
  segments: Segment[];
  sources: Numbered[];
} {
  const byId = new Map(citations.map((c) => [c.chunk_id.toLowerCase(), c]));
  const numbers = new Map<string, number>();
  const segments: Segment[] = [];
  let last = 0;
  for (const match of answer.matchAll(MARKER)) {
    const id = (match[1] ?? "").toLowerCase();
    if (match.index > last) segments.push({ text: answer.slice(last, match.index) });
    let n = numbers.get(id);
    if (n === undefined) {
      n = numbers.size + 1;
      numbers.set(id, n);
    }
    segments.push({ cite: n, chunkId: id });
    last = match.index + match[0].length;
  }
  if (last < answer.length) segments.push({ text: answer.slice(last) });
  const sources = [...numbers.entries()].map(([chunkId, number]) => ({
    number,
    chunkId,
    citation: byId.get(chunkId) ?? null,
  }));
  // Sources the investigation used but the text doesn't mention stay listed, unnumbered
  return { segments, sources };
}

export function uncited(answer: string, citations: Citation[]): Citation[] {
  const mentioned = new Set([...answer.matchAll(MARKER)].map((m) => (m[1] ?? "").toLowerCase()));
  return citations.filter((c) => !mentioned.has(c.chunk_id.toLowerCase()));
}
