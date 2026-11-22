import { Link } from "react-router-dom";
import { Card, Conf, ErrorBox, Loading, Screen, Why, useApi } from "../components/ui";

export default function Benchmark() {
  const { data, error, loading } = useApi("/api/benchmark");
  if (loading) return <Loading />;
  if (error) return <div className="p-4"><ErrorBox error={error} /></div>;

  return (
    <Screen title="You vs your niche" back>
      <p className="text-sm text-ink-2 px-1">
        Compared with {data.peers} other creators on Signl in{" "}
        <b>{(data.categories || []).join(", ") || "your categories"}</b>. Change categories in <Link to="/settings" className="text-accent">Settings</Link>.
      </p>
      {!data.available ? (
        <Card><p className="text-sm text-ink-2">{data.message}</p></Card>
      ) : (
        <>
          <div className="card p-4 space-y-2">
            <div className="flex justify-between items-center">
              <div className="text-xs text-ink-3">Focus on this</div>
              <Conf level={data.confidence} />
            </div>
            <div className="font-semibold">{data.focus.text}</div>
            <Why>{data.focus.why}</Why>
          </div>
          <div className="card p-4 space-y-1">
            <div className="text-xs text-ink-3">Your strength</div>
            <div className="font-semibold">{data.strength.text}</div>
            <div className="text-xs text-ink-2">{data.strength.why}</div>
          </div>
          <Card title="All measures" subtitle="Where you rank among peers (0 = lowest, 100 = highest)">
            <div className="space-y-4">
              {data.rows.map((r) => (
                <div key={r.key}>
                  <div className="flex justify-between text-sm mb-1.5">
                    <span>{r.label}</span>
                    <span className="tabular-nums text-ink-2">you <b className="text-ink">{r.you}</b> · peers {r.peer_median}</span>
                  </div>
                  <div className="relative h-2 rounded-full bg-line">
                    <div className="absolute top-1/2 -translate-y-1/2 w-3.5 h-3.5 rounded-full grad border-2 border-[#140b1f] shadow-[0_0_12px_rgba(255,110,180,0.6)]"
                      style={{ left: `calc(${r.percentile}% - 7px)` }} />
                    <div className="absolute left-1/2 -top-1 h-4 w-px bg-ink-3" title="Peer median" />
                  </div>
                </div>
              ))}
              <p className="text-xs text-ink-3">Dot = you. Middle line = peer median.</p>
            </div>
          </Card>
        </>
      )}
    </Screen>
  );
}
