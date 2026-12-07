import { fmtNum } from "../api";
import { Avatar, ErrorBox, Loading, Logo, useApi } from "../components/ui";

export default function Portfolio({ username }) {
  const { data, error, loading } = useApi(`/api/portfolio/${username}`);
  if (loading) return <Loading />;
  if (error) return <div className="p-6"><ErrorBox error={error} /></div>;
  const p = data.profile;

  return (
    <div className="min-h-screen">
      <div className="max-w-[960px] mx-auto px-5 lg:px-8 py-8 lg:py-12 space-y-5 stagger">
        <div className="flex items-center justify-between">
          <Logo />
          <span className="text-xs text-ink-3">Creator portfolio</span>
        </div>
        <div className="card p-5 space-y-3">
          <div className="flex items-center gap-4">
            <Avatar user={p} size={72} ring />
            <div>
              <h1 className="text-xl font-semibold">{p.display_name}</h1>
              <div className="text-sm text-ink-2">@{p.username} · {fmtNum(p.followers)} followers</div>
              <div className="flex flex-wrap gap-1 mt-1">
                {p.categories.map((c) => <span key={c} className="chip bg-accent-soft text-accent capitalize">{c}</span>)}
              </div>
            </div>
          </div>
          {p.bio && <p className="text-sm text-ink-2">{p.bio}</p>}
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {[["Median reach", fmtNum(data.stats.median_reach)], ["Engagement rate", `${data.stats.engagement_rate}%`],
            ["Posts per week", data.stats.posts_per_week], ["Saves per 1k reached", data.stats.saves_per_1k]].map(([l, v]) => (
            <div key={l} className="card p-3">
              <div className="text-xs text-ink-2">{l}</div>
              <div className="text-xl font-semibold tabular-nums">{v}</div>
            </div>
          ))}
        </div>

        <h2 className="font-semibold">Best {data.best_posts[0]?.format === "Reel" ? "Reels" : "posts"}</h2>
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {data.best_posts.map((b, i) => (
            <div key={b.id} className="card overflow-hidden">
              <div className="h-24 grad opacity-90 flex items-end p-3">
                <span className="text-white text-xs font-semibold">#{i + 1} · {b.format} · {b.date}</span>
              </div>
              <div className="p-3 space-y-1">
                <div className="text-sm line-clamp-2">{b.first_line}</div>
                <div className="text-xs text-ink-2 tabular-nums">{fmtNum(b.reach)} reach · {b.saves} saves · {b.shares} shares</div>
                <div className="text-xs font-medium text-good">{b.lift.toFixed(2)}x their usual post</div>
              </div>
            </div>
          ))}
        </div>

        <div className="grid sm:grid-cols-2 gap-3">
          <div className="card p-4 space-y-2">
            <div className="font-semibold text-sm">What works best</div>
            {data.strengths.map((s) => (
              <div key={s.label} className="flex justify-between text-sm"><span>{s.label}</span><span className="text-good font-medium">{s.lift}</span></div>
            ))}
            {data.themes.length > 0 && (
              <div className="flex flex-wrap gap-1 pt-1">{data.themes.map((t) => <span key={t} className="chip bg-surface border border-line text-ink-2">{t}</span>)}</div>
            )}
          </div>
          {data.audience && (
            <div className="card p-4 space-y-1 text-sm">
              <div className="font-semibold">Audience</div>
              <div>Mostly {data.audience.top_age?.replace("-", " to ")}</div>
              <div>Top city: {data.audience.top_city}</div>
              <div>{data.audience.women_pct}% women</div>
              <div className="flex flex-wrap gap-1 pt-1">{data.top_tags.map((t) => <span key={t} className="chip bg-accent-soft text-accent">#{t}</span>)}</div>
            </div>
          )}
        </div>
        <p className="text-xs text-ink-3 text-center">{data.note} Made with Signl.</p>
      </div>
    </div>
  );
}
