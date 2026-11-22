import { Area, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { fmtNum } from "../api";
import { Card, CountUp, ErrorBox, Loading, Screen, useApi } from "../components/ui";

const tip = { background: "#1e1430", border: "1px solid #33264a", borderRadius: 10, color: "#f6f0fb" };
const axis = { fontSize: 11, fill: "#968ba8" };

function chartRows(block, lastDays = 60) {
  const hist = block.history.slice(-lastDays).map((h) => ({ date: h.date, actual: h.value }));
  const join = hist[hist.length - 1];
  const fut = block.forecast.map((f) => ({ date: f.date, forecast: f.value, band: [f.low, f.high] }));
  return [...hist.slice(0, -1), { ...join, forecast: join.actual, band: [join.actual, join.actual] }, ...fut];
}

function ForecastChart({ block, height = 240 }) {
  const rows = chartRows(block);
  const short = (d) => new Date(d).toLocaleDateString([], { day: "numeric", month: "short" });
  return (
    <div style={{ height }}>
      <ResponsiveContainer>
        <ComposedChart data={rows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
          <defs>
            <linearGradient id="fband" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0" stopColor="#ff6eb4" stopOpacity={0.28} />
              <stop offset="1" stopColor="#8134af" stopOpacity={0.08} />
            </linearGradient>
          </defs>
          <XAxis dataKey="date" tickFormatter={short} tick={axis} tickLine={false} axisLine={{ stroke: "#33264a" }} minTickGap={36} />
          <YAxis tick={axis} tickLine={false} axisLine={false} width={44} tickFormatter={fmtNum} domain={["auto", "auto"]} />
          <Tooltip contentStyle={tip} labelFormatter={short}
            formatter={(v, n) => (n === "band" ? [`${fmtNum(v[0])} – ${fmtNum(v[1])}`, "Likely range"] : [fmtNum(v), n === "actual" ? "Actual" : "Forecast"])} />
          <Area dataKey="band" stroke="none" fill="url(#fband)" isAnimationActive={false} />
          <Line dataKey="actual" stroke="#f6f0fb" strokeWidth={2} dot={false} isAnimationActive={false} />
          <Line dataKey="forecast" stroke="#ff6eb4" strokeWidth={2.5} strokeDasharray="6 4" dot={false} isAnimationActive={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

export default function Forecast() {
  const { data, error, loading } = useApi("/api/forecast");
  if (loading) return <Loading />;
  if (error) return <div className="p-4"><ErrorBox error={error} /></div>;

  return (
    <Screen title="Growth forecast" back layout="custom">
      {!data.available ? (
        <Card><p className="text-sm text-ink-2">{data.message}</p></Card>
      ) : (
        <div className="grid grid-cols-[minmax(0,1fr)] gap-3 lg:gap-5 lg:grid-cols-3 stagger">
          <div className="card glow aurora p-5 space-y-1">
            <div className="text-xs text-ink-2">Followers in 30 days</div>
            <div className="text-4xl font-bold tabular-nums num-glow"><CountUp value={data.followers_30d} format={fmtNum} /></div>
            <div className={`text-sm font-medium ${data.change >= 0 ? "text-good" : "text-bad"}`}>
              {data.change >= 0 ? "+" : ""}{fmtNum(data.change)} from {fmtNum(data.followers_now)} today
            </div>
            <div className="text-xs text-ink-3 pt-2">Likely range {fmtNum(data.followers.forecast.at(-1).low)} – {fmtNum(data.followers.forecast.at(-1).high)}</div>
          </div>
          {data.reach && (
            <div className="card p-5 space-y-1">
              <div className="text-xs text-ink-2">Reach over the next 30 days</div>
              <div className="text-4xl font-bold tabular-nums"><CountUp value={data.reach_next_30d} format={fmtNum} /></div>
              <div className="text-sm text-ink-2">vs {fmtNum(data.reach_last_30d)} in the last 30 days</div>
            </div>
          )}
          <Card title="Followers" subtitle="Solid = actual, dashed = forecast, shaded = likely range" className="lg:col-span-3">
            <ForecastChart block={data.followers} />
          </Card>
          {data.reach && (
            <>
              <Card title="Daily reach" subtitle="Accounts reached per day" className="lg:col-span-3">
                <ForecastChart block={data.reach} height={200} />
              </Card>
            </>
          )}
          <p className="text-xs text-ink-3 lg:col-span-3">Based on {data.days_of_history} days of history. Posting more often, or at your best times, moves these numbers; the forecast assumes you keep posting at your recent rate.</p>
        </div>
      )}
    </Screen>
  );
}
