import Link from "next/link";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { api } from "@/lib/api";
import { endSession } from "@/lib/session";

async function signOut() {
  "use server";
  await endSession();
  redirect("/login");
}

export default async function AppLayout({ children }: { children: ReactNode }) {
  const me = await api.me();
  return (
    <div className="shell">
      <header className="top">
        <Link href="/" className="brand">
          OpsPilot
        </Link>
        <nav aria-label="Main">
          <Link href="/">Ask</Link>
          <Link href="/incidents">Incidents</Link>
          <Link href="/investigations">Investigations</Link>
        </nav>
        <div className="who">
          <span data-testid="workspace">{me.workspace.name}</span>
          <span className="badge">{me.api_key.role}</span>
          <form action={signOut}>
            <button type="submit" className="link">
              Sign out
            </button>
          </form>
        </div>
      </header>
      <main className="content">{children}</main>
    </div>
  );
}
