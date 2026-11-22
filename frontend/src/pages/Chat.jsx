import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { Screen } from "../components/ui";

const START = ["Give me a strategy for next week", "Why did my last Reel get fewer saves?", "What should I post Friday?"];

/** Tiny renderer for the bot's replies: **bold**, "- " bullets, "1. " steps, paragraphs. */
function Rich({ text }) {
  const inline = (s, k) =>
    s.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
      part.startsWith("**") && part.endsWith("**") ? <b key={`${k}-${i}`} className="text-ink">{part.slice(2, -2)}</b> : part
    );
  const blocks = text.split(/\n{2,}/);
  return (
    <div className="space-y-2">
      {blocks.map((b, bi) => {
        const lines = b.split("\n").filter((l) => l.trim());
        if (lines.length && lines.every((l) => /^\s*[-•]\s+/.test(l))) {
          return <ul key={bi} className="list-disc pl-5 space-y-1">{lines.map((l, i) => <li key={i}>{inline(l.replace(/^\s*[-•]\s+/, ""), `${bi}-${i}`)}</li>)}</ul>;
        }
        if (lines.length && lines.every((l) => /^\s*\d+[.)]\s+/.test(l))) {
          return <ol key={bi} className="list-decimal pl-5 space-y-1">{lines.map((l, i) => <li key={i}>{inline(l.replace(/^\s*\d+[.)]\s+/, ""), `${bi}-${i}`)}</li>)}</ol>;
        }
        return <p key={bi} className="whitespace-pre-wrap">{inline(b, bi)}</p>;
      })}
    </div>
  );
}

export default function Chat() {
  const [msgs, setMsgs] = useState(() => {
    try {
      return JSON.parse(sessionStorage.getItem("signl-chat")) || [];
    } catch {
      return [];
    }
  });
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [chips, setChips] = useState(["Best time this week", "Rewrite my caption", "Compare to last month"]);
  const end = useRef(null);

  useEffect(() => {
    try {
      sessionStorage.setItem("signl-chat", JSON.stringify(msgs.slice(-30)));
    } catch {
      /* ignore */
    }
    end.current?.scrollIntoView({ behavior: "smooth" });
  }, [msgs]);

  const send = async (q) => {
    const question = (q ?? text).trim();
    if (!question || busy) return;
    setText("");
    setMsgs((m) => [...m, { role: "user", text: question }]);
    setBusy(true);
    try {
      const history = msgs.slice(-10).map((m) => ({ role: m.role, text: m.text }));
      const r = await api.post("/api/chat", { message: question, history });
      setMsgs((m) => [...m, { role: "bot", text: r.answer, basis: r.basis, confidence: r.confidence, llmError: r.llm_error, ai: r.intent === "ai" }]);
      if (r.suggestions) setChips(r.suggestions.filter((s) => s !== question).slice(0, 3));
    } catch (e) {
      setMsgs((m) => [...m, { role: "bot", text: e.message }]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen title="Ask Signl" layout="stack" right={msgs.length > 0 && <button className="text-xs text-ink-3" onClick={() => setMsgs([])}>Clear</button>}>
      <div className="space-y-3 min-h-[50vh]">
        {msgs.length === 0 && (
          <div className="text-sm text-ink-2 space-y-2">
            <p>Ask anything about your account: strategy, why a post did well or badly, what to post next. Answers come from your own posts.</p>
            {START.map((s) => (
              <button key={s} onClick={() => send(s)} className="block grad text-white rounded-2xl rounded-br-sm px-3.5 py-2 ml-auto text-sm rise hover:scale-[1.02] transition-transform">
                {s}
              </button>
            ))}
          </div>
        )}
        {msgs.map((m, i) =>
          m.role === "user" ? (
            <div key={i} className="bubble-right grad text-white rounded-2xl rounded-br-sm px-3.5 py-2 ml-auto max-w-[80%] w-fit text-sm shadow-sm">{m.text}</div>
          ) : (
            <div key={i} className="bubble-left card rounded-bl-sm px-3.5 py-2.5 max-w-[85%] text-sm">
              <Rich text={m.text} />
              {(m.basis || m.confidence) && (
                <p className="text-xs text-ink-3 mt-2">
                  {m.basis} {m.confidence && `${m.confidence} confidence.`}
                </p>
              )}
              {m.llmError && (
                <p className="text-xs text-warn mt-2">The AI assistant is busy right now, so this is a quick answer.</p>
              )}
            </div>
          )
        )}
        {busy && (
          <div className="bubble-left card rounded-bl-sm px-4 py-3 w-fit flex gap-1.5 items-center" aria-label="Signl is checking your posts">
            <span className="typing-dot" /><span className="typing-dot" /><span className="typing-dot" />
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          {chips.map((c) => (
            <button key={c} onClick={() => send(c)} className="btn-ghost py-1.5! px-3! rounded-full! text-xs!">{c}</button>
          ))}
        </div>
        <div ref={end} />
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
        className="sticky bottom-[53px] lg:bottom-0 -mx-4 lg:mx-0 mt-4 bg-[#170d24]/90 backdrop-blur-xl px-4 py-3 flex gap-2 border-t border-white/10 lg:border lg:rounded-2xl lg:mb-4"
      >
        <input className="input rounded-xl!" value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask about your account" />
        <button className="grad-btn" disabled={busy || !text.trim()}>Send</button>
      </form>
    </Screen>
  );
}
