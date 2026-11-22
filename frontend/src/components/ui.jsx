import { useEffect, useRef, useState } from "react";
import { api } from "../api";

export function useApi(url, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const load = () => {
    setState((s) => ({ ...s, loading: true }));
    api
      .get(url)
      .then((data) => setState({ data, error: null, loading: false }))
      .catch((e) => setState({ data: null, error: e.message, loading: false }));
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(load, [url, ...deps]);
  return { ...state, reload: load };
}

export function PageHeader({ title, subtitle, action }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4 mb-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="text-sm text-ink-2 mt-1 max-w-2xl">{subtitle}</p>}
      </div>
      {action}
    </div>
  );
}

export function Card({ title, subtitle, children, className = "", right }) {
  return (
    <section className={`card p-5 ${className}`}>
      {(title || right) && (
        <div className="flex items-start justify-between gap-3 mb-4">
          <div>
            {title && <h2 className="text-sm font-semibold">{title}</h2>}
            {subtitle && <p className="text-xs text-ink-3 mt-0.5">{subtitle}</p>}
          </div>
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

export function Stat({ label, value, hint }) {
  return (
    <div className="card p-4">
      <div className="text-xs text-ink-3">{label}</div>
      <div className="text-2xl font-semibold mt-1 tabular-nums">{typeof value === "number" ? <CountUp value={value} /> : value}</div>
      {hint && <div className="text-xs text-ink-2 mt-1">{hint}</div>}
    </div>
  );
}

export function Loading() {
  return (
    <div className="px-4 pt-6 space-y-3" aria-busy="true" aria-label="Loading">
      <div className="skeleton h-7 w-40" />
      <div className="skeleton h-28 w-full" />
      <div className="grid grid-cols-2 gap-3">
        <div className="skeleton h-20" />
        <div className="skeleton h-20" />
      </div>
      <div className="skeleton h-36 w-full" />
      <div className="skeleton h-24 w-full" />
    </div>
  );
}

/** Animates a number from 0 (or its last value) up to `value`. */
export function useCountUp(value, duration = 900) {
  const [shown, setShown] = useState(0);
  const from = useRef(0);
  useEffect(() => {
    const target = Number(value) || 0;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduce) {
      setShown(target);
      from.current = target;
      return;
    }
    const start = performance.now();
    const a = from.current;
    let raf;
    const tick = (t) => {
      const p = Math.min(1, (t - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      setShown(a + (target - a) * eased);
      if (p < 1) raf = requestAnimationFrame(tick);
      else from.current = target;
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, duration]);
  return shown;
}

export function CountUp({ value, format = (n) => Math.round(n).toLocaleString() }) {
  const n = useCountUp(value);
  return <>{format(n)}</>;
}

export function ErrorBox({ error }) {
  if (!error) return null;
  return <div className="rounded-lg bg-bad-soft text-bad text-sm px-4 py-3">{error}</div>;
}

const VERDICT = {
  boost: ["bg-good-soft text-good", "Working"],
  drop: ["bg-bad-soft text-bad", "Underperforming"],
  neutral: ["bg-surface text-ink-2 border border-line", "Average"],
  generic: ["bg-warn-soft text-warn", "Generic"],
  new: ["bg-accent-soft text-accent", "New"],
};

export function Verdict({ v }) {
  const [cls, label] = VERDICT[v] || VERDICT.neutral;
  return <span className={`chip ${cls}`}>{label}</span>;
}

export function ConfidenceBar({ value, status }) {
  const pct = Math.round(value * 100);
  return (
    <div>
      <div className="flex justify-between text-xs text-ink-2 mb-1">
        <span>{status === "cold_start" ? "Still learning your account" : "Personalised to your account"}</span>
        <span className="tabular-nums">{pct}% your data</span>
      </div>
      <div className="h-1.5 rounded-full bg-line overflow-hidden">
        <div className="h-full grad rounded-full bar-grow" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export function Logo() {
  return (
    <div className="flex items-center gap-2">
      <div className="w-7 h-7 rounded-lg grad flex items-center justify-center pop">
        <div className="w-2.5 h-2.5 rounded-full bg-white" />
      </div>
      <span className="font-semibold tracking-tight text-lg">signl</span>
    </div>
  );
}


const CONF = {
  High: "bg-good-soft text-good",
  Medium: "bg-warn-soft text-warn",
  Low: "bg-surface text-ink-2 border border-line",
};

export function Conf({ level, suffix = "" }) {
  if (!level) return null;
  return <span className={`chip ${CONF[level] || CONF.Low}`}>{level}{suffix}</span>;
}

/** Profile photo (served by our backend, so it never expires) with the turning Instagram ring; initial as fallback. */
export function Avatar({ user, size = 64, ring = false }) {
  const [broken, setBroken] = useState(false);
  const name = user?.display_name || user?.username || "?";
  const inner = user?.avatar && !broken ? (
    <img src={user.avatar} alt="" referrerPolicy="no-referrer" onError={() => setBroken(true)} className="w-full h-full rounded-full object-cover bg-panel" />
  ) : (
    <div className="w-full h-full rounded-full bg-panel flex items-center justify-center font-display font-bold text-accent"
      style={{ fontSize: size * 0.38 }}>{name[0].toUpperCase()}</div>
  );
  return (
    <div className={`rounded-full shrink-0 ${ring ? "p-[3px] ring-spin" : ""}`} style={{ width: size, height: size }}>
      {ring ? <div className="w-full h-full rounded-full p-[2px] bg-[#140b1f]">{inner}</div> : inner}
    </div>
  );
}

/**
 * A screen. layout: "stack" (one column), "columns" (masonry on wide screens, default), "custom" (page lays itself out).
 */
export function Screen({ title, back, right, children, layout = "columns" }) {
  const body = {
    stack: "space-y-3 lg:max-w-3xl",
    columns: "space-y-3 lg:space-y-0 lg:columns-2 lg:gap-5 [&>*]:break-inside-avoid lg:[&>*]:mb-5",
    custom: "",
  }[layout];
  return (
    <div className="px-4 lg:px-10 pt-5 lg:pt-8 pb-28 lg:pb-12">
      <div className="flex items-center justify-between gap-3 mb-4 lg:mb-6">
        <div className="flex items-center gap-2 min-w-0">
          {back && (
            <button onClick={() => window.history.back()} className="text-ink-2 text-xl leading-none pr-1" aria-label="Back">
              ←
            </button>
          )}
          <h1 className="text-xl lg:text-3xl font-semibold tracking-tight truncate">{title}</h1>
        </div>
        {right}
      </div>
      <div className={`${body} stagger`}>{children}</div>
    </div>
  );
}

export function Why({ children }) {
  return (
    <div className="why">
      <b className="text-ink">Why?</b> {children}
    </div>
  );
}

export function GradBar({ value, muted }) {
  return (
    <div className="h-2 rounded-full bg-line overflow-hidden">
      <div className={`h-full rounded-full bar-grow ${muted ? "bg-ink-3" : "grad"}`} style={{ width: `${Math.max(2, Math.min(100, value))}%` }} />
    </div>
  );
}
