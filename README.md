# Signl

An Instagram growth assistant for creators and brands. It's a responsive website: a sidebar dashboard on laptops and bottom tabs on phones. Creators get **Home, Create, Plan, Chat**; brands get **Home, Find creators, Applicants, Create, Chat**. Each suggestion shows **why** (the numbers behind it) and a **confidence level**.

It runs in **demo mode** with 12 fictional creators and 4 brands, so the whole app works without Meta approval. The main demo account is **@stagelight.sessions**, a Bhubaneswar indie band matching the screen designs.

---

## Features (renumbered, one list)

| # | Feature | Type | Where in the app |
|---|---|---|---|
| 1 | Caption suggestions in your voice | AI | Create |
| 2 | Posting-time recommendations | ML / stats | Home, Best times |
| 3 | Hashtag suggestions (proven vs untested) | Stats | Create, Hashtags |
| 4 | Content-type advice ("carousels beat Reels for you on tutorials") | ML + stats | Home insight panel |
| 5 | Post review + fixes before posting | ML | Create → Check my post |
| 6 | Personalisation scope: up to 3 categories | Design guardrail | Settings |
| 7 | Niche benchmarking vs peers | Stats | Home → You vs your niche |
| 8 | Trend-alignment scoring ("what's trending *for you*") | ML | Home → Trends for you |
| 9 | Brand-voice memory (captions + on-screen Reel text) | AI + memory | Create, What Signl remembers |
| 10 | Creator-side brand matching + Apply | ML | Home → Brands that fit you |
| 11 | Predicted vs actual + track record | ML | Post analysis, How the models work |
| 12 | Auto-portfolio from best Reels | Generated page | `/p/<username>` (public) |
| 13 | Niche-fit matchmaking for brands (not follower count) | ML | Find creators (brand accounts) |
| 14 | Self-updating memory: inspect, correct, reset | Agent | What Signl remembers |
| 15 | Follower growth forecast (naive vs Ridge trend vs LSTM, backtested) | Deep learning / time series | More → Growth forecast, Home |
| 16 | Cover scorer: CNN (ResNet-18) rates 1–4 covers, heatmap + look-alike posts | Deep learning / vision | More → Cover scorer |
| H1 | "Why this suggestion" + confidence on every suggestion | HCI | Everywhere |
| H2 | The loop made visible | HCI | Home → How Signl learns |

**The loop (the actual novelty):** suggest (1–5, 8) → publish → measure vs prediction (11) → update memory (14) → better suggestions (9, 10, 12, 13). It's visible on Home and logged in the Action log.

### Ready to defend

- **Cold start / noisy data:**
  - Every estimate is a Bayesian average toward a baseline built from *your categories' peers* (feature 6), shown with a confidence level.
  - The predictor targets each account's rolling "usual", so one viral post or account growth doesn't skew it.
  - The track record shows honestly how often it's right (5/10 within ±25% on the demo band).
- **Niche-fit definition:**
  - Fit = TF-IDF cosine similarity between the brand's brief and the creator's captions, bio and categories (70%), plus category match (30%); for brand-side search, plus engagement percentile.
  - The ground truth is collected in-app: brands rate finished collabs 1–5 (`Application.outcome`), so the weights can later be learned from real outcomes.
- **Memory:**
  - *What is stored:* one row per belief, holding the plain-language text, the evidence, the source (learned / outcome / feedback / correction) and a confidence level.
  - *How corrections override:* the learner never overwrites a correction, and "Forget" keeps an item forgotten.
  - *Inspect and reset:* users can see everything on the "What Signl remembers" page, reset learned items while keeping corrections, or reset everything.

---

## Run it

You need Python 3.10+ and Node 18+.

```bash
# terminal 1: backend
cd backend
python -m venv .venv
.venv\Scripts\activate            # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-ml.txt   # PyTorch for the forecast LSTM + cover CNN (~1 GB, once)
copy .env.example .env            # Mac/Linux: cp .env.example .env
python wsgi.py                    # http://localhost:5000

# terminal 2: frontend
cd frontend
npm install
npm run dev                       # open http://localhost:5173, pick "Stagelight Sessions"
```

If you ran an older version of Signl before, **delete the `backend/instance` folder** first. The database has new tables and columns (daily follower history, profile pictures, post covers) and gets rebuilt on start.

Notes for the new features:
- The first time the cover scorer runs it downloads ResNet-18 ImageNet weights (~45 MB) into the PyTorch cache.
- The cover scorer needs a real account with **at least 20 posts that have cover images**. It learns from your account's covers (all connected accounts are pooled). Demo accounts have no images.
- The growth forecast needs **14+ days** of daily follower history. For a real account, Signl rebuilds the last 30 days from Instagram on login and adds a day every run of `python jobs.py daily`.
- Profile pictures and post covers are downloaded into `backend/media` because Instagram's image links expire.

