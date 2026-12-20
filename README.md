# URL Rankings (Search Lab)

Paste or upload a batch of page URLs and get, for each one, the **top keyword it ranks for**, its position, monthly
search volume and how many keywords the page ranks for, with the other keywords one click away. Optionally
**verify the live rank** with a fresh Google search for each top keyword. Built on [DataForSEO](https://dataforseo.com/).

- Backend: Python FastAPI + httpx + SQLite (API cache, spend log, past checks). Your DataForSEO credentials stay on the server.
- Frontend: React + TypeScript + Vite, Search Lab theme (light / dark), same as the other Search Lab apps.

![Results (mock data)](docs/results-light.png)

## How it works

1. **Paste or upload URLs.** One per line, or a CSV / TXT (the first column that looks like URLs is used). Lines are
   cleaned and de-duplicated (`http`/`https`, `www.` and a trailing slash don't count as different pages). Up to 500
   per batch. Lines that aren't URLs are listed as **Invalid URL** and cost nothing.
2. **Labs Ranked Keywords**, one lookup per URL (`dataforseo_labs/google/ranked_keywords/live`) for the chosen market
   and language. This returns the keywords the page actually ranks for in DataForSEO's database (organic results,
   up to `RANKED_KEYWORDS_LIMIT` keywords by volume). There's no semantic matching.
3. **Pick the top keyword** by highest search volume (default), best position or most estimated traffic. Ties fall
   back to the better position, then volume.
4. **Verify live rank (optional).** One live Google search per URL (`serp/google/organic/live/advanced`, top 100,
   desktop) for its top keyword. Shows the page's live position and the change against Labs (▲ = higher today). If the
   page isn't in the top 100 and another page of the same site is, that page is named.

URLs with no keywords, invalid URLs and API errors are shown per row and don't stop the batch. Errors that would hit
every URL (bad credentials, no balance, spend cap) stop the rest of the batch and say why.

**Cost.** The estimate shows before you run ("up to", as live checks are skipped for URLs without keywords). The
whole batch must fit under the daily spending limit before it starts; set the limit in Settings (default $2, or
`DAILY_SPEND_CAP_USD`). A 500-URL batch is estimated at up to about $15, or $25 with live checks. Labs answers are cached for `CACHE_TTL_DAYS`, so
re-checking the same URLs in the same market is free; live checks are always fresh. The real cost (read from each
API answer) shows with the results and in Past checks.

**Running.** Up to `LABS_CONCURRENCY` Labs lookups (8) and `SERP_CONCURRENCY` live searches (5) run at once; rate
limits and server errors are retried with backoff. Rows fill in as they finish (the page only fetches rows that
changed), and results show 50 per page. A run can be cancelled, and carries on if you leave the page. 500 URLs
usually take a few minutes, longer with live checks.

**Resume.** Progress is saved every few seconds. If a run is cancelled, stops on an error (for example the account
runs out of credit) or is cut off because the app stopped, every finished URL is kept, and **Resume** runs only the
URLs and live checks that didn't finish, in the same entry. Finished URLs aren't called or paid for again.

**Export.** *Export CSV* gives one row per URL (every row, not just the page on screen: url, market, language, top keyword, rule, Labs position, live rank,
change, volume, est. traffic, ranked keywords, Labs snapshot month, status, note). *All keywords CSV* gives one row per
URL and keyword, every keyword fetched.

**Past checks** (clock icon on the left): every batch is saved with its full result. Open it again without any API
call, pin, rename or delete. Opening a batch also fills the form with its URLs and settings, so pressing Check runs it
fresh as a new entry.

## 1. Run with Docker (Mac or anywhere)

Needs Docker Desktop.

```bash
git clone https://github.com/seobeaker/seo-app-eh.git
cd seo-app-eh
docker compose up -d --build
```

Open http://localhost:8085, click the **gear icon** (Settings) on the left, paste your DataForSEO **API** login and
password (from https://app.dataforseo.com/api-access), press **Test connection**, then **Save**. They're saved only in
`./data/app.db` on your computer (git ignores it), and the page never receives the password back.

A `.env` file is optional: copy `.env.example` to `.env` only to change defaults (spend cap, concurrency, prices), or
to put the login there instead. A login saved in the app wins over `.env`. To try the app with sample data and no cost,
set `DATAFORSEO_MOCK=true` in `.env`.

Stop it with `docker compose down`. Data (past checks, cache, saved login) is kept in `./data`.

## 2. Run without Docker (two terminals, for development)

Needs Python 3.11+ and Node 20+.

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8005
```

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5178 and add your login in Settings.

## Tests

```bash
cd backend && pip install -r requirements-dev.txt && pytest   # mock data, no API calls
cd frontend && npm test
```

## Notes

- Labs position and volume come from DataForSEO's database and can be a few weeks old. The "Labs data snapshot"
  is the newest update date in the answers.
- Labs treats a target as a single page only when it starts with `https://`, so `http://` URLs are sent as `https://`.
- Mock mode: about one URL in six returns no keywords, and a URL containing `error-test` returns an API error, so
  those states can be seen.
- Batch limit stuck at 200? An older `.env` (copied from the first version's `.env.example`) has
  `MAX_URLS_PER_BATCH=200`, which overrides the built-in 500. Change it to 500 or delete the line, then run
  `docker compose up -d --build` again. The page notes "(from .env)" next to the limit when `.env` sets it.
