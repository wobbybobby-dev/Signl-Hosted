import { useState } from "react";
import { api, fmtNum } from "../api";
import { Card, ErrorBox, PageHeader, useApi } from "../components/ui";

export default function Discover({ user }) {
  const [brief, setBrief] = useState(user.bio || "");
  const [niche, setNiche] = useState("");
  const [minPosts, setMinPosts] = useState(10);
  const [res, setRes] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const niches = useApi("/api/niches");


  const search = async (e) => {
    e?.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setRes(await api.post("/api/brand/search", { brief, niche: niche || null, min_posts: Number(minPosts) }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Find creators"
        subtitle="Ranked by how closely their posts match your brief, then adjusted by how engaged their audience is. Follower count is shown but never used for ranking."
      />
      <Card>
        <form onSubmit={search} className="space-y-3">
          <div>
            <label className="label">Campaign brief</label>
            <textarea className="input min-h-24" value={brief} onChange={(e) => setBrief(e.target.value)} placeholder="What you sell and what kind of content you want…" />
          </div>
          <div className="flex flex-wrap gap-3 items-end">
            <div>
              <label className="label">Niche</label>
              <select className="input w-44! capitalize" value={niche} onChange={(e) => setNiche(e.target.value)}>
                <option value="">Any</option>
                {(niches.data || []).map((n) => (
                  <option key={n} value={n}>{n}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="label">Min. posts</label>
              <input type="number" min={0} className="input w-28!" value={minPosts} onChange={(e) => setMinPosts(e.target.value)} />
            </div>
            <button className="btn-primary" disabled={busy || !brief.trim()}>{busy ? "Searching…" : "Find creators"}</button>
          </div>
        </form>
        <p className="text-xs text-ink-3 mt-3">Search covers creators who've joined Signl and opted in to discovery.</p>
      </Card>
      <ErrorBox error={error} />
      {res && (
        <div className="space-y-3">
          {res.results.length === 0 && <p className="text-sm text-ink-2">No creators match these filters.</p>}
          {res.results.map((r, i) => (
            <Card key={r.creator.id}>
              <div className="flex flex-wrap justify-between gap-4">
                <div className="min-w-0">
                  <div className="text-xs text-ink-3">#{i + 1}</div>
                  <a href={`/p/${r.creator.username}`} target="_blank" rel="noreferrer" className="font-semibold text-ink">{r.creator.display_name}</a>
                  <div className="text-xs text-ink-2">
                    @{r.creator.username} · <span className="capitalize">{r.creator.niche}</span> · {fmtNum(r.creator.followers)} followers ·{" "}
                    {r.posts_last_30d} posts in last 30 days
                  </div>
                  {r.why.length > 0 && (
                    <div className="flex flex-wrap gap-1 mt-2">
                      <span className="text-xs text-ink-3 mr-1">Matches on:</span>
                      {r.why.map((w) => <span key={w} className="chip bg-accent-soft text-accent">{w}</span>)}
                    </div>
                  )}
                </div>
                <div className="text-right">
                  <div className="text-3xl font-semibold tabular-nums">{Math.round(r.fit)}</div>
                  <div className="text-xs text-ink-3">fit score</div>
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3 mt-4">
                <Meter label="Content match (vs best match)" value={r.content_match_relative / 100} text={`${r.content_match_relative}%`} />
                <Meter label="Audience engagement" value={r.engagement_percentile / 100} text={`${r.median_er}% · beats ${r.engagement_percentile}% of creators`} />
              </div>
              {r.sample_captions.length > 0 && (
                <div className="mt-4 text-xs text-ink-2 space-y-1">
                  <div className="text-ink-3">Their best-performing captions</div>
                  {r.sample_captions.map((c) => <p key={c} className="line-clamp-2 border-l-2 border-line pl-2">{c}</p>)}
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

function Meter({ label, value, text }) {
  return (
    <div>
      <div className="flex justify-between text-xs mb-1">
        <span className="text-ink-2">{label}</span>
        <span className="tabular-nums">{text}</span>
      </div>
      <div className="h-1.5 rounded-full bg-line overflow-hidden">
        <div className="h-full bg-accent rounded-full" style={{ width: `${Math.round(value * 100)}%` }} />
      </div>
    </div>
  );
}