| Command | What it does |
|---|---|
| `cd backend && python -m pytest` | 44 tests |
| `cd backend && python -m signl.ml_eval` | Model accuracy numbers for the report (saved copy: `docs/model_evaluation.txt`) |
| `cd backend && python -m analysis.post_analysis --user <username>` | All result charts + CSVs for one account (`--demo` to practise); see `docs/Signl_Post_Analysis_and_Diagrams_Guide.docx` |
| `cd backend && python seed_demo.py` | Reset demo data |
| `cd backend && python jobs.py hourly` / `daily` | Background jobs for real accounts (snapshots, sync, audience) |

---

## The 7 screens → what powers them

| # | Screen | Data | Logic / model | API |
|---|---|---|---|---|
| 1 | **Dashboard** (Home) | Profile + post insights | 30-day totals vs prior 30 days. Best time, best format and hashtag lift cards, each with "Why?" + confidence | `GET /api/home` |
| 2 | **Audience** | Instagram `follower_demographics` + `online_followers` | Age, gender, top cities, most-active window | `GET /api/audience` |
| 3 | **Create** | Your best past captions | Captions in your voice (LLM, or built-in writer). Hashtags marked proven (+x%) or untested (dashed). Best time | `POST /api/create/suggest` |
| 4 | **Post verdict** | Draft caption, format, day, time | **Performance predictor** → 0–100 score. What's working, what's holding it back, fixes with Apply / Skip / Apply all | `POST /api/verdict` |
| 5 | **Post analysis** | Post insights + hourly snapshots | Predicted (by a model trained only on *older* posts) vs actual. 24h reach curve. Followers vs non-followers. Main insight | `GET /api/posts/<id>/analysis` |
| 6 | **Next post** (Plan) | Your post history + your Add/Skip clicks | Ranks content type × format by past results and picks open best slots. Learns from Skip | `GET /api/plan/next`, `POST /api/plan`, `POST /api/feedback` |
| 7 | **Ask Signl** (Chat) | All of the above | Intent router → runs the right analysis → answer with "Based on…" + confidence (LLM rephrases if configured) | `POST /api/chat` |

Extra pages under Home → More: Best times heatmap, Hashtags, Trends, Action log, **How the models work** (live accuracy numbers), Find creators (brand accounts), Settings.

---

## The ML (what to say in the viva)

### 1. Performance predictor: the main trained model (`signl/predictor.py`)
- **Three gradient-boosted regressors** (scikit-learn), one each for reach, saves and shares.
- **Target:** `log(metric / account's usual)`, where "usual" is the median of that account's previous 15 posts. Predicting relative to each account's own normal means:
  - one model can train on every account (small accounts benefit from big ones);
  - a growing account doesn't make every new post look like a hit.
- **Features:** hour (sin/cos), day, weekend, format, caption length, first-line length, hashtag count, generic-tag count, emoji count, call-to-action, hooks (question, save prompt, share prompt, comment prompt, number hook), content type.
- **Personal vs pooled:** a personal model is used once an account has 40+ posts; otherwise a pooled model trained across all accounts.
- **Evaluation:** time-based split. Train on the oldest 80% of posts, test on the newest 20%, and compare against "always predict the account's usual". Screen 5 shows the same idea to the user, post by post.
- **Score:** 50 = your usual post; 75 ≈ 1.5× your usual.
- **Confidence:** depends on how many similar posts exist and whether the model beats the baseline.

### 2. Content-type classifier (`signl/content.py`)
- **Labels:** behind-the-scenes, tutorial, list, announcement, showcase, story, humour.
- **Method: weak supervision.** Keyword rules label the captions they're sure about. A TF-IDF (word + character n-grams) + logistic regression model is trained on those labels, then classifies every post.
- **With an LLM key:** the LLM labels captions the rules missed, and those become extra training data.
- **Hooks** (question, save prompt and so on) are detected with rules.

### 3. Bayesian shrinkage for best times and hashtags (`signl/recommender.py`)
- Each time slot and hashtag score = (your posts × your average + k × baseline) / (your posts + k).
- With few posts it leans on the platform baseline (cold start); with more posts your own data takes over.

### 4. Feedback loop (`insights.plan_candidates`)
- Every Add/Skip is stored. Skipped ideas get down-weighted: `(2 + adds) / (2 + adds + 2 × skips)`.

### 5. Follower growth forecast (`signl/forecast.py`)
- **Data:** one row per day (followers, reach) in `AccountSnapshot`. For real accounts, rebuilt from Instagram's daily "new followers" for the last 30 days, then grows by a day per daily job.
- **Three competing models:** naive (recent average change), trend (Ridge regression on time + day-of-week + posts that day), and an **LSTM** (PyTorch, 14-day window).
- **Backtest:** hide the last 7 days, train each model on the rest, pick the one with the lowest error. The winner is retrained on everything and forecasts 30 days, with a 90% band that widens with the horizon.
- The screen shows all three errors, so the choice is visible (the LSTM doesn't win just because it's deep).

