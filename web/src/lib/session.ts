/**
 * The session is the API key itself, in an httpOnly cookie: browser JavaScript can never
 * read it, so an XSS bug can't steal it. The Next.js server reads it and calls the API with
 * it (the backend-for-frontend pattern). SameSite=Strict keeps other sites from sending it.
 */
import { cookies } from "next/headers";

export const SESSION_COOKIE = "opspilot_session";
const MAX_AGE_SECONDS = 12 * 60 * 60;

export async function sessionKey(): Promise<string | null> {
  return (await cookies()).get(SESSION_COOKIE)?.value ?? null;
}

export async function startSession(key: string): Promise<void> {
  (await cookies()).set(SESSION_COOKIE, key, {
    httpOnly: true,
    sameSite: "strict",
    secure: process.env.NODE_ENV === "production" && process.env.INSECURE_COOKIES !== "1",
    path: "/",
    maxAge: MAX_AGE_SECONDS,
  });
}

export async function endSession(): Promise<void> {
  (await cookies()).delete(SESSION_COOKIE);
}
