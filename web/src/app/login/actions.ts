"use server";

import { redirect } from "next/navigation";

import { ApiError, api } from "@/lib/api";
import { startSession } from "@/lib/session";

export type LoginState = { error: string | null };

const KEY_SHAPE = /^ops_[A-Za-z0-9_-]{16,96}$/;

export async function login(_: LoginState, form: FormData): Promise<LoginState> {
  const key = String(form.get("key") ?? "").trim();
  if (!KEY_SHAPE.test(key)) return { error: "That doesn't look like an OpsPilot API key (ops_...)." };
  try {
    // Checked against the API before it becomes a session
    await api.me(key);
  } catch (err) {
    if (err instanceof ApiError) return { error: "The API didn't accept that key." };
    return { error: "Couldn't reach the OpsPilot API. Is it running?" };
  }
  await startSession(key);
  redirect("/");
}
