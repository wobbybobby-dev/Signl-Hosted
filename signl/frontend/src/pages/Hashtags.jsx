import { useState } from "react";
import { fmtLift } from "../api";
import { Card, ErrorBox, Loading, PageHeader, Verdict, useApi } from "../components/ui";

export default function Hashtags() {
  const { data, error, loading } = useApi("/api/account/hashtags");
  const [filter, setFilter] = useState("all");
  if (loading) return <Loading />;
  if (error) return <ErrorBox error={error} />;

  const rows = data.filter((r) => filter === "all" || r.verdict === filter);
  const counts = data.reduce((a, r) => ({ ...a, [r.verdict]: (a[r.verdict] || 0) + 1 }), {});

  return (
    <div className="space-y-6">
      <PageHeader
        title="Hashtags"
        subtitle="How posts using each tag did compared with your typical post. Tags used only once or twice stay close to 1.00x until there's more evidence."
      />
      <div className="flex flex-wrap gap-2">
        {[["all", "All"], ["boost", "Working"], ["neutral", "Average"], ["drop", "Underperforming"]].map(([k, l]) => (
          <button key={k} onClick={() => setFilter(k)} className={filter === k ? "btn-primary py-1.5!" : "btn-ghost py-1.5!"}>
            {l} {k === "all" ? data.length : counts[k] || 0}
          </button>
        ))}
      </div>
      <Card>
        {rows.length === 0 ? (
          <p className="text-sm text-ink-2">No hashtags in this group yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs text-ink-3 border-b border-line">
                  <th className="py-2 font-normal">Tag</th>
                  <th className="py-2 font-normal text-right">Posts</th>
                  <th className="py-2 font-normal text-right">Raw average</th>
                  <th className="py-2 font-normal text-right">Score</th>
                  <th className="py-2 font-normal pl-4">Verdict</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.tag} className="border-b border-line last:border-0">
                    <td className="py-2 font-medium">
                      #{r.tag} {r.generic && <span className="chip bg-warn-soft text-warn ml-1">generic</span>}
                    </td>
                    <td className="py-2 text-right tabular-nums">{r.uses}</td>
                    <td className="py-2 text-right tabular-nums text-ink-2">{fmtLift(r.avg_lift)}</td>
                    <td className="py-2 text-right tabular-nums">
                      <ScoreBar score={r.score} />
                    </td>
                    <td className="py-2 pl-4">
                      <Verdict v={r.verdict} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

function ScoreBar({ score }) {
  const d = Math.max(-0.4, Math.min(0.4, score - 1));
  const w = (Math.abs(d) / 0.4) * 40;
  return (
    <div className="inline-flex items-center gap-2 justify-end">
      <div className="relative w-20 h-2">
        <div className="absolute left-1/2 top-[-2px] bottom-[-2px] w-px bg-ink-3" />
        <div
          className="absolute top-0 h-2 rounded-sm"
          style={{ width: w, left: d >= 0 ? 40 : 40 - w, background: d >= 0 ? "#5ee59a" : "#ff8a7a" }}
        />
      </div>
      <span className="w-12 text-right">{fmtLift(score)}</span>
    </div>
  );
}
