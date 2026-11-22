import { useState } from "react";
import { api } from "../api";
import { Card, ErrorBox, PageHeader } from "../components/ui";

const NICHES = ["food", "fitness", "tech", "fashion", "travel", "gaming", "beauty", "study", "music", "art", "finance", "other"];

export default function Settings({ user, onUpdate, onLogout }) {
  const [form, setForm] = useState({
    niche: user.niche || "",
    bio: user.bio || "",
    timezone: user.timezone || "Asia/Kolkata",
    discoverable: user.discoverable,
    portfolio_public: user.portfolio_public,
    categories: user.categories || [],
  });
  const toggleCat = (c) => {
    const has = form.categories.includes(c);
    if (!has && form.categories.length >= 3) return;
    setForm({ ...form, categories: has ? form.categories.filter((x) => x !== c) : [...form.categories, c] });
  };
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState(null);
  const isBrand = user.role === "brand";
  const [motion, setMotion] = useState(() => {
    try {
      return localStorage.getItem("signl-motion") !== "off";
    } catch {
      return true;
    }
  });
  const toggleMotion = () => {
    const next = !motion;
    setMotion(next);
    document.documentElement.classList.toggle("reduce-motion", !next);
    try {
      localStorage.setItem("signl-motion", next ? "on" : "off");
    } catch {
      /* ignore */
    }
  };

  const save = async (e) => {
    e.preventDefault();
    setError(null);
    try {
      onUpdate(await api.patch("/api/account", form));
      setSaved(true);
      setTimeout(() => setSaved(false), 1500);
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="space-y-6 max-w-2xl">
      <PageHeader title="Settings" />
      <Card>
        <form onSubmit={save} className="space-y-4">
          <div>
            <label className="label">Niche</label>
            <select className="input capitalize" value={form.niche} onChange={(e) => setForm({ ...form, niche: e.target.value })}>
              <option value="">Choose one</option>
              {NICHES.map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </div>
          <div>
            <span className="label">Personalisation scope: up to 3 categories ({form.categories.length}/3)</span>
            <div className="flex flex-wrap gap-2">
              {NICHES.map((n) => {
                const on = form.categories.includes(n);
                return (
                  <button type="button" key={n} onClick={() => toggleCat(n)} aria-pressed={on}
                    disabled={!on && form.categories.length >= 3}
                    className={`chip text-sm! px-3! py-1! capitalize border ${on ? "bg-accent-soft text-accent border-accent/40" : "bg-panel text-ink-2 border-line disabled:opacity-40"}`}>
                    {n}
                  </button>
                );
              })}
            </div>
            <p className="text-xs text-ink-3 mt-1">Comparisons, trends and brand matches only use these categories, so unrelated niches don't blur your advice.</p>
          </div>
          <div>
            <label className="label">{isBrand ? "Default campaign brief" : "About your content"}</label>
            <textarea className="input min-h-24" value={form.bio} onChange={(e) => setForm({ ...form, bio: e.target.value })} />
            <p className="text-xs text-ink-3 mt-1">
              {isBrand ? "Pre-fills creator search." : "Helps brands find you. Describe what you post, not your follower count."}
            </p>
          </div>
          <div>
            <label className="label">Timezone</label>
            <input className="input" value={form.timezone} onChange={(e) => setForm({ ...form, timezone: e.target.value })} />
          </div>
          {!isBrand && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={form.discoverable} onChange={(e) => setForm({ ...form, discoverable: e.target.checked })} />
              Let brands on Signl find me in creator search
            </label>
          )}
          {!isBrand && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={form.portfolio_public} onChange={(e) => setForm({ ...form, portfolio_public: e.target.checked })} />
              Make my auto-portfolio public (<a href={`/p/${user.username}`} target="_blank" rel="noreferrer" className="text-accent">view</a>)
            </label>
          )}
          <ErrorBox error={error} />
          <button className="btn-primary">{saved ? "Saved" : "Save"}</button>
        </form>
      </Card>
      <Card title="Animations">
        <label className="flex items-center justify-between gap-3 text-sm cursor-pointer">
          <span>
            Motion and transitions
            <span className="block text-xs text-ink-3">Turn off if movement on screen is distracting.</span>
          </span>
          <button type="button" role="switch" aria-checked={motion} onClick={toggleMotion}
            className={`relative w-12 h-7 rounded-full transition-colors shrink-0 ${motion ? "grad" : "bg-line"}`}>
            <span className={`absolute top-1 w-5 h-5 rounded-full bg-white shadow transition-all ${motion ? "left-6" : "left-1"}`} />
          </button>
        </label>
      </Card>
      <Card title="Instagram connection">
        <p className="text-sm text-ink-2">
          {user.is_demo
            ? "This is a demo account with sample data."
            : user.connected
              ? `Connected. Last synced ${user.last_synced_at ? new Date(user.last_synced_at + "Z").toLocaleString() : "never"}. Signl refreshes your login automatically before it expires.`
              : "Not connected."}
        </p>
        <button className="btn-ghost mt-3" onClick={onLogout}>Log out</button>
      </Card>
    </div>
  );
}
