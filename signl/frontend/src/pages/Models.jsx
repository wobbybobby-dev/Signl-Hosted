import { Card, ErrorBox, Loading, Screen, useApi } from "../components/ui";

export default function Models() {
  const { data, error, loading } = useApi("/api/model");
  const track = useApi("/api/track-record");
  if (loading) return <Loading />;
  if (error) return <div className="p-4"><ErrorBox error={error} /></div>;
  const p = data.predictor;

  return (
    <Screen title="How the models work" back>
      <Card title="1. Performance predictor" subtitle="Gradient boosting, one model each for reach, saves and shares">
        <p className="text-sm text-ink-2">
          Predicts how far above or below <i>your</i> usual a post will land, from its format, time, caption length, hashtags,
          hooks (question, save prompt…) and content type. {p.kind === "personal" ? "Trained on your own posts." : "Trained across all creators on Signl, since your account doesn't have 40 posts yet."}
        </p>
        {p.eval && (
          <>
            <table className="w-full text-sm mt-3">
              <thead>
                <tr className="text-xs text-ink-3 text-left">
                  <th className="font-normal py-1">Metric</th>
                  <th className="font-normal py-1 text-right">Model error</th>
                  <th className="font-normal py-1 text-right">Guessing "usual"</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(p.eval).map(([m, e]) => (
                  <tr key={m} className="border-t border-line">
                    <td className="py-1.5 capitalize">{m}</td>
                    <td className={`py-1.5 text-right tabular-nums ${e.beats_baseline ? "text-good font-medium" : ""}`}>±{e.typical_error_pct}%</td>
                    <td className="py-1.5 text-right tabular-nums text-ink-2">±{e.baseline_error_pct}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="text-xs text-ink-3 mt-2">
              Tested on your newest {p.test_n} posts after training only on older ones ({p.n} posts in total). Lower is better.
            </p>
          </>
        )}
      </Card>
      {track.data?.available && (
        <Card title="Track record" subtitle="Predicted vs actual on your last 10 posts, model trained only on older posts">
          <div className="text-sm font-medium mb-2">{track.data.text}</div>
          <table className="w-full text-xs">
            <thead><tr className="text-ink-3 text-left"><th className="font-normal py-1">Post</th><th className="font-normal text-right">Predicted</th><th className="font-normal text-right">Actual</th><th></th></tr></thead>
            <tbody>
              {track.data.rows.map((r) => (
                <tr key={r.post_id} className="border-t border-line">
                  <td className="py-1.5 pr-2 truncate max-w-[150px]">{r.format}: {r.first_line}</td>
                  <td className="text-right tabular-nums">{r.predicted.toFixed(2)}x</td>
                  <td className="text-right tabular-nums">{r.actual.toFixed(2)}x</td>
                  <td className={`text-right pl-2 ${r.hit ? "text-good" : "text-bad"}`}>{r.hit ? "within" : `off ${r.off_pct}%`}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="text-xs text-ink-3 mt-2">x = compared with your usual post. "Within" = inside ±{track.data.tolerance_pct}%.</p>
        </Card>
      )}
      <Card title="2. Content-type classifier" subtitle="TF-IDF + logistic regression">
        <p className="text-sm text-ink-2">
          Labels each post (behind-the-scenes, tutorial, list, announcement, showcase, story, humour). Keyword rules label the
          captions they're sure about ({data.classifier.trained_on} so far), then a model trained on those labels classifies
          every post, including ones without the keywords. With an LLM key, the LLM labels extra captions to train on.
        </p>
      </Card>
      <Card title="3. Best times and hashtags" subtitle="Bayesian averages">
        <p className="text-sm text-ink-2">
          Each time slot and hashtag is scored as a blend of your results and a platform-wide baseline. With few posts the
          baseline dominates; as you post more, your own data takes over. That's why every card shows a confidence level.
        </p>
      </Card>
      <Card title="4. Next-post planner" subtitle="Learns from Add / Skip">
        <p className="text-sm text-ink-2">
          Ranks content type × format combinations by how they've performed for you, then picks your best open time slots.
          Ideas you skip are ranked lower next time.
        </p>
      </Card>
    </Screen>
  );
}
