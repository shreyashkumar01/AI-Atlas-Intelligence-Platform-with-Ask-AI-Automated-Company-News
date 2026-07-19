# Deployment & Requirements-Verification Guide

**Read this first:** I (the assistant) have no network access from where I'm
working and can't create accounts on GitHub/Render/Vercel or deploy anything
on your behalf — so I can't hand you a live link myself. What's below is a
complete, accurate, step-by-step path to get one yourself, plus a
requirement-by-requirement test plan to run against it once it's live.

**Once you have a deployed URL, paste it to me** — I *can* fetch public URLs
and call a live API, so I can actually verify `/health`, `/docs`,
`/companies`, etc. respond correctly, rather than you having to trust my
guesses about whether the deploy worked.

---

## Part A — Confirm it runs locally first

Don't attempt deployment before this passes — a bug that's confusing on
`localhost` becomes much more confusing to debug on a hosting platform's logs.

```bash
make setup
make ingest
make backend     # terminal 1
make frontend    # terminal 2
```

Open `http://localhost:5173`, click through Directory → a profile → its
Newsletter tab, ask Ask AI a question, log into `/admin`. If anything here
doesn't work, fix it before moving to Part B — see the testing checklist in
Part G, which applies equally to local and deployed.

---

## Part B — Push to GitHub

Hosting platforms deploy from a Git repo, not a zip file.

```bash
cd ai-atlas
git init                       # if not already a repo
git add .
git commit -m "AI Atlas: initial deployable version"
```

