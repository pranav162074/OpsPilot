import { describe, expect, it } from "vitest";

import { numberCitations, uncited } from "@/lib/citations";
import type { Citation } from "@/lib/types";

const A = "3f2b1c9e-8d4a-4f6b-9c2e-1a2b3c4d5e01";
const B = "3f2b1c9e-8d4a-4f6b-9c2e-1a2b3c4d5e02";
const C = "3f2b1c9e-8d4a-4f6b-9c2e-1a2b3c4d5e03";
const cite = (id: string, title: string): Citation => ({
  chunk_id: id,
  document_id: null,
  document_title: title,
  heading: "",
  kind: "document",
});

describe("numberCitations", () => {
  it("numbers sources by first mention and reuses numbers", () => {
    const { segments, sources } = numberCitations(`One [c:${B}] two [c:${A}] three [c:${B}].`, [
      cite(A, "a"),
      cite(B, "b"),
    ]);
    expect(segments).toEqual([
      { text: "One " },
      { cite: 1, chunkId: B },
      { text: " two " },
      { cite: 2, chunkId: A },
      { text: " three " },
      { cite: 1, chunkId: B },
      { text: "." },
    ]);
    expect(sources.map((s) => [s.number, s.citation?.document_title])).toEqual([
      [1, "b"],
      [2, "a"],
    ]);
  });

  it("matches ids whatever their case, and keeps a cited id it has no details for", () => {
    const { sources } = numberCitations(`x [c:${A.toUpperCase()}] [c:${C}]`, [cite(A, "a")]);
    expect(sources[0]?.citation?.document_title).toBe("a");
    expect(sources[1]).toMatchObject({ number: 2, citation: null });
  });

  it("leaves text without citations alone, and lists sources it never mentions", () => {
    expect(numberCitations("No sources.", []).segments).toEqual([{ text: "No sources." }]);
    expect(uncited(`see [c:${A}]`, [cite(A, "a"), cite(B, "b")]).map((c) => c.document_title)).toEqual(["b"]);
  });

  it("ignores things that only look like markers", () => {
    const { segments } = numberCitations("[c:not-a-uuid] and [x:" + A + "]", []);
    expect(segments).toEqual([{ text: "[c:not-a-uuid] and [x:" + A + "]" }]);
  });
});
