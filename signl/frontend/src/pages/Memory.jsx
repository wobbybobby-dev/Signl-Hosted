import { useState } from "react";
import { api } from "../api";
import { Card, Conf, ErrorBox, Loading, Screen, useApi } from "../components/ui";

const SOURCE = {
  learned: ["bg-accent-soft text-accent", "Learned from your posts"],
  outcome: ["bg-good-soft text-good", "Learned from results"],
  feedback: ["bg-warn-soft text-warn", "Learned from your clicks"],
  correction: ["inverse", "You set this"],
};
const TYPES = ["behind_the_scenes", "tutorial", "list", "announcement", "showcase", "story", "humor"];

export default function Memory() {
  const { data, error, loading, reload } = useApi("/api/memory");
  const [editing, setEditing] = useState(null);
  const [draft, setDraft] = useState("");
  const [tell, setTell] = useState({ key: "voice.tone", value: "" });
  const [msg, setMsg] = useState(null);

  if (loading && !data) return <Loading />;
  if (error) return <div className="p-4"><ErrorBox error={error} /></div>;

  const save = async (id) => {
    await api.patch(`/api/memory/${id}`, { text: draft });
    setEditing(null);
    reload();
  };
  const forget = async (item) => {
    await api.del(`/api/memory/${item.id}${item.value === null ? "?hard=1" : ""}`);
    reload();
  };
  const add = async (e) => {
    e.preventDefault();
    setMsg(null);
    try {
      const value = tell.key === "preference.avoid_content" ? [tell.value] : tell.value;
      await api.post("/api/memory", { key: tell.key, value });
      setTell({ ...tell, value: "" });
      setMsg("Saved. Signl will use this from now on.");
      reload();
    } catch (err) {
      setMsg(err.message);
    }
  };
  const reset = async (what) => {
    const r = await api.post("/api/memory/reset", { what });
    setMsg(`Cleared ${r.cleared} items. Run a check on Home to re-learn.`);
    reload();
  };

  return (
    <Screen title="What Signl remembers" back>
      <p className="text-sm text-ink-2 px-1">
        Everything Signl believes about your account, where it came from, and the numbers behind it. Your corrections always win: Signl never
        overwrites them when it re-learns.
      </p>
      <div className="card p-3 text-xs text-ink-2">
        <b className="text-ink">Scope:</b> {data.scope.message}
      </div>

      {data.groups.map((g) => (
        <Card key={g.kind} title={g.label}>
          <div className="space-y-3">
            {g.items.map((it) => (
              <div key={it.id} className={`border-b border-line last:border-0 pb-3 last:pb-0 ${it.value === null ? "opacity-60" : ""}`}>
                {editing === it.id ? (
                  <div className="space-y-2">
                    <textarea className="input min-h-16" value={draft} onChange={(e) => setDraft(e.target.value)} />
                    <div className="flex gap-2">
                      <button className="grad-btn py-1.5!" onClick={() => save(it.id)}>Save correction</button>
                      <button className="btn-ghost py-1.5!" onClick={() => setEditing(null)}>Cancel</button>
                    </div>
                  </div>
                ) : (
                  <>
                    <div className="text-sm">{it.text}</div>
                    {it.evidence && <div className="text-xs text-ink-3 mt-0.5">{it.evidence}</div>}
                    <div className="flex flex-wrap items-center gap-2 mt-2">
                      <span className={`chip ${(SOURCE[it.source] || SOURCE.learned)[0]}`}>{(SOURCE[it.source] || SOURCE.learned)[1]}</span>
                      {it.confidence && <Conf level={it.confidence} />}
                      <span className="ml-auto flex gap-3 text-xs">
                        {it.value !== null && (
                          <button className="text-accent font-medium" onClick={() => { setEditing(it.id); setDraft(it.text); }}>Correct</button>
                        )}
                        <button className="text-ink-3 underline" onClick={() => forget(it)}>{it.value === null ? "Let Signl re-learn" : "Forget"}</button>
                      </span>
                    </div>
                  </>
                )}
              </div>
            ))}
          </div>
        </Card>
      ))}
      {data.groups.length === 0 && <Card><p className="text-sm text-ink-2">Nothing yet. Run a check on Home and Signl will start learning.</p></Card>}

      <Card title="Tell Signl something" subtitle="Saved as your correction; it overrides anything learned">
        <form onSubmit={add} className="space-y-2">
          <select className="input" value={tell.key} onChange={(e) => setTell({ key: e.target.value, value: "" })}>
            <option value="voice.tone">My voice / tone</option>
            <option value="voice.avoid">Words or things to never use</option>
            <option value="voice.always">Always include (e.g. a hashtag)</option>
            <option value="voice.notes">Anything else about my style</option>
            <option value="preference.avoid_content">Don't suggest this type of post</option>
          </select>
          {tell.key === "preference.avoid_content" ? (
            <select className="input" value={tell.value} onChange={(e) => setTell({ ...tell, value: e.target.value })}>
              <option value="">Choose a type</option>
              {TYPES.map((t) => <option key={t} value={t}>{t.replace(/_/g, "-")}</option>)}
            </select>
          ) : (
            <input className="input" value={tell.value} onChange={(e) => setTell({ ...tell, value: e.target.value })}
              placeholder={tell.key === "voice.tone" ? "e.g. warm, a bit cheeky, never salesy" : tell.key === "voice.avoid" ? "e.g. emojis, 'guys'" : "e.g. #stagelightsessions"} />
          )}
          <button className="grad-btn w-full" disabled={!String(tell.value).trim()}>Save</button>
        </form>
        {msg && <p className="text-xs text-ink-2 mt-2">{msg}</p>}
      </Card>

      <Card title="Reset">
        <div className="flex flex-wrap gap-2">
          <button className="btn-ghost" onClick={() => reset("learned")}>Reset learned (keep my corrections)</button>
          <button className="btn-ghost text-bad!" onClick={() => reset("all")}>Reset everything</button>
        </div>
      </Card>
    </Screen>
  );
}
