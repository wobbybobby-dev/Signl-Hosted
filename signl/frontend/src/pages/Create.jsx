import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, DAYS } from "../api";
import { Card, Conf, ErrorBox, Screen } from "../components/ui";

const FORMATS = [["REELS", "Reel"], ["CAROUSEL_ALBUM", "Carousel"], ["IMAGE", "Photo"]];

function loadDraft() {
  try {
    return JSON.parse(sessionStorage.getItem("signl-draft")) || {};
  } catch {
    return {};
  }
}

export default function Create({ config }) {
  const saved = loadDraft();
  const [topic, setTopic] = useState(saved.topic || "");
  const [res, setRes] = useState(saved.res || null);
  const [caption, setCaption] = useState(saved.caption || "");
  const [media, setMedia] = useState(saved.media || "REELS");
  const [when, setWhen] = useState(saved.when || null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const navigate = useNavigate();

  useEffect(() => {
    try {
      sessionStorage.setItem("signl-draft", JSON.stringify({ topic, res, caption, media, when }));
    } catch {
      /* storage unavailable */
    }
  }, [topic, res, caption, media, when]);

  const suggest = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api.post("/api/create/suggest", { topic });
      setRes(r);
      if (!when && r.best_time?.action) setWhen(r.best_time.action);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const toggleTag = (tag) => {
    const rx = new RegExp(`\\s*#${tag}\\b`, "i");
    setCaption((c) => (rx.test(c) ? c.replace(rx, "") : `${c.trimEnd()} #${tag}`));
  };

  const check = () => {
    const w = when || { day: 3, hour: 19 };
    navigate("/create/verdict", { state: { caption, day: w.day, hour: w.hour, media_type: media } });
  };

  return (
    <Screen title="Create">
      <Card>
        <form onSubmit={suggest} className="space-y-3">
          <label className="label">What is the post about?</label>
          <input className="input" value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="e.g. open mic night this Friday" />
          <button className="grad-btn w-full" disabled={busy || !topic.trim()}>{busy ? "Thinking…" : "Suggest captions"}</button>
        </form>
      </Card>
      <ErrorBox error={error} />

      {res && (
        <>
          <h2 className="font-semibold pt-1">Caption suggestions</h2>
          {res.items.map((it, i) => (
            <div key={i} className={`card card-hover p-4 rise ${caption === it.text ? "border-accent ring-2 ring-accent/15" : ""}`} style={{ animationDelay: `${i * 0.08}s` }}>
              <p className="text-sm whitespace-pre-wrap">{it.text.split("\n\n")[0]}</p>
              <div className="flex items-center justify-between mt-3">
                <span className="text-xs text-ink-3">{it.label}</span>
                <div className="flex gap-2">
                  <button className="grad-btn py-1.5!" onClick={() => setCaption(it.text)}>Use</button>
                  <button className="btn-ghost py-1.5!" onClick={() => setCaption(it.text)}>Edit</button>
                </div>
              </div>
            </div>
          ))}
          <p className="text-xs text-ink-3 px-1">Written by {res.source === "template" ? "Signl's built-in writer" : res.source}, using your {res.examples_used} best captions as examples.</p>

          {res.on_screen?.length > 0 && media === "REELS" && (
            <Card title="On-screen text for your Reel" subtitle="Short overlays, led by the hook types that work for you">
              <div className="space-y-2">
                {res.on_screen.map((o) => (
                  <div key={o.text} className="flex items-center justify-between gap-3 rounded-xl bg-black/50 border border-white/10 text-white px-3 py-2.5">
                    <span className="font-semibold text-sm">{o.text}</span>
                    <span className="text-[10px] uppercase tracking-wide opacity-70">{o.hook}</span>
                  </div>
                ))}
              </div>
            </Card>
          )}
          {res.voice && <p className="text-xs text-ink-3 px-1">Brand voice: {res.voice}</p>}

          <Card title="Hashtags">
            <div className="flex flex-wrap gap-2">
              {res.hashtags.map((h) => (
                <button key={h.tag} onClick={() => toggleTag(h.tag)}
                  className={`chip text-sm! px-3! py-1! transition-transform hover:scale-105 active:scale-95 ${h.tested ? "bg-accent-soft text-accent border border-accent/30" : "border border-dashed border-ink-3 text-ink-2"}`}>
                  #{h.tag} <span className="ml-1 text-xs opacity-80">{h.lift}</span>
                </button>
              ))}
            </div>
            <p className="text-xs text-ink-3 mt-3">Solid = worked on your past posts. Dashed = new, no history yet. Tap to add or remove.</p>
          </Card>

          {res.best_time && (
            <Card>
              <div className="flex items-center justify-between">
                <div>
                  <div className="text-xs text-ink-2">Best time</div>
                  <div className="font-semibold">{res.best_time.text}</div>
                </div>
                <Conf level={res.best_time.confidence} />
              </div>
            </Card>
          )}
        </>
      )}

      <Card title="Your post">
        <div className="space-y-3">
          <textarea className="input min-h-28" value={caption} onChange={(e) => setCaption(e.target.value)} placeholder="Pick a suggestion above or write your own…" />
          <div className="grid grid-cols-3 gap-2">
            <select className="input" value={media} onChange={(e) => setMedia(e.target.value)}>
              {FORMATS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
            <select className="input" value={when?.day ?? 3} onChange={(e) => setWhen({ hour: when?.hour ?? 19, day: Number(e.target.value) })}>
              {DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}
            </select>
            <select className="input" value={when?.hour ?? 19} onChange={(e) => setWhen({ day: when?.day ?? 3, hour: Number(e.target.value) })}>
              {Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{`${h % 12 || 12} ${h < 12 ? "am" : "pm"}`}</option>)}
            </select>
          </div>
          <button className="grad-btn w-full" disabled={!caption.trim()} onClick={check}>Check my post</button>
        </div>
      </Card>
    </Screen>
  );
}
