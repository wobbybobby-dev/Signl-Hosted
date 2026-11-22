import { useParams } from "react-router-dom";
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { fmtNum } from "../api";
import { Card, ErrorBox, GradBar, Loading, Screen, Why, useApi } from "../components/ui";

const STATUS = {
  "Beat prediction": "bg-good-soft text-good",
  "Below prediction": "bg-bad-soft text-bad",
  "On prediction": "bg-surface text-ink-2 border border-line",
};

function ago(ts) {
  const d = Math.round((Date.now() - new Date(ts)) / 86400000);
  return d <= 0 ? "today" : d === 1 ? "yesterday" : `${d} days ago`;
}

export default function Analysis() {
  const { id } = useParams();
  const { data, error, loading } = useApi(`/api/posts/${id}/analysis`);
  if (loading) return <Loading />;
  if (error) return <div className="p-4"><ErrorBox error={error} /></div>;
  const { post } = data;

  return (
    <Screen title="Post analysis" back>
      <div className="card p-3 flex gap-3 items-center">
        <div className="w-16 h-16 rounded-xl bg-accent-soft text-accent text-xs flex items-center justify-center shrink-0">{post.format}</div>
        <div className="min-w-0">
          <div className="font-semibold text-sm line-clamp-2">{post.first_line}</div>
          <div className="text-xs text-ink-2">{post.format}, posted {ago(post.timestamp)}</div>
          <span className={`chip mt-1 ${STATUS[data.status]}`}>{data.status}</span>
        </div>
      </div>

      <Card title="Predicted vs actual">
        <div className="space-y-3">
          {data.metrics.map((m) => {
            const max = Math.max(m.predicted, m.actual) || 1;
            return (
              <div key={m.metric}>
                <div className="flex justify-between text-sm mb-1">
                  <span className="capitalize">{m.metric}, predicted {fmtNum(m.predicted)}</span>
                  <span className="text-ink-2">actual {fmtNum(m.actual)}</span>
                </div>
                <div className="relative">
                  <GradBar value={(m.actual / max) * 100} />
                  <div className="absolute -top-0.5 h-3 w-0.5 bg-ink pop" style={{ left: `${(m.predicted / max) * 100}%`, animationDelay: "0.7s" }} title="Prediction" />
                </div>
              </div>
            );
          })}
          <p className="text-xs text-ink-3">Bar = actual. White tick = what Signl predicted before it went up.</p>
        </div>
      </Card>

      {data.curve.length > 0 && (
        <Card title="Reach in the first 24 hours">
          <div className="h-36 rise">
            <ResponsiveContainer>
              <AreaChart data={data.curve} margin={{ top: 4, right: 4, left: -20, bottom: 0 }}>
                <defs>
                  <linearGradient id="ar" x1="0" x2="0" y1="0" y2="1">
                    <stop offset="0" stopColor="#ff6eb4" stopOpacity={0.35} />
                    <stop offset="1" stopColor="#ff6eb4" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <XAxis dataKey="hours" type="number" domain={[0, 24]} ticks={[0, 6, 12, 18, 24]} tickFormatter={(h) => `${h}h`}
                  tick={{ fontSize: 11, fill: "#8a877f" }} tickLine={false} axisLine={{ stroke: "#33264a" }} />
                <YAxis tick={{ fontSize: 11, fill: "#8a877f" }} tickLine={false} axisLine={false} tickFormatter={fmtNum} />
                <Tooltip contentStyle={{ background: "#1e1430", border: "1px solid #33264a", borderRadius: 10, color: "#f6f0fb" }} labelStyle={{ color: "#c3b7d3" }} formatter={(v) => [fmtNum(v), "Reach"]} labelFormatter={(h) => `${h} hours in`} />
                <Area type="monotone" dataKey="reach" stroke="#ff6eb4" strokeWidth={2.5} fill="url(#ar)" isAnimationActive={false} dot={false} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
          {data.early_hours != null && <p className="text-xs text-ink-2 mt-2">Most reach came in the first {data.early_hours} hours.</p>}
        </Card>
      )}

      {data.who && (
        <Card title="Who saw it">
          <div className="space-y-2 text-sm">
            <div className="flex justify-between"><span>Followers</span><span>{data.who.followers}%</span></div>
            <GradBar value={data.who.followers} />
            <div className="flex justify-between pt-1"><span>Non-followers</span><span>{data.who.non_followers}%</span></div>
            <GradBar value={data.who.non_followers} />
          </div>
        </Card>
      )}

      <div className="card p-4 space-y-2">
        <div className="text-xs text-ink-3">Main insight</div>
        <div className="font-semibold">{data.insight.title}</div>
        <div className="text-sm">{data.insight.text}</div>
        <Why>{data.insight.why}</Why>
      </div>
    </Screen>
  );
}
