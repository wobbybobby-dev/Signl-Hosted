import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, DAYS, fmtLift } from "../api";
import { Conf, ErrorBox, Loading, Screen, Why, useApi } from "../components/ui";

const hourLabel = (h) => (h == null ? "Any time" : `${h % 12 || 12} ${h < 12 ? "am" : "pm"}`);
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const parse = (s) => {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
};
const weekday = (d) => (d.getDay() + 6) % 7; // Mon = 0, like the backend
const liftTone = (x) => (x >= 1.2 ? "bg-good-soft text-good" : x <= 0.8 ? "bg-bad-soft text-bad" : "bg-surface text-ink-2");

export default function Plan() {
  const next = useApi("/api/plan/next");
  const [month, setMonth] = useState(() => iso(new Date()).slice(0, 7));
  const cal = useApi(`/api/plan/calendar?month=${month}`, [month]);
  const [gone, setGone] = useState({});
  const [picked, setPicked] = useState(null);

  const add = async (p) => {
    await api.post("/api/plan", p);
    setGone((g) => ({ ...g, [p.key]: "added" }));
    cal.reload();
  };
  const skip = async (p) => {
    await api.post("/api/feedback", { kind: "plan", key: p.key, action: "skip" });
    setGone((g) => ({ ...g, [p.key]: "skipped" }));
  };
  const refresh = () => {
    setGone({});
    next.reload();
  };

  if (next.loading && !next.data) return <Loading />;
  if (next.error) return <div className="p-4"><ErrorBox error={next.error} /></div>;
  const items = next.data.filter((p) => !gone[p.key]);

  return (
    <Screen title="Plan" layout="custom" right={<button className="text-xs text-accent font-medium" onClick={refresh}>New ideas</button>}>
      <div className="grid grid-cols-[minmax(0,1fr)] lg:grid-cols-3 gap-4 lg:gap-6 items-start">
        <div className="lg:col-span-2 space-y-4 min-w-0">
          <Calendar month={month} setMonth={setMonth} cal={cal} picked={picked} setPicked={setPicked} />
          {picked && cal.data && <DayPanel key={picked} date={picked} cal={cal} onClose={() => setPicked(null)} />}
        </div>

        <div className="space-y-3 min-w-0">
          <h2 className="font-semibold">Next post ideas</h2>
          {items.map((p) => (
            <div key={p.key} className="card card-hover p-4 space-y-2">
              <div className="flex items-center justify-between">
                <span className="chip bg-warn-soft text-warn">{p.format}</span>
                <span className="text-xs text-ink-2">{p.when}</span>
              </div>
              <div className="font-semibold">{p.title}</div>
              <Why>{p.why}</Why>
              <div className="flex items-center gap-2 pt-1">
                <button className="grad-btn" onClick={() => add(p)}>Add to calendar</button>
                <button className="btn-ghost" onClick={() => skip(p)}>Skip</button>
                <span className="ml-auto"><Conf level={p.confidence} /></span>
              </div>
            </div>
          ))}
          {items.length === 0 && (
            <div className="card p-4 text-sm text-ink-2">That's all for now. Tap New ideas for more. Skipped ideas rank lower next time.</div>
          )}
          <p className="text-xs text-ink-3 px-1">Ideas come from what has worked on your account. Adding one puts it on its next best day in the calendar.</p>
        </div>
      </div>
    </Screen>
  );
}

