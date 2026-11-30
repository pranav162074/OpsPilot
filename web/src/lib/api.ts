/**
 * Server-side client for the OpsPilot API. Only server components, server actions and
 * route handlers import this: it reads the session cookie and talks to OPSPILOT_API_URL,
 * which the browser never sees.
 */
import "server-only";

import { redirect } from "next/navigation";

import { sessionKey } from "./session";
import type { Action, Incident, IncidentDetail, Investigation, InvestigationDetail, Me } from "./types";

export function apiUrl(): string {
  return (process.env.OPSPILOT_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

/** The API's error body: { "error": { "code", "message" } } */
async function errorOf(res: Response): Promise<ApiError> {
  try {
    const body = (await res.json()) as { error?: { code?: string; message?: string } };
    return new ApiError(res.status, body.error?.code ?? "error", body.error?.message ?? res.statusText);
  } catch {
    return new ApiError(res.status, "error", res.statusText || `HTTP ${res.status}`);
  }
}

export async function call<T>(
  path: string,
  init: { method?: string; body?: unknown; key?: string } = {},
): Promise<T> {
  const key = init.key ?? (await sessionKey());
  // No session: to the login page (a server component or action can't do much else)
  if (!key) redirect("/login");
  const res = await fetch(`${apiUrl()}${path}`, {
    method: init.method ?? "GET",
    headers: {
      Authorization: `Bearer ${key}`,
      ...(init.body === undefined ? {} : { "Content-Type": "application/json" }),
    },
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
    cache: "no-store",
  });
  // A session key the API no longer accepts (revoked, expired): sign in again. A key being
  // tried at login just fails, so the form can say so
  if (res.status === 401 && init.key === undefined) redirect("/login?expired=1");
  if (!res.ok) throw await errorOf(res);
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export const api = {
  me: (key?: string) => call<Me>("/v1/me", { key }),
  incidents: (status?: string) =>
    call<Incident[]>(`/v1/incidents?limit=50${status ? `&status=${encodeURIComponent(status)}` : ""}`),
  incident: (id: string) => call<IncidentDetail>(`/v1/incidents/${encodeURIComponent(id)}`),
  moveIncident: (id: string, to: "acknowledge" | "resolve") =>
    call<Incident>(`/v1/incidents/${encodeURIComponent(id)}/${to}`, { method: "POST" }),
  investigateIncident: (id: string) =>
    call<unknown>(`/v1/incidents/${encodeURIComponent(id)}/investigate`, { method: "POST" }),
  investigations: () => call<Investigation[]>("/v1/investigations?limit=50"),
  investigation: (id: string) =>
    call<InvestigationDetail>(`/v1/investigations/${encodeURIComponent(id)}`),
  actions: (investigationId: string) =>
    call<Action[]>(`/v1/investigations/${encodeURIComponent(investigationId)}/actions`),
  decide: (
    actionId: string,
    decision: "approve" | "reject",
    body: { note?: string; confirm_unverified?: boolean },
  ) => call<Action>(`/v1/actions/${encodeURIComponent(actionId)}/${decision}`, { method: "POST", body }),
};
