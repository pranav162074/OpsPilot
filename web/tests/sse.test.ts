import { describe, expect, it } from "vitest";

import { readSse } from "@/lib/sse";

/** A stream that delivers the text in the given pieces, as a network would */
function stream(...pieces: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      for (const piece of pieces) controller.enqueue(encoder.encode(piece));
      controller.close();
    },
  });
}

async function all(body: ReadableStream<Uint8Array>) {
  const out = [];
  for await (const event of readSse(body)) out.push(event);
  return out;
}

describe("readSse", () => {
  it("parses named events, skipping keep-alive comments", async () => {
    expect(
      await all(stream('event: investigation\ndata: {"id":"1"}\n\n: keep-alive\n\nevent: step\ndata: {"n":1}\n\n')),
    ).toEqual([
      { event: "investigation", data: '{"id":"1"}' },
      { event: "step", data: '{"n":1}' },
    ]);
  });

  it("reassembles events split anywhere across chunks, even inside a character", async () => {
    const text = 'event: done\ndata: {"answer":"Café ☕"}\n\n';
    const bytes = new TextEncoder().encode(text);
    // Byte 33 is the middle of "é" (2 bytes), 36 the middle of "☕" (3 bytes)
    const strict = new TextDecoder("utf-8", { fatal: true });
    expect(() => strict.decode(bytes.slice(0, 33))).toThrow();
    expect(() => strict.decode(bytes.slice(33, 36))).toThrow();
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        for (const b of [bytes.slice(0, 7), bytes.slice(7, 33), bytes.slice(33, 36), bytes.slice(36)]) {
          controller.enqueue(b);
        }
        controller.close();
      },
    });
    expect(await all(body)).toEqual([{ event: "done", data: '{"answer":"Café ☕"}' }]);
  });

  it("joins multi-line data, handles CRLF, and a final event without a blank line", async () => {
    expect(await all(stream("data: one\r\ndata: two\r\n\r\n", "event: last\ndata: x"))).toEqual([
      { event: "message", data: "one\ntwo" },
      { event: "last", data: "x" },
    ]);
  });
});
