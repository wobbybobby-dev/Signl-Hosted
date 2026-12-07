import { useState } from "react";
import { DAYS, fmtLift } from "../api";

// sequential ramp, dark plum (worse) -> Instagram orange (better)
const RAMP = ["#2a1d3d", "#3b2152", "#552466", "#702673", "#8c2876", "#a82c74", "#c4356c", "#db4562", "#ec5f55", "#f57d47", "#f9a03f"];

export default function Heatmap({ grid, top = [] }) {
  const [hover, setHover] = useState(null);
  if (!grid?.length) return null;
  const scores = grid.map((c) => c.score);
  const min = Math.min(...scores);
  const max = Math.max(...scores);
  const color = (s) => RAMP[Math.round(((s - min) / (max - min || 1)) * (RAMP.length - 1))];
  const topKeys = new Set(top.map((t) => `${t.day}-${t.bucket}`));
  const buckets = [...new Set(grid.map((c) => c.bucket))].sort((a, b) => a - b);
  const labels = Object.fromEntries(grid.map((c) => [c.bucket, c.bucket_label]));

  return (
    <div>
      <div className="overflow-x-auto">
        <table className="border-separate" style={{ borderSpacing: 2 }}>
          <thead>
            <tr>
              <th />
              {buckets.map((b) => (
                <th key={b} className="text-[11px] font-normal text-ink-3 px-1 pb-1 whitespace-nowrap">
                  {labels[b]}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {DAYS.map((d, di) => (
              <tr key={d}>
                <td className="text-xs text-ink-2 pr-2">{d}</td>
                {buckets.map((b) => {
                  const c = grid.find((x) => x.day === di && x.bucket === b);
                  const isTop = topKeys.has(`${di}-${b}`);
                  return (
                    <td key={b} className="p-0">
                      <button
                        type="button"
                        onMouseEnter={() => setHover(c)}
                        onMouseLeave={() => setHover(null)}
                        onFocus={() => setHover(c)}
                        className="block w-12 h-8 sm:w-16 rounded-[4px] relative outline-none focus:ring-2 focus:ring-ink pop transition-transform hover:scale-110 hover:z-10"
                        style={{ background: color(c.score), animationDelay: `${(di * 8 + b) * 12}ms` }}
                        aria-label={`${d} ${c.bucket_label}: ${fmtLift(c.score)} from ${c.n} posts`}
                      >
                        {isTop && (
                          <span className="absolute inset-0 flex items-center justify-center text-[11px] font-semibold text-white">
                            ★
                          </span>
                        )}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 mt-3 text-xs text-ink-2 min-h-5">
        <div>
          {hover ? (
            <span>
              <b className="text-ink">{DAYS[hover.day]} {hover.bucket_label}</b> · {fmtLift(hover.score)} your typical post ·{" "}
              {hover.n} of your posts here
            </span>
          ) : (
            <span>★ = top 3 slots. Hover a cell for details.</span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <span>{fmtLift(min)}</span>
          <div className="flex">
            {RAMP.map((c) => (
              <span key={c} className="w-3 h-2.5" style={{ background: c }} />
            ))}
          </div>
          <span>{fmtLift(max)}</span>
        </div>
      </div>
    </div>
  );
}
