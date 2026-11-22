import { useEffect, useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { api, DAYS, fmtNum } from "../api";
import { Conf, CountUp, ErrorBox, Loading, Screen } from "../components/ui";

function applyPatch(draft, patch) {
  const d = { ...draft };
  if (patch.day != null) d.day = patch.day;
  if (patch.hour != null) d.hour = patch.hour;
  const [body, ...rest] = d.caption.split(/\n\n(?=#)/);
  let tags = rest.join(" ");
  let text = body;
  if (patch.append && !text.includes(patch.append)) text = `${text.trimEnd()} ${patch.append}`;
  if (patch.add_tags) tags = `${tags} ${patch.add_tags.map((t) => "#" + t).join(" ")}`.trim();
  if (patch.remove_tags) {
    for (const t of patch.remove_tags) {
      const rx = new RegExp(`\\s*#${t}\\b`, "gi");
      tags = tags.replace(rx, "");
      text = text.replace(rx, "");
    }
  }
  d.caption = tags.trim() ? `${text.trim()}\n\n${tags.trim()}` : text.trim();
  return d;
}

export default function Verdict() {
  const { state } = useLocation();
  const navigate = useNavigate();
  const [draft, setDraft] = useState(state);
  const [v, setV] = useState(null);
  const [error, setError] = useState(null);
  const [handled, setHandled] = useState({});
  const [toast, setToast] = useState(null);
  const [ringReady, setRingReady] = useState(false);
  useEffect(() => {
    setRingReady(false);
    if (!v) return;
    const id = requestAnimationFrame(() => requestAnimationFrame(() => setRingReady(true)));
    return () => cancelAnimationFrame(id);
  }, [v]);

  useEffect(() => {
    if (!draft) return;
    setV(null);
    api.post("/api/verdict", draft).then(setV).catch((e) => setError(e.message));
  }, [draft]);

  if (!state) return <Navigate to="/create" />;
  if (error) return <div className="p-4"><ErrorBox error={error} /></div>;
  if (!v) return <Loading />;

  const fixes = v.fixes.filter((f) => !handled[f.id]);
  const act = (fix, accept) => {
    api.post("/api/feedback", { kind: "fix", key: fix.id, action: accept ? "accept" : "skip" }).catch(() => {});
    setHandled((h) => ({ ...h, [fix.id]: true }));
    if (accept) {
      const next = applyPatch(draft, fix.patch);
      saveDraft(next);
      setHandled({});
      setDraft(next);
    }
  };
  const applyAll = () => {
    let next = draft;
    for (const f of fixes) {
      next = applyPatch(next, f.patch);
      api.post("/api/feedback", { kind: "fix", key: f.id, action: "accept" }).catch(() => {});
    }
    saveDraft(next);
    setHandled({});
    setDraft(next);
  };
  const postAnyway = async () => {
    await api.post("/api/plan", {
      title: draft.caption.split("\n")[0].slice(0, 80), media_type: draft.media_type, day: draft.day, hour: draft.hour,
      content_type: v.content_type, why: `Verdict score ${v.score}`, key: `${v.content_type}:${draft.media_type}`,
    }).catch(() => {});
    setToast("Added to your plan");
    setTimeout(() => navigate("/plan"), 900);
  };

  const ring = 2 * Math.PI * 38;
  const shown = ringReady ? v.score : 0;
  return (
    <Screen title="Post verdict" back>
      <div className="card glow aurora p-4 flex items-center gap-4">
        <svg width="96" height="96" viewBox="0 0 96 96" className="shrink-0" role="img" aria-label={`Score ${v.score} of 100`}>
          <defs>
            <linearGradient id="g" x1="0" x2="1">
              <stop offset="0" stopColor="#dd2a7b" />
              <stop offset="1" stopColor="#8134af" />
            </linearGradient>
          </defs>
          <circle cx="48" cy="48" r="38" fill="none" stroke="rgba(255,255,255,0.08)" strokeWidth="10" />
          <circle cx="48" cy="48" r="38" fill="none" stroke="url(#g)" strokeWidth="10" strokeLinecap="round"
            strokeDasharray={`${(shown / 100) * ring} ${ring}`} transform="rotate(-90 48 48)"
            style={{ transition: "stroke-dasharray 1.1s cubic-bezier(0.2, 0.8, 0.2, 1)" }} />
          <text x="48" y="56" textAnchor="middle" className="fill-ink" fontSize="24" fontWeight="700" style={{ fontFamily: "var(--font-display)" }}><CountUp value={v.score} /></text>
        </svg>
        <div className="space-y-1">
          <div className="font-semibold">{v.label}</div>
          <div className="text-xs text-ink-2">{v.compared_with}</div>
          <Conf level={v.confidence} suffix=" confidence" />
        </div>
      </div>

      <div className="card p-4 text-sm space-y-3">
        <div>
          <div className="font-semibold mb-1">What is working</div>
          {v.working.length ? v.working.map((w) => <div key={w}>+ {w}</div>) : <div className="text-ink-3">Nothing stands out yet</div>}
        </div>
        <div>
          <div className="font-semibold mb-1">What is holding it back</div>
          {v.holding.length ? v.holding.map((w) => <div key={w}>- {w}</div>) : <div className="text-ink-3">Nothing. Looks good.</div>}
        </div>
      </div>

      {fixes.length > 0 && (
        <div className="card p-4 space-y-4">
          <div className="font-semibold">Fix before posting</div>
          {fixes.map((f) => (
            <div key={f.id} className="rise">
              <div className="text-sm">{f.title}</div>
              <div className="text-xs text-ink-3 mb-2">{f.detail}</div>
              <div className="flex gap-2">
                <button className="grad-btn" onClick={() => act(f, true)}>Apply</button>
                <button className="btn-ghost" onClick={() => act(f, false)}>Skip</button>
              </div>
            </div>
          ))}
        </div>
      )}

      <div className="card p-4 text-sm space-y-1">
        <div className="text-xs text-ink-3 mb-2">Predicted for this post</div>
        {Object.entries(v.predicted).map(([m, p]) => (
          <div key={m} className="flex justify-between">
            <span className="capitalize">{m}</span>
            <span className="tabular-nums">~{fmtNum(p.value)} <span className="text-ink-3">({p.ratio.toFixed(2)}x usual)</span></span>
          </div>
        ))}
        <div className="text-xs text-ink-3 pt-2">
          {DAYS[draft.day]}, {draft.hour % 12 || 12} {draft.hour < 12 ? "am" : "pm"} · detected type: {v.content_label}
        </div>
      </div>

      <div className="card p-4 space-y-3">
        <p className="text-xs text-ink-3">Based on your own past posts. It shows likelihood, not a guarantee.</p>
        <div className="flex gap-2">
          {fixes.length > 0 && <button className="grad-btn" onClick={applyAll}>Apply all</button>}
          <button className="btn-ghost" onClick={postAnyway}>{fixes.length ? "Post anyway" : "Add to plan"}</button>
        </div>
      </div>
      <details className="card p-4 text-sm">
        <summary className="cursor-pointer text-ink-2">Final caption</summary>
        <p className="whitespace-pre-wrap mt-2">{draft.caption}</p>
      </details>
      {toast && <div className="toast fixed bottom-20 left-1/2 -translate-x-1/2 inverse text-sm px-4 py-2 rounded-full shadow-lg">{toast}</div>}
    </Screen>
  );
}

function saveDraft(d) {
  try {
    const s = JSON.parse(sessionStorage.getItem("signl-draft") || "{}");
    sessionStorage.setItem("signl-draft", JSON.stringify({ ...s, caption: d.caption, when: { day: d.day, hour: d.hour } }));
  } catch {
    /* ignore */
  }
}
