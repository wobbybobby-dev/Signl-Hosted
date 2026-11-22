import { fmtLift } from "../api";
import Heatmap from "../components/Heatmap";
import { Card, ConfidenceBar, ErrorBox, Loading, PageHeader, useApi } from "../components/ui";

export default function BestTimes() {
  const { data, error, loading } = useApi("/api/account/best-times");
  if (loading) return <Loading />;
  if (error) return <ErrorBox error={error} />;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Best times to post"
        subtitle="Scores compare each time window with your typical post. 1.20x means about 20% more engagement than usual. Times are in your timezone."
      />
      <div className="grid md:grid-cols-3 gap-3">
        {data.top.map((t, i) => (
          <div key={t.label} className="card p-4">
            <div className="text-xs text-ink-3">#{i + 1}</div>
            <div className="text-lg font-semibold">{t.label}</div>
            <div className="text-sm text-ink-2">
              {fmtLift(t.score)} · {t.n ? `${t.n} of your posts` : "from creators like you"}
            </div>
          </div>
        ))}
      </div>
      <Card>
        <ConfidenceBar value={data.confidence} status={data.status} />
        <p className="text-xs text-ink-2 mt-2">{data.message}</p>
      </Card>
      <Card title="Day × time" subtitle="Brighter = better for you">
        <Heatmap grid={data.grid} top={data.top} />
      </Card>
    </div>
  );
}
