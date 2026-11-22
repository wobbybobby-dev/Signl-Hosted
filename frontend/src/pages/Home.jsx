import { useState } from "react";
import { Link } from "react-router-dom";
import { fmtNum } from "../api";
import { moreLinks } from "../nav";
import { Avatar, Conf, CountUp, ErrorBox, Loading, Screen, Why, useApi } from "../components/ui";

export default function Home({ user }) {
  const { data, error, loading } = useApi("/api/home");
  const loop = useApi("/api/loop");
  const fc = useApi("/api/forecast");
  if (loading) return <Loading />;
  if (error) return <div className="p-4"><ErrorBox error={error} /></div>;
  const p = data.profile;

  const forecast = fc.data;

  return (
    <Screen title="Dashboard" layout="custom" right={user.is_demo && <span className="text-xs text-ink-3">Sample data</span>}>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-3 lg:gap-5 lg:grid-cols-3 stagger">
        {/* left column on desktop: who you are + how Signl learns */}
        <div className="space-y-3 lg:space-y-5 min-w-0">
          <div className="card glow aurora p-4 lg:p-6">
            <div className="flex items-center gap-3 lg:flex-col lg:text-center lg:gap-3">
              <Avatar user={user} size={72} ring />
              <div className="min-w-0">
                <div className="font-display text-lg lg:text-xl font-bold truncate">@{p.username}</div>
                <div className="text-xs text-ink-2 capitalize">{user.role} account, {p.niche || "no niche"}</div>
              </div>
            </div>
            <div className="grid grid-cols-3 text-center mt-4 lg:mt-6">
              {[["Posts", p.posts], ["Followers", p.followers], ["Following", p.following]].map(([l, v]) => (
                <div key={l}>
                  <div className="text-xl lg:text-2xl font-bold tabular-nums num-glow"><CountUp value={v} format={fmtNum} /></div>
                  <div className="text-xs text-ink-2">{l}</div>
                </div>
              ))}
            </div>
          </div>
          {loop.data && <LoopCard loop={loop.data} />}
        </div>

        {/* main area */}
        <div className="lg:col-span-2 space-y-3 lg:space-y-5 min-w-0">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            {data.stats.map((s) => (
              <div key={s.key} className="card card-hover p-3.5 lg:p-4">
                <div className="text-xs text-ink-2">{s.label}</div>
                <div className="text-[28px] leading-tight font-bold tabular-nums mt-0.5"><CountUp value={s.value} format={fmtNum} /></div>
                {s.change != null && (
                  <div className={`text-xs font-medium ${s.change >= 0 ? "text-good" : "text-bad"}`}>
                    {s.change >= 0 ? "+" : ""}{s.change}%{s.key === "reach" ? " vs prior" : ""}
                  </div>
                )}
              </div>
            ))}
          </div>

          {forecast?.available && (
            <Link to="/forecast" className="card card-hover p-4 flex items-center justify-between gap-4">
              <div>
                <div className="text-xs text-ink-2">Followers in 30 days (forecast)</div>
                <div className="text-2xl font-bold tabular-nums"><CountUp value={forecast.followers_30d} format={fmtNum} />
                  <span className={`text-sm ml-2 ${forecast.change >= 0 ? "text-good" : "text-bad"}`}>{forecast.change >= 0 ? "+" : ""}{fmtNum(forecast.change)}</span>
                </div>
              </div>
              <span className="text-xs text-accent font-medium">See forecast →</span>
            </Link>
          )}

          <h2 className="font-semibold pt-1">Insight panel</h2>
          <div className="grid gap-3 lg:grid-cols-2">
            {data.insights.map((c) => (
              <div key={c.key} className="card card-hover p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <div className="font-semibold">{c.title}</div>
                  <Conf level={c.confidence} />
                </div>
                <div className="text-sm">{c.text}</div>
                {c.advice && <div className="text-sm font-medium text-accent">{c.advice}</div>}
                <Why>{c.why}</Why>
                {c.key === "time" && <Link to="/best-times" className="text-xs text-accent font-medium">See every time slot →</Link>}
                {c.key === "hashtag" && <Link to="/hashtags" className="text-xs text-accent font-medium">All your hashtags →</Link>}
              </div>
            ))}
          </div>

          <div className="flex items-center justify-between pt-1">
            <h2 className="font-semibold">Recent posts</h2>
            <Link to="/audience" className="text-xs text-accent font-medium">Audience →</Link>
          </div>
          <div className="card divide-y divide-line lg:grid lg:grid-cols-2 lg:divide-y-0">
            {data.recent_posts.map((post) => (
              <Link key={post.id} to={`/post/${post.id}`} className="flex items-center gap-3 p-3 hover:bg-white/5 transition-colors group rounded-xl">
                <Thumb post={post} />
                <div className="min-w-0 flex-1">
                  <div className="text-sm truncate">{post.first_line}</div>
                  <div className="text-xs text-ink-3">
                    {new Date(post.timestamp).toLocaleDateString([], { day: "numeric", month: "short" })} · {fmtNum(post.reach)} reach
                  </div>
                </div>
                <span className={`text-xs font-medium tabular-nums ${post.lift >= 1 ? "text-good" : "text-bad"}`}>{post.lift.toFixed(2)}x</span>
              </Link>
            ))}
          </div>

          <div className="lg:hidden space-y-3">
            <h2 className="font-semibold pt-2">More</h2>
            <div className="card divide-y divide-line text-sm">
              {moreLinks(user).map(([to, l, d]) => (
                <Link key={to} to={to} className="flex items-center justify-between p-3 hover:bg-white/5 transition-colors group">
                  <div>
                    <div className="font-medium">{l}</div>
                    <div className="text-xs text-ink-3">{d}</div>
                  </div>
                  <span className="text-ink-3 transition-transform group-hover:translate-x-1">›</span>
                </Link>
              ))}
            </div>
          </div>
        </div>
      </div>
    </Screen>
  );
}

function Thumb({ post }) {
  const [broken, setBroken] = useState(false);
  if (post.has_image && !broken) {
    return <img src={`/api/media/post/${post.id}`} alt="" onError={() => setBroken(true)}
      className="w-11 h-11 rounded-lg object-cover shrink-0 transition-transform group-hover:scale-105" />;
  }
  return (
    <div className="w-11 h-11 rounded-lg bg-accent-soft text-accent text-[10px] flex items-center justify-center shrink-0 transition-transform group-hover:scale-105">
      {post.format}
    </div>
  );
}

function LoopCard({ loop }) {
  const steps = [
    ["Suggest", `${loop.suggest.count} ${loop.suggest.label}`],
    ["Publish", `${loop.publish.count} ${loop.publish.label}`],
    ["Measure", loop.measure.text],
    ["Remember", `${loop.memory.count} things learned, ${loop.corrections} set by you`],
  ];
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between mb-3">
        <div className="font-semibold">How Signl learns</div>
        <span className="text-xs text-ink-3">a closed loop</span>
      </div>
      <ol className="space-y-2 stagger">
        {steps.map(([t, d], i) => (
          <li key={t}>
            <div className="flex gap-3 items-start">
              <span className="w-6 h-6 rounded-full grad text-white text-xs font-semibold flex items-center justify-center shrink-0 pop" style={{ animationDelay: `${0.15 + i * 0.12}s` }}>{i + 1}</span>
              <span className="text-sm"><b>{t}</b> <span className="text-ink-2">· {d}</span></span>
            </div>
          </li>
        ))}
      </ol>
      <p className="text-xs text-ink-3 mt-3">Then suggestions improve from what was measured and remembered, and the loop starts again.</p>
    </div>
  );
}
