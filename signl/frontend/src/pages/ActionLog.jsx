import { useState } from "react";
import { api } from "../api";
import { Card, ErrorBox, Loading, PageHeader, useApi } from "../components/ui";

const KIND = {
  sync: "bg-accent-soft text-accent",
  adjust: "bg-good-soft text-good",
  evaluate: "bg-surface border border-line text-ink-2",
  model: "bg-surface border border-line text-ink-2",
  coldstart: "bg-warn-soft text-warn",
  token: "bg-accent-soft text-accent",
  error: "bg-bad-soft text-bad",
};

export default function ActionLog() {
  const { data, error, loading, reload } = useApi("/api/agent/log");
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    await api.post("/api/agent/run").catch(() => {});
    setBusy(false);
    reload();
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Action log"
        subtitle="Every time Signl re-checks your account, it records what it changed and why, so you can see the reasoning behind each recommendation."
        action={<button className="btn-primary" onClick={run} disabled={busy}>{busy ? "Running…" : "Run check now"}</button>}
      />
      {loading && !data ? <Loading /> : error ? <ErrorBox error={error} /> : (
        <Card>
          {data.length === 0 ? (
            <p className="text-sm text-ink-2">No checks yet. Run one to see what Signl does.</p>
          ) : (
            <ol className="space-y-3">
              {data.map((e) => (
                <li key={e.id} className="flex gap-3 text-sm">
                  <span className="text-xs text-ink-3 w-32 shrink-0 pt-0.5 tabular-nums">
                    {new Date(e.created_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}
                  </span>
                  <span className={`chip h-fit capitalize ${KIND[e.kind] || KIND.model}`}>{e.kind === "coldstart" ? "cold start" : e.kind}</span>
                  <span>{e.message}</span>
                </li>
              ))}
            </ol>
          )}
        </Card>
      )}
    </div>
  );
}