Create an empty repository on GitHub (github.com → New repository — don't
initialize it with a README, so you don't get a merge conflict), then:

```bash
git remote add origin https://github.com/<your-username>/ai-atlas.git
git branch -M main
git push -u origin main
```

**Double-check `.env` is NOT in this push** — `.gitignore` already excludes
it, but confirm with `git status` before pushing. Never commit real API keys.

---

## Part C — Deploy the backend (Render)

Render is a reasonable default here: free tier, deploys straight from a
GitHub repo, no Dockerfile required, supports Python natively.

**One structural thing to decide first — SQLite vs. Postgres:**
Render's free web services have an *ephemeral filesystem* — anything
written to disk (including a local SQLite file) is wiped on every redeploy,
restart, or sleep/wake cycle. For a genuinely persistent deployed instance,
switch `DATABASE_URL` to a Postgres database instead (Render offers a free
Postgres instance). **This requires zero code changes** — the whole system
already reads `DATABASE_URL` from settings, and `kb_chunks.embedding` is
stored as a plain `LargeBinary` column (packed float32 bytes), not a
Postgres-specific vector type, so no `pgvector` extension is needed either.
You only need to uncomment `psycopg[binary]` in `requirements.txt`.

If you're fine with data resetting on every redeploy (e.g. you're OK
re-running `make ingest` after each deploy, or you're just demoing), SQLite
is simpler and you can skip the Postgres steps below.

### C1. Create the Postgres database (recommended)

1. Render dashboard → **New** → **PostgreSQL**.
2. Give it a name, choose the free tier, create it.
3. Copy the **Internal Database URL** it gives you (starts with `postgresql://`).
4. In `requirements.txt`, uncomment:
   ```
   psycopg[binary]>=3.1
   ```
5. Change the URL's scheme from `postgresql://` to `postgresql+psycopg://`
   when you set it as `DATABASE_URL` below (SQLAlchemy needs the driver name
   in the scheme).

### C2. Create the web service

1. Render dashboard → **New** → **Web Service** → connect your GitHub repo.
2. **Root Directory:** leave as the repo root (default).
3. **Build Command:**
   ```
   pip install -r requirements.txt
   ```
4. **Start Command:**
   ```
   cd backend && uvicorn app.main:app --host 0.0.0.0 --port $PORT
   ```
   (Render injects `$PORT`; don't hardcode 8000 here.)
5. **Instance type:** Free, to start.

### C3. Set environment variables

In the web service's **Environment** tab, add:

| Key | Value |
|---|---|
| `DATABASE_URL` | the Postgres URL from C1 (with `+psycopg`), or leave unset to fall back to SQLite |
| `ANTHROPIC_API_KEY` | your real key, for a live Ask AI / discovery demo |
| `LLM_MODEL` | `claude-sonnet-4-5` (or check docs.claude.com for the current recommended string) |
| `NEWS_PROVIDER` | `gnews` |
| `NEWS_API_KEY` | your GNews key |
| `WEB_SEARCH_PROVIDER` | `tavily` |
| `WEB_SEARCH_API_KEY` | your Tavily key |
| `ADMIN_PASSWORD` | a real password — **not** `changeme`, this will be a public URL |

Leave any of the API keys blank if you want that piece to stay in mock mode.

### C4. Deploy, then run ingestion once

Click **Create Web Service**. Once the first deploy finishes, open the
**Shell** tab (Render gives you a shell into the running instance) and run:

```bash
cd backend
python -m scripts.ingest_dataset
python -m scripts.build_index
```

This is a one-time step per fresh database — if you're on Postgres, it
persists after this; if you're on SQLite, you'll need to re-run it after
every redeploy (see the note in C1).

### C5. Tighten CORS (do this before sharing the link)

`backend/app/main.py` currently allows `allow_origins=["*"]` for local dev
convenience. Before publishing the link, edit it to your actual frontend
domain once you have it from Part D:

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://your-frontend.vercel.app"],
    allow_methods=["*"],
    allow_headers=["*"],
)
```
Commit and push — Render auto-redeploys on push to `main`.

### C6. A note on the free tier and the news scheduler

Render's free web services sleep after ~15 minutes of no traffic, and the
in-process APScheduler daily job only fires while the process is awake. Two
honest options:
- **Accept it for a demo**: the on-demand "Refresh news now" button still
  works any time the service is awake (including right after someone wakes
  it by visiting), so this doesn't block your recorded demo.
- **Keep it awake for a real deployment**: point a free external cron (e.g.
  cron-job.org, or a scheduled GitHub Actions workflow) at
  `GET https://your-backend.onrender.com/health` every 10 minutes. This
  both prevents sleep and, incidentally, is a legitimate way to also
  periodically hit `POST /companies/{slug}/news/refresh` for a specific
  company if you want the schedule to actually fire unattended.

---

## Part D — Deploy the frontend (Vercel)

1. `vercel.com` → **Add New... → Project** → import the same GitHub repo.
2. **Root Directory:** set to `frontend` (Vercel auto-detects Vite once you do).
3. **Build Command:** `npm run build` (Vercel's Vite preset sets this automatically).
4. **Output Directory:** `dist` (also auto-detected).
5. **Environment Variables:** add `VITE_API_URL` = your Render backend URL
   from Part C (e.g. `https://ai-atlas-backend.onrender.com`).
6. Deploy. Vercel gives you a URL like `https://ai-atlas.vercel.app`.
7. Go back to Part C5 and put this exact URL into the backend's CORS
   `allow_origins` list, then push.

---

## Part E — Smoke-test the live deployment yourself, first

Before sending me the link, confirm the basics work in a real browser:
- Directory loads and shows companies.
- A profile page opens, tabs switch, Newsletter tab shows either real
  articles or the honest empty state (not an error).
- Ask AI answers a question with a citation.
- `/admin` login works with your real `ADMIN_PASSWORD`.

Then send me the two URLs (frontend + backend) and I'll run Part G below
against the live backend directly.

---

## Part F — What I can verify once you share the link

I can `web_fetch` public URLs, so once it's live I can directly check:
- `GET /health` responds
- `GET /docs` (FastAPI's interactive docs) loads
- `GET /companies` returns real data
- `GET /companies/{slug}` and `/companies/{slug}/problems` for a specific company
- `POST /ask` with a real question (I can send a real request and read the
  JSON response, including checking whether citations are present)

I can't click through the React frontend myself (no browser here) or log
into `/admin` on your behalf (that's a `POST` with your password — up to
you to run, though I can tell you exactly what to check for in the response).

---

## Part G — Section-by-section requirement verification

Run each of these against the **deployed** URL (or locally first, same
checks apply either way). This maps directly to the brief's Section 3 and
its evaluation criteria — treat it as your own pre-submission audit.

### 3.1 Company Directory & Profile Pages
- [ ] `GET /companies?segment=Packaging` returns only matching companies
- [ ] `GET /companies?type=Vendor` filters correctly
- [ ] `GET /companies/{slug}` returns all structured fields (AI category,
      segment tags, use cases, customers, funding, revenue, maturity,
      deployment evidence, website)
- [ ] Frontend: Directory → click a card → profile opens with three tabs
      (Overview, Problems Solved, Newsletter)
- [ ] An Ask AI citation for a company click-throughs to that exact profile

### 3.2 Newsletter Tab
- [ ] A well-known/real vendor's Newsletter tab shows real articles with
      headline, source, date, and a working link to the original article
- [ ] An obscure/small company shows "No recent news found" — **not** empty
      because of an error, and not filled with irrelevant articles
- [ ] "Refresh news now" button triggers `POST /companies/{slug}/news/refresh`
      and updates the list without a page reload
- [ ] Manually search a known name-collision case (a common surname that's
      also a company name) and confirm irrelevant hits are filtered out, not
      just coincidentally absent
- [ ] Re-run the same company's refresh twice — confirm no duplicate articles

### 3.3 AI Knowledge Base
- [ ] Run `python -m scripts.eval_harness` — all/most of the ~11 ground-truth
      questions pass
- [ ] Edit one company's field via `PUT /admin/companies/{id}`, then
      immediately ask Ask AI about that field — new value is reflected with
      **no server restart**
- [ ] Approve a discovery candidate (3.5), then immediately ask Ask AI about
      it — it's answerable with no restart

### 3.4 Ask AI
- [ ] Ask an in-dataset question (e.g. a specific vendor's maturity score) —
      answer matches the CSV exactly, with an inline `[S#]` citation
- [ ] Ask a clearly out-of-dataset question (e.g. "what's this company's
      CEO's phone number") — response is the exact refusal string, not a
      guess
- [ ] Click a citation — company citations navigate to the profile, news
      citations open the original article in a new tab

### 3.5 Admin Discovery & Data Management
- [ ] Log into `/admin` with the real password
- [ ] Run discovery for a sector/country combo — candidates appear with
      evidence links and a visible confidence score/bar
- [ ] Click an evidence link — it's a real, live URL
- [ ] A deliberately bad case (if using mock mode temporarily to check
      the gate) — a zero-evidence or unresolvable-website candidate is
      rejected before it ever reaches the review list
- [ ] Approve one candidate — it appears in the Directory immediately, no
      restart
- [ ] Reject one candidate — confirm it does **not** appear in the Directory
- [ ] Manually add a company via the form — appears in Directory + answerable
      in Ask AI immediately
- [ ] Edit an existing company via the admin table — Ask AI reflects the
      change immediately

### 3.6 Watchlist & Alerts (optional — brief says this can be skipped)
- [ ] If not implemented: confirm this was a deliberate, documented scope
      cut (see `docs/architecture.md`), not an oversight

### Cross-cutting checks (Data Engineering / Code Quality / Backend Engineering)
- [ ] `python -m scripts.ingest_dataset` run twice in a row → row counts
      unchanged (idempotency)
- [ ] A genuinely fresh clone + `make setup && make ingest && make backend`
      works without hunting for a missing step
- [ ] `GET /companies/does-not-exist` returns 404, not a 500
- [ ] Malformed `POST /ask` body returns 422, not a crash

---

## Part H — After you've deployed

Send me:
1. The frontend URL
2. The backend URL
3. Whether you're running mock or real providers (so I know what to expect
   from Ask AI / discovery responses when I test them)

I'll fetch the backend directly and report back exactly what passed/failed
against the checklist above, the same way I'd want a reviewer to check my
own work rather than take my word for it.
