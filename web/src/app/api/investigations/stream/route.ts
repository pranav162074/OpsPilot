/**
 * Streams an investigation from the API to the browser: the browser posts here (same origin,
 * with the session cookie), this adds the API key and relays the API's Server-Sent Events
 * as they arrive. The body is piped, not buffered, so each step shows when it happens.
 */
import { apiUrl } from "@/lib/api";
import { sessionKey } from "@/lib/session";

export const dynamic = "force-dynamic";

const json = (status: number, code: string, message: string) =>
  Response.json({ error: { code, message } }, { status });

export async function POST(request: Request): Promise<Response> {
  // A cross-site page can't read the response, but it could start a paid investigation:
  // only this site's own pages may post here (SameSite=Strict is the first line, this the second)
  const origin = request.headers.get("origin");
  const host = request.headers.get("host");
  if (!origin || !host || new URL(origin).host !== host) {
    return json(403, "forbidden", "Cross-site request refused");
  }
  const key = await sessionKey();
  if (!key) return json(401, "unauthorized", "Sign in first");

  let body: { question?: unknown; strategy?: unknown };
  try {
    body = (await request.json()) as typeof body;
  } catch {
    return json(400, "bad_request", "Expected JSON");
  }
  const question = typeof body.question === "string" ? body.question.trim() : "";
  if (question.length < 3 || question.length > 2000) {
    return json(422, "validation_error", "A question is 3 to 2000 characters");
  }
  const strategy = body.strategy === "plan" || body.strategy === "react" ? body.strategy : undefined;

  const upstream = await fetch(`${apiUrl()}/v1/investigations/stream`, {
    method: "POST",
    headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ question, ...(strategy ? { strategy } : {}) }),
    // The browser going away shouldn't cut the API's run short (it finishes and is saved),
    // but there's no reason to keep reading for nobody
    signal: request.signal,
    cache: "no-store",
  }).catch(() => null);
  if (!upstream) return json(502, "api_unreachable", "Couldn't reach the OpsPilot API");
  if (!upstream.ok || !upstream.body) {
    const text = await upstream.text();
    return new Response(text, {
      status: upstream.status,
      headers: { "Content-Type": upstream.headers.get("content-type") ?? "application/json" },
    });
  }
  return new Response(upstream.body, {
    headers: {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache, no-transform",
      "X-Accel-Buffering": "no",
    },
  });
}
