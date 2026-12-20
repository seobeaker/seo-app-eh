"""Batch runs: for each URL, Labs Ranked Keywords -> pick the top keyword -> optional live Google check.

A run happens in the background. The browser polls GET /api/batches/{id}?since=<version> and gets only the rows that
changed, so a 500-URL batch stays light. URLs run in parallel, capped by `labs_concurrency` and `serp_concurrency`; the
client retries rate limits and server errors with backoff. Progress is saved to SQLite every few seconds, so a run
that is cancelled, fails or is cut off (app stopped) keeps every finished URL, and Resume runs only what's left.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

from .config import Settings
from .dataforseo import DataForSEOClient, DataForSEOError
from .db import Database
from .ranking import RULE_LABEL, find_live_rank, parse_ranked, rank_keywords
from .urls import host_of, labs_target

log = logging.getLogger(__name__)

EP_RANKED = "dataforseo_labs/google/ranked_keywords/live"
EP_SERP = "serp/google/organic/live/advanced"
KEYWORDS_IN_STATE = 10  # keywords per URL sent to the page; the rest load when a row's "Show all" is pressed
CHECKPOINT_S = 4.0


def estimate(s: Settings, urls: int, live: bool, live_urls: int | None = None) -> dict:
    """Most a batch can cost. Live checks are counted for every URL, though URLs without keywords skip them."""
    labs_each = s.price_labs_per_task + s.ranked_keywords_limit * s.price_labs_per_item
    serp_each = s.price_serp_live_per_page * max(1, -(-s.serp_depth // 10))
    n_live = (urls if live_urls is None else live_urls) if live else 0
    labs, serp = urls * labs_each, n_live * serp_each
    return {"labs_lookups": urls, "live_checks": n_live, "labs_usd": round(labs, 4), "live_usd": round(serp, 4),
            "total_usd": round(labs + serp, 4), "labs_each_usd": round(labs_each, 5), "live_each_usd": round(serp_each, 5)}


def needs_labs(r: dict) -> bool:
    return r["status"] in ("pending", "skipped", "error")


def needs_live(r: dict) -> bool:
    return r["status"] == "ok" and bool(r.get("live")) and r["live"]["status"] in ("pending", "skipped", "error")


def unfinished(rows: list[dict], live: bool) -> dict:
    """What Resume would run: URLs whose Labs lookup didn't finish, and live checks that didn't."""
    labs = sum(1 for r in rows if needs_labs(r))
    live_only = sum(1 for r in rows if needs_live(r)) if live else 0
    return {"labs": labs, "live": live_only}


@dataclass
class Job:
    id: int
    params: dict
    rows: list[dict]
    dupes: int
    status: str = "running"
    cost: float = 0.0
    cancel: bool = False
    stop_reason: str | None = None
    version: int = 0
    runs: int = 1
    task: asyncio.Task | None = field(default=None, repr=False)

    def touch(self, r: dict) -> None:
        self.version += 1
        r["v"] = self.version

    def counts(self) -> dict:
        valid = [r for r in self.rows if r["status"] != "invalid"]
        live_rows = [r for r in valid if r.get("live") and r["status"] in ("ok", "pending")] if self.params["live"] else []
        return {"urls": len(valid), "invalid": len(self.rows) - len(valid), "dupes": self.dupes,
                "labs_done": sum(1 for r in valid if r["status"] != "pending"), "labs_total": len(valid),
                "live_done": sum(1 for r in live_rows if r["live"]["status"] != "pending"), "live_total": len(live_rows)}

    def snapshot(self, full: bool = False, since: int | None = None) -> dict:
        rows = self.rows if since is None else [r for r in self.rows if r.get("v", 0) > since]
        if not full:
            rows = [{**r, "keywords": r["keywords"][:KEYWORDS_IN_STATE]} if r.get("keywords") else r for r in rows]
        left = unfinished(self.rows, self.params["live"])
        return {"id": self.id, "status": self.status, "params": self.params, "cost": round(self.cost, 5),
                "progress": self.counts(), "stop_reason": self.stop_reason, "version": self.version,
                "dupes": self.dupes, "runs": self.runs, "partial": since is not None, "rows": rows,
                "resumable": {**left, "estimate_usd": estimate_left(self.params, left)}}


def estimate_left(params: dict, left: dict) -> float:
    e = params["estimate"]
    return round(left["labs"] * e["labs_each_usd"] + (left["labs"] + left["live"]) * e["live_each_usd"] * params["live"], 4)


class BatchRunner:
    def __init__(self, s: Settings, db: Database, client: DataForSEOClient):
        self.s = s
        self.db = db
        self.client = client
        self.jobs: dict[int, Job] = {}
        self._labs = asyncio.Semaphore(s.labs_concurrency)
        self._serp = asyncio.Semaphore(s.serp_concurrency)

    # ---- start / resume -------------------------------------------------------
    def start(self, entries: list[dict], dupes: int, market: dict, lang: dict, rule: str, live: bool) -> Job:
        rows = []
        for i, e in enumerate(entries):
            if "error" in e:
                rows.append({"i": i, "input": e["input"], "url": None, "host": None, "status": "invalid",
                             "error": e["error"], "keywords": [], "ranked_count": 0, "top": None, "live": None})
            else:
                rows.append({"i": i, "input": e["input"], "url": e["url"], "host": host_of(e["url"]),
                             "status": "pending", "error": None, "keywords": [], "ranked_count": 0, "top": None,
                             "snapshot": None, "cached": False,
                             "live": {"status": "pending"} if live else None})
        params = {"location_code": market["location_code"], "location_name": market["name"], "country_iso": market["iso"],
                  "language_code": lang["code"], "language_name": lang["name"], "rule": rule,
                  "rule_label": RULE_LABEL[rule], "live": live, "device": self.s.serp_device,
                  "serp_depth": self.s.serp_depth, "keywords_limit": self.s.ranked_keywords_limit}
        valid = [r for r in rows if r["status"] != "invalid"]
        params["estimate"] = estimate(self.s, len(valid), live)
        bid = self.db.create_batch({
            "country_iso": market["iso"], "location_name": market["name"], "language_code": lang["code"],
            "language_name": lang["name"], "rule": rule, "live": 1 if live else 0, "url_count": len(valid),
            "first_host": valid[0]["host"] if valid else None,
        })
        params["created_at"] = self.db.batch_row(bid)["created_at"]
        job = Job(id=bid, params=params, rows=rows, dupes=dupes)
        for r in rows:
            job.touch(r)
        self._launch(job)
        return job

    def resume_estimate(self, bid: int) -> dict | None:
        job = self.jobs.get(bid)
        res = job.snapshot(full=True) if job else self.db.batch_result(bid)
        if not res or not res.get("params"):
            return None
        left = unfinished(res["rows"], res["params"]["live"])
        return {**left, "estimate_usd": estimate_left(res["params"], left)}

    def resume(self, bid: int) -> Job | None:
        """Run only what's unfinished in a saved batch, in the same entry. Finished URLs aren't paid for again."""
        old = self.jobs.get(bid)
        if old and old.status == "running":
            raise ValueError("That check is still running.")
        res = old.snapshot(full=True) if old else self.db.batch_result(bid)
        if not res or not res.get("params"):
            return None
        params = res["params"]
        job = Job(id=bid, params=params, rows=res["rows"], dupes=res.get("dupes") or 0, cost=float(res.get("cost") or 0),
                  version=int(res.get("version") or 0), runs=int(res.get("runs") or 1) + 1)
        for r in job.rows:
            if needs_labs(r):
                r.update(status="pending", error=None, keywords=[], ranked_count=0, top=None)
                if params["live"]:
                    r["live"] = {"status": "pending"}
                job.touch(r)
            elif params["live"] and needs_live(r):
                r["live"] = {"status": "pending"}
                job.touch(r)
        self.db.update_batch(bid, status="running", finished_at=None)
        self._launch(job)
        return job

    def _launch(self, job: Job) -> None:
        self.jobs[job.id] = job
        job.task = asyncio.create_task(self._run(job))

    def cancel(self, bid: int) -> bool:
        job = self.jobs.get(bid)
        if not job or job.status != "running":
            return False
        job.cancel = True
        job.stop_reason = job.stop_reason or "Cancelled."
        return True

    # ---- run -----------------------------------------------------------------
    def _save(self, job: Job, status: str) -> None:
        ok = sum(1 for r in job.rows if r["status"] == "ok")
        self.db.finish_batch(job.id, status, job.snapshot(full=True), ok, job.cost)

    async def _checkpoints(self, job: Job) -> None:
        saved = job.version
        while True:
            await asyncio.sleep(CHECKPOINT_S)
            if job.version != saved:
                saved = job.version
                try:
                    self._save(job, "running")
                except Exception:  # noqa: BLE001
                    log.exception("checkpoint of batch %s failed", job.id)

    async def _run(self, job: Job) -> None:
        saver = asyncio.create_task(self._checkpoints(job))
        try:
            work = [self._one(job, r) for r in job.rows if r["status"] == "pending"]
            work += [self._live(job, r) for r in job.rows if r["status"] == "ok" and r.get("live")
                     and r["live"]["status"] == "pending"]
            await asyncio.gather(*work)
            job.status = "cancelled" if job.cancel else "done"
        except Exception as e:  # noqa: BLE001 - a bug must not leave the run stuck on "running"
            log.exception("batch %s failed", job.id)
            job.status = "failed"
            job.stop_reason = f"The run stopped on an unexpected error: {e}"
            for r in job.rows:
                if r["status"] == "pending":
                    self._skip(job, r, "Not checked: the run stopped")
        finally:
            saver.cancel()
            try:
                self._save(job, job.status)
            except Exception:  # noqa: BLE001
                log.exception("could not save batch %s", job.id)
            # Keep a finished job in memory briefly so the last poll sees it, then the DB copy takes over.
            loop = asyncio.get_running_loop()
            loop.call_later(120, lambda: self.jobs.get(job.id) is job and self.jobs.pop(job.id, None))

    def _skip(self, job: Job, r: dict, why: str) -> None:
        r["status"] = "skipped"
        r["error"] = why
        if r.get("live"):
            r["live"] = {"status": "skipped", "reason": why}
        job.touch(r)

    def _stopped(self, job: Job) -> bool:
        return job.cancel or job.stop_reason is not None

    async def _one(self, job: Job, r: dict) -> None:
        p = job.params
        async with self._labs:
            if self._stopped(job):
                self._skip(job, r, "Not checked: " + ("cancelled" if job.cancel else "the run stopped"))
                return
            task = {
                "target": labs_target(r["url"]),
                "location_code": p["location_code"],
                "language_code": p["language_code"],
                "limit": self.s.ranked_keywords_limit,
                "item_types": ["organic"],
                "order_by": ["keyword_data.keyword_info.search_volume,desc"],
            }
            try:
                res = await self.client.call(EP_RANKED, task, estimate=p["estimate"]["labs_each_usd"])
            except DataForSEOError as e:
                self._fail(job, r, e)
                return
            job.cost += res["cost"]
            parsed = parse_ranked(res["result"])
            r["cached"] = res["cached"]
            r["snapshot"] = parsed["snapshot"]
            r["ranked_count"] = parsed["total_count"]
            kws = rank_keywords(parsed["keywords"], p["rule"])
            r["keywords"] = kws
            r["error"] = None
            if not kws:
                r["status"] = "no_keywords"
                if r.get("live"):
                    r["live"] = {"status": "skipped", "reason": "No keyword to check"}
                job.touch(r)
                return
            r["top"] = kws[0]
            r["status"] = "ok"
            job.touch(r)
        if r.get("live"):
            await self._live(job, r)

    async def _live(self, job: Job, r: dict) -> None:
        p = job.params
        async with self._serp:
            if self._stopped(job):
                r["live"] = {"status": "skipped", "reason": "Cancelled" if job.cancel else "The run stopped"}
                job.touch(r)
                return
            task = {"keyword": r["top"]["keyword"], "location_code": p["location_code"],
                    "language_code": p["language_code"], "device": p["device"], "depth": p["serp_depth"]}
            try:
                res = await self.client.call(EP_SERP, task, estimate=p["estimate"]["live_each_usd"], ttl_days=0)
            except DataForSEOError as e:
                r["live"] = {"status": "error", "error": str(e)}
                job.touch(r)
                if e.fatal:
                    job.stop_reason = job.stop_reason or f"Stopped early: {e}"
                return
            job.cost += res["cost"]
            found = find_live_rank(res["result"], r["url"])
            labs_pos = r["top"]["position"]
            change = (labs_pos - found["rank"]) if (found["rank"] and labs_pos) else None
            r["live"] = {"status": "ok" if found["rank"] else "not_found", "keyword": r["top"]["keyword"],
                         "rank": found["rank"], "change": change, "other_url": found["other_url"],
                         "other_rank": found["other_rank"], "checked_at": res["fetched_at"]}
            job.touch(r)

    def _fail(self, job: Job, r: dict, e: DataForSEOError) -> None:
        r["status"] = "error"
        r["error"] = str(e)
        if r.get("live"):
            r["live"] = {"status": "skipped", "reason": "Labs lookup failed"}
        job.touch(r)
        if e.fatal and not job.stop_reason:
            job.stop_reason = f"Stopped early: {e}"

    # ---- read ----------------------------------------------------------------
    def get(self, bid: int, full: bool = False, since: int | None = None) -> dict | None:
        job = self.jobs.get(bid)
        if job:
            return {**job.snapshot(full=full, since=since), **self._row_meta(bid)}
        res = self.db.batch_result(bid)
        meta = self._row_meta(bid)
        if res is None:
            if not meta:
                return None
            return {"id": bid, "status": meta["status"], "params": None, "rows": [], "progress": None,
                    "cost": meta["cost"], "stop_reason": "This run was interrupted before it saved anything.", **meta}
        if not full:
            for r in res["rows"]:
                if r.get("keywords"):
                    r["keywords"] = r["keywords"][:KEYWORDS_IN_STATE]
        res["partial"] = False
        if res.get("params"):
            left = unfinished(res["rows"], res["params"]["live"])
            res["resumable"] = {**left, "estimate_usd": estimate_left(res["params"], left)}
        if meta.get("status") == "interrupted":
            res["stop_reason"] = "The app stopped while this check was running. Finished URLs were saved; Resume runs the rest."
        return {**res, **meta}

    def _row_meta(self, bid: int) -> dict:
        row = self.db.batch_row(bid)
        if not row:
            return {}
        return {"label": row["label"], "pinned": bool(row["pinned"]), "finished_at": row["finished_at"],
                **({"status": row["status"], "cost": row["cost"]} if bid not in self.jobs else {})}

    def keywords(self, bid: int, i: int) -> list[dict] | None:
        job = self.jobs.get(bid)
        rows = job.rows if job else (self.db.batch_result(bid) or {}).get("rows")
        if rows is None or not (0 <= i < len(rows)):
            return None
        return rows[i].get("keywords") or []
