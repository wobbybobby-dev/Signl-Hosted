import { useState } from "react";
import { Card, ErrorBox, Loading, Screen, Why, useApi } from "../components/ui";

export default function Thumbnails() {
  const status = useApi("/api/thumbnails/status");
  const [files, setFiles] = useState([]);
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [heat, setHeat] = useState({});

  if (status.loading) return <Loading />;
  if (status.error) return <div className="p-4"><ErrorBox error={status.error} /></div>;
  const st = status.data;

  const pick = (e) => {
    const list = Array.from(e.target.files || []).slice(0, 4);
    setFiles(list.map((f) => ({ file: f, url: URL.createObjectURL(f) })));
    setRes(null);
  };
  const score = async () => {
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      files.forEach((f) => fd.append("images", f.file));
      const r = await fetch("/api/thumbnails/score", { method: "POST", body: fd, credentials: "same-origin" });
      const body = await r.json();
      if (!r.ok) throw new Error(body.error || "Scoring failed");
      setRes(body);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const preview = (name) => files.find((f) => f.file.name === name)?.url;

  return (
    <Screen title="Cover scorer" back layout="custom">
      <div className="grid grid-cols-[minmax(0,1fr)] gap-3 lg:gap-5 lg:grid-cols-3 stagger">
        <div className="space-y-3 lg:space-y-5 min-w-0">
          <Card title="Which cover should you post?">
            <p className="text-sm text-ink-2">
              Upload 2–4 options for the same post. Signl compares them with how your past covers performed, ranks them and shows which parts of each image matter.
            </p>
            {st.available ? (
              <div className="mt-4 space-y-3">
                <label className="block cursor-pointer rounded-xl border border-dashed border-white/20 hover:border-accent/60 transition p-5 text-center text-sm text-ink-2">
                  <input type="file" accept="image/*" multiple onChange={pick} className="sr-only" />
                  {files.length ? `${files.length} image${files.length > 1 ? "s" : ""} chosen. Click to change.` : "Choose up to 4 images"}
                </label>
                {files.length > 0 && (
                  <div className="grid grid-cols-4 gap-2">
                    {files.map((f) => <img key={f.url} src={f.url} alt="" className="aspect-square object-cover rounded-lg" />)}
                  </div>
                )}
                <button className="grad-btn w-full" disabled={!files.length || busy} onClick={score}>
                  {busy ? "Looking at your covers…" : "Rank these covers"}
                </button>
                <ErrorBox error={error} />
              </div>
            ) : (
              <p className="text-sm text-warn mt-3">{st.message}</p>
            )}
          </Card>
          {st.available && (
            <Card title="How accurate it is" subtitle={`Learned from ${st.images} of your covers`}>
              <div className="space-y-1.5 text-sm">
                <div className="flex justify-between"><span>Picks the better of two covers</span><b className="tabular-nums">{st.eval.pair_order_accuracy ?? "–"}%</b></div>
              </div>
              <p className="text-xs text-ink-3 mt-3">50% would be a coin flip. Accuracy improves as more of your posts (and your team's) are synced.</p>
            </Card>
          )}
        </div>

        <div className="lg:col-span-2 space-y-3 lg:space-y-5 min-w-0">
          {!res && (
            <div className="card p-8 text-center text-sm text-ink-3 min-h-[200px] flex items-center justify-center">
              Your ranked covers will appear here.
            </div>
          )}
          {res && (
            <div className="grid gap-3 sm:grid-cols-2">
              {res.results.map((r) => (
                <div key={r.name} className={`card p-3 space-y-3 ${r.rank === 1 ? "glow" : ""}`}>
                  <div className="relative">
                    <img src={heat[r.name] ? r.heatmap : preview(r.name) || r.heatmap} alt="" className="w-full aspect-square object-cover rounded-xl" />
                    <span className={`absolute top-2 left-2 chip ${r.rank === 1 ? "grad text-white" : "bg-black/60 text-white"}`}>#{r.rank}</span>
                    <button onClick={() => setHeat({ ...heat, [r.name]: !heat[r.name] })}
                      className="absolute bottom-2 right-2 chip bg-black/60 text-white hover:bg-black/80">
                      {heat[r.name] ? "Show photo" : "Where it looks"}
                    </button>
                  </div>
                  <div className="flex items-baseline justify-between">
                    <span className="text-sm text-ink-2 truncate">{r.name}</span>
                    <span className="text-2xl font-bold tabular-nums">{r.predicted_lift.toFixed(2)}x</span>
                  </div>
                  <Why>{r.why}</Why>
                  {r.look_alikes.length > 0 && (
                    <div>
                      <div className="text-xs text-ink-3 mb-1.5">Your most similar past posts</div>
                      <div className="flex gap-2">
                        {r.look_alikes.map((a) => (
                          <a key={a.post_id} href={`/post/${a.post_id}`} className="relative w-16">
                            <img src={`/api/media/post/${a.post_id}`} alt="" className="w-16 h-16 rounded-lg object-cover" />
                            <span className="absolute bottom-0.5 right-0.5 chip bg-black/70 text-white text-[10px]! px-1!">{a.lift.toFixed(1)}x</span>
                          </a>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
          <p className="text-xs text-ink-3">x = predicted performance compared with your usual post. “Where it looks” shows the parts of the image that mattered most.</p>
        </div>
      </div>
    </Screen>
  );
}
