import { useEffect, useState } from "react";
import { api, fmtNum } from "../api";
import { ErrorBox, Logo } from "../components/ui";

export default function Login({ config, onLogin }) {
  const [accounts, setAccounts] = useState([]);
  const [error, setError] = useState(new URLSearchParams(window.location.search).get("error"));

  useEffect(() => {
    api.get("/api/auth/demo-accounts").then(setAccounts).catch((e) => setError(e.message));
  }, []);

  const demo = async (id) => {
    try {
      onLogin(await api.post("/api/auth/demo", { user_id: id }));
    } catch (e) {
      setError(e.message);
    }
  };

  const [tokenAccts, setTokenAccts] = useState([]);
  const [niche, setNiche] = useState({});
  const [busy, setBusy] = useState(null);
  const [note, setNote] = useState(null);
  useEffect(() => {
    if (config?.token_login) api.get("/api/auth/token-accounts").then(setTokenAccts).catch((e) => setError(e.message));
  }, [config?.token_login]);
  const tokenLogin = async (a) => {
    setBusy(a.index);
    setError(null);
    try {
      const r = await api.post("/api/auth/token-login", { index: a.index, niche: niche[a.index] || a.niche || "" });
      if (r.problems?.length) setNote(r.problems.join(" · "));
      onLogin(r.user);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  };

  const creators = accounts.filter((a) => a.role === "creator");
  const brands = accounts.filter((a) => a.role === "brand");

  return (
    <div className="min-h-screen px-5 py-10">
      <div className="max-w-4xl mx-auto">
        <Logo />
        <h1 className="text-3xl md:text-5xl font-semibold tracking-tight mt-10 max-w-2xl rise">
          Know when to post, <span className="grad-text">what to tag,</span> and what to say.
        </h1>
        <p className="text-ink-2 mt-3 max-w-xl rise" style={{ animationDelay: "0.08s" }}>
          Signl learns from your own Instagram posts, then tells you what's working, in plain numbers. Brands use it to find
          creators by content fit, not follower count.
        </p>

        {!(config?.token_login && !config?.instagram_enabled) && (
        <div className="grid md:grid-cols-2 gap-4 mt-8 stagger">
          {["creator", "brand"].map((role) => (
            <div key={role} className="card p-5">
              <div className="text-sm font-semibold capitalize">{role === "creator" ? "I'm a creator" : "I'm a brand"}</div>
              <p className="text-xs text-ink-2 mt-1 mb-4">
                Log in with an Instagram professional (Creator or Business) account. No Facebook Page needed.
              </p>
              {config?.instagram_enabled ? (
                <a className="grad-btn w-full" href={`/api/auth/instagram/login?role=${role}`}>
                  Continue with Instagram
                </a>
              ) : (
                <button className="btn-primary w-full" disabled title="Set IG_APP_ID and IG_APP_SECRET in backend/.env">
                  Instagram login not configured
                </button>
              )}
            </div>
          ))}
        </div>

        )}

        {tokenAccts.length > 0 && (
          <div className="card p-5 mt-4 rise relative overflow-hidden">
            <div className="absolute inset-x-0 top-0 h-1 grad" />
            <div className="text-sm font-semibold">Your connected Instagram accounts</div>
            <p className="text-xs text-ink-2 mt-1 mb-3">From the access tokens in backend/.env. Pick the account's category, then log in. The first login pulls all posts and insights, which can take up to a minute.</p>
            <div className="space-y-2">
              {tokenAccts.map((a) => a.error ? (
                <div key={a.index} className="text-sm text-bad">Token {a.index + 1}: {a.error}</div>
              ) : (
                <div key={a.index} className="flex flex-wrap items-center gap-2 border border-line rounded-xl p-3">
                  <div className="flex-1 min-w-[160px]">
                    <div className="text-sm font-medium">@{a.username}</div>
                    <div className="text-xs text-ink-2">{a.followers ?? "?"} followers · {a.posts ?? "?"} posts · {a.account_type?.toLowerCase()}</div>
                  </div>
                  <label className="sr-only" htmlFor={`n${a.index}`}>Category</label>
                  <select id={`n${a.index}`} className="input w-36!" value={niche[a.index] ?? a.niche ?? ""} onChange={(e) => setNiche({ ...niche, [a.index]: e.target.value })}>
                    <option value="">Category…</option>
                    {["music", "food", "fitness", "tech", "fashion", "travel", "gaming", "beauty", "study", "art", "finance", "other"].map((n) => <option key={n} value={n}>{n}</option>)}
                  </select>
                  <button className="grad-btn" disabled={busy !== null} onClick={() => tokenLogin(a)}>
                    {busy === a.index ? "Pulling your posts…" : "Log in"}
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}

        <div className="mt-4">
          <ErrorBox error={error} />
          {note && <p className="text-xs text-warn mt-2">{note}</p>}
        </div>

        {config?.demo_mode && accounts.length > 0 && (
          <div className="mt-10">
            <h2 className="text-sm font-semibold">Or try a demo account</h2>
            <p className="text-xs text-ink-3 mt-1">Fictional accounts with sample data, so you can explore without connecting Instagram.</p>
            <DemoList title="Creators" items={creators} onPick={demo} />
            <DemoList title="Brands" items={brands} onPick={demo} />
          </div>
        )}
      </div>
    </div>
  );
}

function DemoList({ title, items, onPick }) {
  return (
    <div className="mt-5">
      <div className="text-xs uppercase tracking-wide text-ink-3 mb-2">{title}</div>
      <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-2 stagger">
        {items.map((a) => (
          <button key={a.id} onClick={() => onPick(a.id)} className="card px-4 py-3 text-left">
            <div className="text-sm font-medium">{a.display_name}</div>
            <div className="text-xs text-ink-2">
              @{a.username} · {a.niche} · {fmtNum(a.followers)} followers · {a.posts} posts
              {a.posts < 20 && <span className="chip bg-warn-soft text-warn ml-1">new account</span>}
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}
