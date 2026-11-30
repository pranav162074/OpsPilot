import { LoginForm } from "./LoginForm";

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ expired?: string }>;
}) {
  const { expired } = await searchParams;
  return (
    <main className="login">
      <h1>OpsPilot</h1>
      <p className="muted">Sign in with a workspace API key.</p>
      {expired && <p className="notice">Your session ended. Sign in again.</p>}
      <LoginForm />
      <p className="muted small">
        The key is kept in an httpOnly cookie for 12 hours. This page&apos;s scripts can&apos;t read it; only
        the server uses it, to call the API for you.
      </p>
    </main>
  );
}
