import { api, fmtNum } from "../api";
import { Avatar, ErrorBox, Loading, Screen, useApi } from "../components/ui";

const STATUS = {
  sent: "bg-accent-soft text-accent",
  accepted: "bg-good-soft text-good",
  declined: "bg-bad-soft text-bad",
  completed: "bg-white/5 text-ink-2 border border-line",
};

export default function Applicants() {
  const { data, error, loading, reload } = useApi("/api/brand/applications");
  if (loading && !data) return <Loading />;
  if (error) return <div className="p-4"><ErrorBox error={error} /></div>;

  const update = async (id, body) => {
    await api.patch(`/api/applications/${id}`, body);
    reload();
  };
  const groups = [
    ["New", data.filter((a) => a.status === "sent")],
    ["Accepted: rate when the collab is done", data.filter((a) => a.status === "accepted")],
    ["Finished", data.filter((a) => a.status === "completed" || a.status === "declined")],
  ];

  return (
    <Screen title="Applicants" layout="stack">
      <p className="text-sm text-ink-2 px-1">
        Creators who applied to work with you, with their fit score and auto-portfolio. Your ratings of finished collabs become the
        ground truth Signl uses to improve matching.
      </p>
      {data.length === 0 && <div className="card p-5 text-sm text-ink-2">No applications yet. Creators see you under “Brands that fit you” when your brief matches their posts.</div>}
      {groups.filter(([, rows]) => rows.length).map(([title, rows]) => (
        <div key={title} className="space-y-3">
          <h2 className="font-semibold pt-2">{title}</h2>
          {rows.map((a) => (
            <div key={a.id} className="card card-hover p-4 space-y-3">
              <div className="flex items-center gap-3">
                <Avatar user={a.creator} size={44} />
                <div className="min-w-0 flex-1">
                  <a href={`/p/${a.creator.username}`} target="_blank" rel="noreferrer" className="font-semibold text-ink hover:text-accent">
                    {a.creator.display_name}
                  </a>
                  <div className="text-xs text-ink-2">@{a.creator.username} · <span className="capitalize">{a.creator.niche}</span> · {fmtNum(a.creator.followers)} followers</div>
                </div>
                <div className="text-right">
                  <div className="text-xl font-bold tabular-nums">{a.fit != null ? Math.round(a.fit) : "–"}</div>
                  <div className="text-[11px] text-ink-3">fit</div>
                </div>
              </div>
              {a.note && <p className="text-sm text-ink-2 border-l-2 border-accent pl-3">{a.note}</p>}
              <div className="flex flex-wrap items-center gap-2">
                <span className={`chip capitalize ${STATUS[a.status]}`}>{a.status}</span>
                <a href={`/p/${a.creator.username}`} target="_blank" rel="noreferrer" className="text-xs text-accent font-medium">View portfolio →</a>
                <span className="ml-auto flex gap-2">
                  {a.status === "sent" && <>
                    <button className="grad-btn py-1.5!" onClick={() => update(a.id, { status: "accepted" })}>Accept</button>
                    <button className="btn-ghost py-1.5!" onClick={() => update(a.id, { status: "declined" })}>Decline</button>
                  </>}
                  {a.status === "accepted" && [1, 2, 3, 4, 5].map((n) => (
                    <button key={n} className="btn-ghost py-1! px-2.5!" onClick={() => update(a.id, { outcome: n })} aria-label={`Rate ${n} of 5`}>{n}★</button>
                  ))}
                  {a.outcome && <span className="text-xs text-good self-center">Rated {a.outcome}/5</span>}
                </span>
              </div>
            </div>
          ))}
        </div>
      ))}
    </Screen>
  );
}
