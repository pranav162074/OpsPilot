"use server";

import { revalidatePath } from "next/cache";

import { ApiError, api } from "@/lib/api";

export type ActionState = { error: string | null; ok?: boolean };

function failure(err: unknown): ActionState {
  if (err instanceof ApiError) {
    if (err.status === 403) return { error: "This API key's role isn't allowed to do that." };
    return { error: err.message };
  }
  throw err;
}

export async function moveIncident(_: ActionState, form: FormData): Promise<ActionState> {
  const id = String(form.get("id"));
  const to = form.get("to") === "resolve" ? "resolve" : "acknowledge";
  try {
    await api.moveIncident(id, to);
  } catch (err) {
    return failure(err);
  }
  revalidatePath(`/incidents/${id}`);
  revalidatePath("/incidents");
  return { error: null, ok: true };
}

export async function investigateIncident(_: ActionState, form: FormData): Promise<ActionState> {
  const id = String(form.get("id"));
  try {
    await api.investigateIncident(id);
  } catch (err) {
    return failure(err);
  }
  revalidatePath(`/incidents/${id}`);
  return { error: null, ok: true };
}

export async function decideAction(_: ActionState, form: FormData): Promise<ActionState> {
  const actionId = String(form.get("action_id"));
  const decision = form.get("decision") === "reject" ? "reject" : "approve";
  const note = String(form.get("note") ?? "").trim() || undefined;
  const confirm = form.get("confirm_unverified") === "on";
  try {
    await api.decide(actionId, decision, {
      note,
      ...(decision === "approve" ? { confirm_unverified: confirm } : {}),
    });
  } catch (err) {
    return failure(err);
  }
  const back = String(form.get("back") ?? "");
  if (back.startsWith("/")) revalidatePath(back);
  return { error: null, ok: true };
}