### 6. Cover scorer CNN (`signl/thumbnails.py`)
- **Backbone:** ResNet-18 pretrained on ImageNet (transfer learning). Each cover → 512-number embedding.
- **Head:** ridge regression from embedding → the post's lift (`log(reach / usual)`), trained on your past covers.
- **Upload 1–4 candidate covers** → ranked by predicted lift, with a **class activation map** heatmap (which parts of the image the model reacts to) and the 3 most similar past posts with their real results.
- **Evaluation:** time-based split + pair-order accuracy (for two test posts, does it rank the better one higher? 50% = chance).

### Results on the demo data (`docs/model_evaluation.txt`)
| Model | Result |
|---|---|
| Predictor, pooled (685 posts, tested on newest 137) | reach ±29% vs ±35% baseline, saves ±39% vs ±53%, shares ±38% vs ±53% → **beats the baseline on all three** |
| Track record, @stagelight.sessions | within ±25% on 5 of the last 10 posts (model trained only on older posts) |
| Classifier | 77% overall (7 classes, chance = 14%). 98% where keyword rules fire, but only ~25% on phrasing no rule covers |
| Best-time recovery | the account's hidden best window found in its top 3 for 6 of 16 accounts |
| Growth forecast (16 accounts, last 7 days hidden) | best model beat the recent-average baseline on 11/16; winners: trend 6, LSTM 5, naive 5 (reach: LSTM wins 8/16) |
| Cover scorer | needs real covers; on the synthetic test set, 68% pair-order accuracy (chance 50%). Report your real number from the Cover scorer page |

**Be upfront about this in the viva:**
- **Classifier:** it's weak on phrasing it has never seen. That's why the LLM-labelling step exists. With real data, run it with an LLM key and report the new numbers.
- **Demo data:** these results are on generated data, so they show the method works. They are not claims about real Instagram accounts. To get real numbers, connect real accounts (below).

---

## Connecting real Instagram accounts

Uses the **Instagram API with Instagram Login**: no Facebook Page needed.

1. On developers.facebook.com, create an app (type **Business**) and add the **Instagram** product.
2. Under *API setup with Instagram login*, copy the Instagram App ID and Secret. Add the redirect URI `http://localhost:5000/api/auth/instagram/callback`.
3. Add each team member's Instagram **Creator/Business** account as a tester (App roles), and accept the invite in the Instagram app.
4. Put the ID and secret in `backend/.env` and restart. "Continue with Instagram" now works.
5. Run `python jobs.py daily` (sync + audience) and `python jobs.py hourly` (24h curve snapshots). Schedule them with Task Scheduler or cron, or use the Render cron jobs in `render.yaml`.

**What the API does and doesn't give you:**
- **Audience data** only exists for accounts with 100+ followers. Under that, the app shows a message.
- **The 24h reach curve** is built from hourly snapshots. Instagram only gives running totals, so the hourly job must run while a post is new.
- **Followers vs non-followers per post:** not stored for real accounts yet (the demo data has it). If Instagram doesn't provide this for individual posts, that card stays hidden.
- **Training data:** a model needs data. Connect as many real Creator accounts as you can (team, friends, college clubs). The pooled model and the rolling baseline make 5–10 accounts with 50+ posts each workable.

---

## Captions & chat with an LLM (optional)

Set in `backend/.env`:

```
LLM_PROVIDER=groq        # or anthropic / openai
GROQ_API_KEY=...
```

Without a key, a built-in writer handles captions and rewrites, and the chat answers from templates. Every number in a chat answer comes from Signl's own analysis; the LLM only rephrases it.

---

## Project layout

```
backend/
  wsgi.py, jobs.py, seed_demo.py
  signl/
    app.py           all API routes
    predictor.py     per-metric performance predictor (trained model)
    content.py       content-type classifier + hook detection
    insights.py      dashboard cards, verdict, post analysis, audience, next-post planner
    chat.py          Ask Signl intent router
    recommender.py   lift, best times, hashtags (Bayesian shrinkage)
    captions.py      caption writing / rewriting (LLM or built-in)
    instagram.py     OAuth, Graph API client, cache, rate limit, sync, snapshots, demographics
    matching.py      brand → creator search
    trends.py        rising hashtags
    agent.py         re-check + action log
    features.py      content advice, benchmarking, trend fit, track record, portfolio, brand matching
    memory.py        self-updating memory + brand voice (corrections always win)
    ml_eval.py       evaluation script
    seed.py          demo data with hidden patterns
  tests/
frontend/src/pages/  Home, Audience, Create, Verdict, Analysis, Plan, Chat, Models, + extras
docs/model_evaluation.txt
```

## Deploy

Push to GitHub. On Render choose **New → Blueprint**, and `render.yaml` creates the web app, a Postgres database and the two cron jobs. Put your keys in the `signl-env` environment group.

deployed link: https://signl-hosted.onrender.com
