import { Card, ErrorBox, GradBar, Loading, Screen, useApi } from "../components/ui";

const GENDER_COLORS = ["#ff6eb4", "#7aa7ff", "#968ba8"];

export default function Audience() {
  const { data, error, loading } = useApi("/api/audience");
  if (loading) return <Loading />;
  if (error) return <div className="p-4"><ErrorBox error={error} /></div>;

  return (
    <Screen title="Audience" back>
      {!data.available ? (
        <Card><p className="text-sm text-ink-2">{data.message}</p></Card>
      ) : (
        <>
          <Card title="Age">
            <div className="space-y-2.5">
              {data.ages.map((a) => (
                <div key={a.label}>
                  <div className="flex justify-between text-sm mb-1">
                    <span>{a.label}</span>
                    <span className="tabular-nums">{a.pct}%</span>
                  </div>
                  <GradBar value={(a.pct / Math.max(...data.ages.map((x) => x.pct))) * 100} />
                </div>
              ))}
            </div>
          </Card>
          <Card title="Gender" subtitle="Followers">
            <div className="flex items-center gap-5">
              <Donut parts={data.gender.map((g) => g.pct)} />
              <div className="space-y-1.5 text-sm">
                {data.gender.map((g, i) => (
                  <div key={g.label} className="flex items-center gap-2">
                    <span className="w-2.5 h-2.5 rounded-sm" style={{ background: GENDER_COLORS[i] }} />
                    {g.label} <span className="tabular-nums text-ink-2">{g.pct}%</span>
                  </div>
                ))}
              </div>
            </div>
          </Card>
          <Card title="Top locations">
            <div className="space-y-2 text-sm">
              {data.cities.map((c) => (
                <div key={c.label} className="flex justify-between">
                  <span>{c.label}</span>
                  <span className="tabular-nums">{c.pct}%</span>
                </div>
              ))}
            </div>
          </Card>
          <p className="text-xs text-ink-3 px-1">Instagram only shows audience data once an account has enough followers.</p>
          {data.active && (
            <Card title="Most active">
              <div className="text-sm">{data.active.text}</div>
              <div className="why mt-2"><b className="text-ink">Use it:</b> {data.active.tip.toLowerCase()}</div>
            </Card>
          )}
        </>
      )}
    </Screen>
  );
}

function Donut({ parts }) {
  const total = parts.reduce((a, b) => a + b, 0) || 1;
  const r = 34;
  const C = 2 * Math.PI * r;
  let offset = 0;
  return (
    <svg width="96" height="96" viewBox="0 0 96 96" role="img" aria-label="Gender split">
      {parts.map((p, i) => {
        const len = (p / total) * C;
        const el = (
          <circle key={i} cx="48" cy="48" r={r} fill="none" stroke={GENDER_COLORS[i]} strokeWidth="14"
            strokeDasharray={`${Math.max(0, len - 2)} ${C}`} strokeDashoffset={-offset} transform="rotate(-90 48 48)" />
        );
        offset += len;
        return el;
      })}
    </svg>
  );
}
