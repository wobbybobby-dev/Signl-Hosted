import { useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtNum } from "../api";
import { Avatar, ErrorBox, Loading, Screen, Why, useApi } from "../components/ui";

const STATUS = {
  sent: ["Sent", "bg-accent-soft text-accent"],
  accepted: ["Accepted", "bg-good-soft text-good"],
  declined: ["Declined", "bg-bad-soft text-bad"],
  completed: ["Finished", "bg-surface text-ink-2 border border-line"],
};

// The creator's Apply tab: brands ranked by niche fit, one-click apply, and where each application stands.
export default function Brands({ user }) {
  const { data, error, loading, reload } = useApi("/api/brands/match");
  const [view, setView] = useState("open");
  const [open, setOpen] = useState(null);
  const [note, setNote] = useState("");
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);

  if (loading && !data) return <Loading />;
  if (error) return <div className="p-4"><ErrorBox error={error} /></div>;

  const apply = async (id) => {
    setErr(null);
    setBusy(true);
    try {
      await api.post(`/api/brands/${id}/apply`, { note });
      setOpen(null);
      setNote("");
      reload();
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const applied = data.filter((m) => m.application);
  const notYet = data.filter((m) => !m.application);
  const count = (s) => applied.filter((m) => m.application.status === s).length;
  const shown = view === "open" ? notYet : applied;

  return (
    <Screen title="Apply to brands" layout="custom">
      <div className="grid grid-cols-[minmax(0,1fr)] lg:grid-cols-3 gap-3 lg:gap-5 mb-5">
        <div className="card p-4 lg:col-span-2 flex flex-col justify-between gap-3">
          <p className="text-sm text-ink-2">
            Brands are ranked by how well their brief matches what you post and your categories, not by your follower count.
            Every application sends your <Link to={`/p/${user.username}`} target="_blank" className="text-accent font-medium">auto-portfolio</Link>.
          </p>
          <div className="flex gap-2">
            <button onClick={() => setView("open")} className={`chip ${view === "open" ? "bg-accent-soft text-accent" : "bg-surface text-ink-2 border border-line"}`}>
              Matched for you · {notYet.length}
            </button>
            <button onClick={() => setView("sent")} className={`chip ${view === "sent" ? "bg-accent-soft text-accent" : "bg-surface text-ink-2 border border-line"}`}>
              Your applications · {applied.length}
            </button>
          </div>
        </div>
        <div className="card p-4 grid grid-cols-3 text-center">
          {[["Sent", count("sent")], ["Accepted", count("accepted")], ["Finished", count("completed")]].map(([l, n]) => (
            <div key={l}>
              <div className="text-2xl font-semibold tabular-nums">{n}</div>
              <div className="text-xs text-ink-3">{l}</div>
            </div>
          ))}
        </div>
      </div>

      {shown.length === 0 && (
        <div className="card p-4 text-sm text-ink-2">
          {view === "open" ? "You've applied to every matched brand. New brands appear here as they join." : "No applications yet. Pick a brand from Matched for you and tap Apply."}
        </div>
      )}

      <div className="grid grid-cols-[minmax(0,1fr)] lg:grid-cols-2 gap-3 lg:gap-5 stagger">
        {shown.map((m) => (
          <div key={m.brand.id} className="card p-4 space-y-2 min-w-0">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3 min-w-0">
                <Avatar user={m.brand} size={44} />
                <div className="min-w-0">
                  <div className="font-semibold truncate">{m.brand.display_name}</div>
                  <div className="text-xs text-ink-2 truncate">@{m.brand.username} · <span className="capitalize">{m.brand.niche}</span> · {fmtNum(m.brand.followers)} followers</div>
                </div>
              </div>
              <div className="text-right shrink-0">
                <div className="text-2xl font-semibold tabular-nums">{m.fit}</div>
                <div className="text-xs text-ink-3">fit</div>
              </div>
            </div>
            <p className="text-sm text-ink-2 line-clamp-2">{m.brand.bio}</p>
            <Why>{m.why}</Why>
            {m.application ? (
              <div className="flex items-center gap-2 text-sm">
                <span className={`chip ${STATUS[m.application.status]?.[1] || ""}`}>{STATUS[m.application.status]?.[0] || m.application.status}</span>
                <span className="text-xs text-ink-3">Applied {new Date(m.application.created_at).toLocaleDateString()}</span>
              </div>
            ) : open === m.brand.id ? (
              <div className="space-y-2">
                <textarea className="input min-h-20" value={note} onChange={(e) => setNote(e.target.value)} placeholder="A short note to the brand (optional)" />
                <ErrorBox error={err} />
                <div className="flex gap-2">
                  <button className="grad-btn" disabled={busy} onClick={() => apply(m.brand.id)}>{busy ? "Sending…" : "Send application"}</button>
                  <button className="btn-ghost" onClick={() => setOpen(null)}>Cancel</button>
                </div>
              </div>
            ) : (
              <button className="grad-btn" onClick={() => { setOpen(m.brand.id); setErr(null); }}>Apply</button>
            )}
          </div>
        ))}
      </div>
    </Screen>
  );
}
