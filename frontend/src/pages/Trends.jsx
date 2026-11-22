import { useState } from "react";
import { api } from "../api";
import { Card, ErrorBox, Loading, PageHeader, Why, useApi } from "../components/ui";

const LABEL = {
  "Fits you": "bg-good-soft text-good",
  Stretch: "bg-warn-soft text-warn",
  Skip: "bg-surface text-ink-2 border border-line",
};

export default function Trends({ user }) {
  const { data, error, loading, reload } = useApi("/api/trends/fit");
  const [form, setForm] = useState({ tag: "", note: "" });
  const [formErr, setFormErr] = useState(null);
  const [show, setShow] = useState("Fits you");

  const add = async (e) => {
    e.preventDefault();
    setFormErr(null);
    try {
      await api.post("/api/trends", { ...form, niche: user.niche || null });
      setForm({ tag: "", note: "" });
      reload();
    } catch (err) {
      setFormErr(err.message);
    }
  };

  if (loading && !data) return <Loading />;
  if (error) return <ErrorBox error={error} />;
  const counts = data.trends.reduce((a, t) => ({ ...a, [t.label]: (a[t.label] || 0) + 1 }), {});
  const rows = data.trends.filter((t) => show === "All" || t.label === show);

  return (
    <div className="space-y-4">
      <PageHeader
        title="Trends for you"
        subtitle="Not just what's trending: how well each trend fits your content, your categories and its momentum. Scored 0–100."
      />
      <div className="flex flex-wrap gap-2">
        {["Fits you", "Stretch", "Skip", "All"].map((k) => (
          <button key={k} onClick={() => setShow(k)} className={show === k ? "grad-btn py-1.5!" : "btn-ghost py-1.5!"}>
            {k} {k === "All" ? data.trends.length : counts[k] || 0}
          </button>
        ))}
      </div>
      {rows.map((t) => (
        <div key={t.tag} className="card p-4 space-y-2">
          <div className="flex items-center justify-between gap-3">
            <div className="font-semibold">#{t.tag}</div>
            <div className="flex items-center gap-2">
              <span className={`chip ${LABEL[t.label]}`}>{t.label}</span>
              <span className="text-lg font-semibold tabular-nums w-8 text-right">{t.score}</span>
            </div>
          </div>
          <div className="h-1.5 rounded-full bg-line overflow-hidden"><div className="h-full grad" style={{ width: `${t.score}%` }} /></div>
          <Why>{t.why}</Why>
          <div className="text-xs text-ink-3">{t.source === "manual" ? "Added by hand" : "Detected across creators on Signl"}</div>
        </div>
      ))}
      {rows.length === 0 && <p className="text-sm text-ink-2">Nothing here right now.</p>}
      <p className="text-xs text-ink-3">Score = 45% how close the trend's posts are to your captions + 35% category match + 20% momentum.</p>

      <Card title="Spotted a trend?" subtitle="Add it and Signl scores it for you">
        <form onSubmit={add} className="space-y-2">
          <input className="input" placeholder="#hashtag" value={form.tag} onChange={(e) => setForm({ ...form, tag: e.target.value })} />
          <input className="input" placeholder="What it's about (helps the fit score)" value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />
          <button className="grad-btn w-full" disabled={!form.tag.trim()}>Add</button>
        </form>
        <ErrorBox error={formErr} />
      </Card>
    </div>
  );
}
