"""FastAPI app: JSON API under /api. DataForSEO credentials stay on the server."""
from __future__ import annotations

import csv
import io
import logging
import re
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from .batch import BatchRunner, estimate
from .config import Settings, get_settings
from .dataforseo import DataForSEOClient, DataForSEOError
from .creds import CredentialsIn, CredentialStore, TestIn, test_connection
from .db import Database
from .markets import Markets
from .urls import prepare

logging.basicConfig(level=logging.INFO)


class BatchRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=5000)
    location_code: int
    language_code: str = Field(min_length=2, max_length=10)
    rule: Literal["volume", "position", "traffic"] = "volume"
    live: bool = False


class EstimateRequest(BaseModel):
    urls: int = Field(ge=0, le=100000)
    live: bool = False


class CapIn(BaseModel):
    daily_cap_usd: float = Field(ge=0, le=10000)


class BatchPatch(BaseModel):
    label: str | None = Field(default=None, max_length=120)
    pinned: bool | None = None


def create_app(settings: Settings | None = None, client: DataForSEOClient | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = Database(settings.database_path)
        creds = CredentialStore(settings, db)
        c = client or DataForSEOClient(settings, db, get_auth=creds.auth)
        c.db = db
        app.state.creds = creds
        app.state.db = db
        app.state.client = c
        app.state.markets = Markets(db, c)
        app.state.runner = BatchRunner(settings, db, c)
        yield
        for job in list(app.state.runner.jobs.values()):
            if job.task and not job.task.done():
                job.cancel = True
        await c.aclose()

    app = FastAPI(title="URL Rankings", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(DataForSEOError)
    async def dfs_error(_: Request, exc: DataForSEOError):
        return JSONResponse(status_code=exc.status, content={"detail": str(exc)})

    def runner(request: Request) -> BatchRunner:
        return request.app.state.runner

    @app.get("/api/health")
    async def health(request: Request):
        return {
            "ok": True,
            "mock": settings.dataforseo_mock,
            "credentials_set": request.app.state.creds.status()["password_set"],
            "default_country_iso": settings.default_country_iso,
            "default_language_code": settings.default_language_code,
            "max_urls": settings.max_urls_per_batch,
            # Set when MAX_URLS_PER_BATCH (e.g. in an older .env) changes the built-in limit, so the page can say so.
            "max_urls_from_env": "max_urls_per_batch" in settings.model_fields_set,
            "keywords_limit": settings.ranked_keywords_limit,
            "serp_depth": settings.serp_depth,
            "serp_device": settings.serp_device,
            "labs_concurrency": settings.labs_concurrency,
            "serp_concurrency": settings.serp_concurrency,
            "cache_ttl_days": settings.cache_ttl_days,
            "daily_cap_usd": request.app.state.client.cap(),
            "spent_today_usd": round(request.app.state.db.spend_today(), 4),
            "prices": {"labs_each_usd": estimate(settings, 1, False)["labs_each_usd"],
                       "live_each_usd": estimate(settings, 1, True)["live_each_usd"]},
        }

    @app.get("/api/usage")
    async def usage(request: Request):
        db: Database = request.app.state.db
        return {"spent_today_usd": round(db.spend_today(), 4), "spent_total_usd": round(db.spend_total(), 4),
                "cap_usd": request.app.state.client.cap()}

    # ---- settings (DataForSEO login) -----------------------------------------
    @app.get("/api/settings")
    async def get_creds(request: Request):
        return request.app.state.creds.status()

    @app.put("/api/settings")
    async def save_creds(body: CredentialsIn, request: Request):
        creds: CredentialStore = request.app.state.creds
        if not body.password and creds.status()["source"] != "app":
            raise HTTPException(400, "Enter your API password.")
        creds.save(body.login, body.password or None)
        return creds.status()

    @app.delete("/api/settings")
    async def clear_creds(request: Request):
        request.app.state.creds.clear()
        return request.app.state.creds.status()

    @app.put("/api/settings/cap")
    async def save_cap(body: CapIn, request: Request):
        request.app.state.db.meta_set("daily_cap_usd", repr(round(body.daily_cap_usd, 2)))
        return {"daily_cap_usd": request.app.state.client.cap(),
                "spent_today_usd": round(request.app.state.db.spend_today(), 4)}

    @app.post("/api/settings/test")
    async def test_creds(body: TestIn, request: Request):
        return await test_connection(request.app.state.client, request.app.state.creds, body)

    @app.get("/api/markets")
    async def markets(request: Request, refresh: bool = False):
        return await request.app.state.markets.list(force=refresh)

    @app.post("/api/estimate")
    async def estimate_cost(body: EstimateRequest, request: Request):
        db: Database = request.app.state.db
        return {**estimate(settings, body.urls, body.live), "spent_today_usd": round(db.spend_today(), 4),
                "cap_usd": request.app.state.client.cap()}

    @app.post("/api/batches")
    async def start_batch(body: BatchRequest, request: Request):
        if not settings.dataforseo_mock and not all(request.app.state.creds.auth()):
            raise HTTPException(400, "Add your DataForSEO API login and password in Settings (gear icon on the left) first.")
        try:
            entries, dupes = prepare(body.urls, settings.max_urls_per_batch)
        except ValueError as e:
            hint = (" The limit comes from MAX_URLS_PER_BATCH in your .env file: change it there (or delete the line)"
                    " and restart the app." if "max_urls_per_batch" in settings.model_fields_set else "")
            raise HTTPException(422, str(e) + hint) from e
        valid = sum(1 for e in entries if "url" in e)
        if not valid:
            raise HTTPException(422, "None of the lines is a usable page URL. Check the list and try again.")
        found = await request.app.state.markets.find(body.location_code, body.language_code)
        if not found:
            raise HTTPException(422, "That market and language combination isn't covered by DataForSEO Labs.")
        est = estimate(settings, valid, body.live)["total_usd"]
        request.app.state.client.check_budget(est)  # whole batch must fit under today's cap before it starts
        job = runner(request).start(entries, dupes, found[0], found[1], body.rule, body.live)
        return runner(request).get(job.id)

    @app.get("/api/batches")
    async def list_batches(request: Request, q: str = ""):
        rows = request.app.state.db.list_batches(q=q)
        live = runner(request).jobs
        for r in rows:
            r["pinned"] = bool(r["pinned"])
            r["live"] = bool(r["live"])
            if r["id"] in live:
                r["status"] = live[r["id"]].status
        return rows

    @app.get("/api/batches/{bid}")
    async def get_batch(bid: int, request: Request, since: int | None = None):
        res = runner(request).get(bid, since=since)
        if res is None:
            raise HTTPException(404, "That check was not found. It may have been deleted.")
        return res

    @app.get("/api/batches/{bid}/urls/{i}/keywords")
    async def url_keywords(bid: int, i: int, request: Request):
        kws = runner(request).keywords(bid, i)
        if kws is None:
            raise HTTPException(404, "Not found.")
        return kws

    @app.get("/api/batches/{bid}/keywords.csv")
    async def all_keywords_csv(bid: int, request: Request):
        """The long export: one row per URL and keyword, every keyword fetched."""
        res = runner(request).get(bid, full=True)
        if not res or not res.get("params"):
            raise HTTPException(404, "That check was not found.")
        p = res["params"]
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["url", "market", "language", "keyword", "is_top_keyword", "labs_position", "monthly_volume",
                    "est_traffic", "cpc", "intent", "serp_features", "labs_snapshot"])
        for r in res["rows"]:
            top = (r.get("top") or {}).get("keyword")
            for k in r.get("keywords") or []:
                w.writerow([r["url"], p["country_iso"], p["language_code"], k["keyword"],
                            "yes" if k["keyword"] == top else "", k.get("position") or "", k.get("volume") or "",
                            k.get("traffic") if k.get("traffic") is not None else "", k.get("cpc") or "",
                            k.get("intent") or "", " ".join(k.get("features") or []), r.get("snapshot") or ""])
        name = re.sub(r"[^a-z0-9]+", "-", f"url-rankings-all-keywords-{p['country_iso']}-{bid}".lower())
        return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})

    @app.post("/api/batches/{bid}/cancel")
    async def cancel_batch(bid: int, request: Request):
        if not runner(request).cancel(bid):
            raise HTTPException(409, "That check isn't running.")
        return {"ok": True}

    @app.post("/api/batches/{bid}/resume")
    async def resume_batch(bid: int, request: Request):
        """Run only the URLs (and live checks) that didn't finish. Finished ones aren't called or paid for again."""
        if not settings.dataforseo_mock and not all(request.app.state.creds.auth()):
            raise HTTPException(400, "Add your DataForSEO API login and password in Settings (gear icon on the left) first.")
        est = runner(request).resume_estimate(bid)
        if est is None:
            raise HTTPException(404, "That check was not found, or nothing was saved for it.")
        if not est["labs"] and not est["live"]:
            raise HTTPException(409, "Nothing left to run in this check.")
        request.app.state.client.check_budget(est["estimate_usd"])
        try:
            job = runner(request).resume(bid)
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        return runner(request).get(job.id)

    @app.patch("/api/batches/{bid}")
    async def patch_batch(bid: int, body: BatchPatch, request: Request):
        db: Database = request.app.state.db
        fields: dict = {}
        if body.label is not None:
            fields["label"] = body.label.strip()
        if body.pinned is not None:
            fields["pinned"] = 1 if body.pinned else 0
        if not db.batch_row(bid):
            raise HTTPException(404, "That check was not found.")
        db.update_batch(bid, **fields)
        return {"ok": True}

    @app.delete("/api/batches/{bid}")
    async def delete_batch(bid: int, request: Request):
        if bid in runner(request).jobs and runner(request).jobs[bid].status == "running":
            raise HTTPException(409, "Cancel the check before deleting it.")
        if not request.app.state.db.delete_batch(bid):
            raise HTTPException(404, "That check was not found.")
        runner(request).jobs.pop(bid, None)
        return {"ok": True}

    return app


app = create_app()
