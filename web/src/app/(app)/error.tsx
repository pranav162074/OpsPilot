"use client";

export default function AppError({ error, reset }: { error: Error; reset: () => void }) {
  return (
    <div role="alert" className="panel error-panel">
      <h2>Something went wrong</h2>
      <p>{error.message || "The OpsPilot API returned an error."}</p>
      <button type="button" onClick={reset}>
        Try again
      </button>
    </div>
  );
}