function Calendar({ month, setMonth, cal, picked, setPicked }) {
  const [y, m] = month.split("-").map(Number);
  const shift = (n) => {
    const d = new Date(y, m - 1 + n, 1);
    setMonth(iso(d).slice(0, 7));
  };
  const data = cal.data;
  const today = data?.today || iso(new Date());
  const bestDays = new Set((data?.best_days || []).map((b) => b.day));

  const byDate = useMemo(() => {
    const out = {};
    for (const p of data?.posted || []) (out[p.date] ||= { posted: [], planned: [] }).posted.push(p);
    for (const p of data?.planned || []) (out[p.date] ||= { posted: [], planned: [] }).planned.push(p);
    return out;
  }, [data]);

  const first = new Date(y, m - 1, 1);
  const cells = [];
  for (let i = 0; i < weekday(first); i++) cells.push(null);
  for (let d = 1; d <= new Date(y, m, 0).getDate(); d++) cells.push(new Date(y, m - 1, d));
  while (cells.length % 7) cells.push(null);

  const move = async (e, date) => {
    e.preventDefault();
    const id = e.dataTransfer.getData("plan-id");
    if (!id) return;
    await api.patch(`/api/plan/${id}`, { date });
    cal.reload();
  };

  return (
    <div className="card p-4 lg:p-5">
      <div className="flex items-center justify-between mb-3">
        <button className="btn-ghost px-3" onClick={() => shift(-1)} aria-label="Previous month">‹</button>
        <h2 className="font-semibold text-lg">{MONTHS[m - 1]} {y}</h2>
        <button className="btn-ghost px-3" onClick={() => shift(1)} aria-label="Next month">›</button>
      </div>
      <div className="grid grid-cols-7 gap-1 lg:gap-1.5 text-center text-xs mb-1">
        {DAYS.map((d, i) => (
          <div key={d} className={`py-1 ${bestDays.has(i) ? "text-accent font-semibold" : "text-ink-3"}`}>{d}</div>
        ))}
      </div>
      <div className="grid grid-cols-7 gap-1 lg:gap-1.5">
        {cells.map((d, i) => {
          if (!d) return <div key={i} />;
          const key = iso(d);
          const day = byDate[key] || { posted: [], planned: [] };
          const best = bestDays.has(weekday(d));
          const isToday = key === today;
          const sel = key === picked;
          const all = [...day.planned.map((p) => ({ ...p, kind: "plan" })), ...day.posted.map((p) => ({ ...p, kind: "post" }))];
          return (
            <button key={key} onClick={() => setPicked(sel ? null : key)}
              onDragOver={(e) => key >= today && e.preventDefault()} onDrop={(e) => move(e, key)}
              className={`relative flex flex-col justify-start text-left rounded-xl p-1.5 lg:p-2 min-h-[52px] lg:min-h-[92px] border transition-colors
                ${sel ? "border-accent bg-accent-soft" : best ? "border-white/10 bg-white/[0.04]" : "border-white/5 hover:border-white/15"}
                ${key < today ? "opacity-70" : ""}`}>
              <div className={`text-xs tabular-nums w-6 h-6 flex items-center justify-center rounded-full ${isToday ? "grad text-white font-semibold" : "text-ink-2"}`}>
                {d.getDate()}
              </div>
              {/* phones: dots; laptops: labelled pills */}
              <div className="flex gap-0.5 mt-1 lg:hidden flex-wrap">
                {all.slice(0, 4).map((x, j) => (
                  <span key={j} className={`w-1.5 h-1.5 rounded-full ${x.kind === "plan" ? "bg-accent" : x.lift >= 1.2 ? "bg-good" : x.lift <= 0.8 ? "bg-bad" : "bg-ink-3"}`} />
                ))}
              </div>
              <div className="hidden lg:flex flex-col gap-1 mt-1">
                {all.slice(0, 2).map((x) =>
                  x.kind === "plan" ? (
                    <span key={`p${x.id}`} draggable onDragStart={(e) => e.dataTransfer.setData("plan-id", x.id)}
                      className="chip bg-accent-soft text-accent truncate cursor-grab text-[11px] px-1.5 py-0.5" title={`${x.title}, ${hourLabel(x.hour)} (drag to move)`}>
                      {x.hour != null && `${hourLabel(x.hour)} · `}{x.title}
                    </span>
                  ) : (
                    <span key={`s${x.post_id}`} className={`chip truncate text-[11px] px-1.5 py-0.5 ${liftTone(x.lift)}`} title={x.title}>
                      {fmtLift(x.lift)} {x.title}
                    </span>
                  ),
                )}
                {all.length > 2 && <span className="text-[11px] text-ink-3">+{all.length - 2} more</span>}
              </div>
            </button>
          );
        })}
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 mt-3 text-xs text-ink-3">
        <span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-accent" />Planned</span>
        <span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-good" />Posted, did well</span>
        <span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-bad" />Posted, below usual</span>
        {data?.best_days?.length > 0 && <span><b className="text-accent font-semibold">Highlighted days</b> are your best: {data.best_days.map((b) => b.label).join(", ")}</span>}
      </div>
      {cal.error && <ErrorBox error={cal.error} />}
    </div>
  );
}

function DayPanel({ date, cal, onClose }) {
  const d = parse(date);
  const data = cal.data;
  const best = data.best_days.find((b) => b.day === weekday(d));
  const posted = data.posted.filter((p) => p.date === date);
  const planned = data.planned.filter((p) => p.date === date);
  const past = date < data.today;
  const [title, setTitle] = useState("");
  const [hour, setHour] = useState(best ? best.hour + 1 : 18);
  const [err, setErr] = useState(null);

  const add = async () => {
    setErr(null);
    try {
      await api.post("/api/plan", { title, date, hour: Number(hour) });
      setTitle("");
      cal.reload();
    } catch (e) {
      setErr(e.message);
    }
  };
  const remove = async (id) => {
    await api.del(`/api/plan/${id}`);
    cal.reload();
  };

  return (
    <div className="card p-4 lg:p-5 space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="font-semibold">{d.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}</h3>
        <button className="text-xs text-ink-3 hover:text-ink" onClick={onClose}>Close</button>
      </div>
      {best && <Why>{DAYS[best.day]} is one of your best days. Your strongest slot: {best.label}.</Why>}

      {posted.map((p) => (
        <Link key={p.post_id} to={`/post/${p.post_id}`} className="flex items-center justify-between gap-3 text-sm hover:text-accent">
          <span className="truncate">Posted {hourLabel(p.hour)}: {p.title}</span>
          <span className={`chip shrink-0 ${liftTone(p.lift)}`}>{fmtLift(p.lift)}</span>
        </Link>
      ))}
      {planned.map((p) => (
        <div key={p.id} className="flex items-center justify-between gap-3 text-sm">
          <span className="truncate"><span className="text-accent font-medium">{hourLabel(p.hour)}</span> · {p.title}</span>
          <button className="text-xs text-ink-3 underline shrink-0" onClick={() => remove(p.id)}>Remove</button>
        </div>
      ))}
      {!posted.length && !planned.length && <p className="text-sm text-ink-3">Nothing on this day yet.</p>}

      {!past && (
        <div className="flex flex-col sm:flex-row gap-2 pt-1">
          <input className="input flex-1" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="What will you post?"
            onKeyDown={(e) => e.key === "Enter" && title.trim() && add()} />
          <select className="input sm:w-32" value={hour} onChange={(e) => setHour(e.target.value)}>
            {Array.from({ length: 18 }, (_, i) => i + 6).map((h) => <option key={h} value={h}>{hourLabel(h)}</option>)}
          </select>
          <button className="grad-btn" disabled={!title.trim()} onClick={add}>Add to this day</button>
        </div>
      )}
      <ErrorBox error={err} />
    </div>
  );
}
