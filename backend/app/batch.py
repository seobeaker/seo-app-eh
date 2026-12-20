"""Batch runs: for each URL, Labs Ranked Keywords -> pick the top keyword -> optional live Google check.

A run happens in the background. The browser polls GET /api/batches/{id} for progress and the rows filled so far.
URLs run in parallel, capped by `labs_concurrency` and `serp_concurrency`. When a run ends (or is cancelled) the
whole result is saved in SQLite, so it can be reopened later without calling DataForSEO.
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
KEYWORDS_IN_STATE = 20  # keywords per URL sent with every progress poll; the rest load on demand


def estimate(s: Settings, urls: int, live: bool) -> dict:
    """Most a batch can cost. Live checks are counted for every URL, though URLs without keywords skip them."""
    labs_each = s.price_labs_per_task + s.ranked_keywords_limit * s.price_labs_per_item
    serp_each = s.price_serp_live_per_page * max(1, -(-s.serp_depth // 10))
    labs = urls * labs_each
    serp = urls * serp_each if live else 0.0
    return {"labs_lookups": urls, "live_checks": urls if live else 0, "labs_usd": round(labs, 4),
            "live_usd": round(serp, 4), "total_usd": round(labs + serp, 4),
            "labs_each_usd": round(labs_each, 5), "live_each_usd": round(serp_each, 5)}


@dataclass
class Job:
    id: int
    params: dict
    rows: list[dict]
    dupes: int
    status: str = "running"
    cost: float = 0.0
    labs_done: int = 0
    live_done: int = 0
    cancel: bool = False
    stop_reason: str | None = None
    task: asyncio.Task | None = field(default=None, repr=False)

    def counts(self) -> dict:
        valid = [r for r in self.rows if r["status"] != "invalid"]
        live_total = sum(1 for r in self.rows if r.get("live") and r["live"]["status"] != "skipped") \
            if self.params["live"] else 0
        return {"urls": len(valid), "invalid": len(self.rows) - len(valid), "dupes": self.dupes,
                "labs_done": self.labs_done, "labs_total": len(valid),
                "live_done": self.live_done, "live_total": live_total}

    def snapshot(self, full: bool = False) -> dict:
        rows = self.rows if full else [
            {**r, "keywords": r["keywords"][:KEYWORDS_IN_STATE]} if r.get("keywords") else r for r in self.rows
        ]
        return {"id": self.id, "status": self.status, "params": self.params, "cost": round(self.cost, 5),
                "progress": self.counts(), "stop_reason": self.stop_reason, "rows": rows}


class BatchRunner:
    def __init__(self, s: Settings, db: Database, client: DataForSEOClient):
        self.s = s
        self.db = db
        self.client = client
        self.jobs: dict[int, Job] = {}
        self._labs = asyncio.Semaphore(s.labs_concurrency)
        self._serp = asyncio.Semaphore(s.serp_concurrency)

    # ---- start ---------------------------------------------------------------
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
        self.jobs[bid] = job
        job.task = asyncio.create_task(self._run(job))
        return job

    def cancel(self, bid: int) -> bool:
        job = self.jobs.get(bid)
        if not job or job.status != "running":
            return False
        job.cancel = True
        job.stop_reason = job.stop_reason or "Cancelled. URLs not yet checked were skipped."
        return True

    # ---- run -----------------------------------------------------------------
    async def _run(self, job: Job) -> None:
        try:
            await asyncio.gather(*(self._one(job, r) for r in job.rows if r["status"] == "pending"))
            job.status = "cancelled" if job.cancel else "done"
        except Exception as e:  # noqa: BLE001 - a bug must not leave the run stuck on "running"
            log.exception("batch %s failed", job.id)
            job.status = "failed"
            job.stop_reason = f"The run stopped on an unexpected error: {e}"
            for r in job.rows:
                if r["status"] == "pending":
                    self._skip(r, "Not checked: the run stopped")
        finally:
            ok = sum(1 for r in job.rows if r["status"] == "ok")
            try:
                self.db.finish_batch(job.id, job.status, job.snapshot(full=True), ok, job.cost)
            except Exception:  # noqa: BLE001
                log.exception("could not save batch %s", job.id)
            # Keep a finished job in memory briefly so the last poll sees it, then the DB copy takes over.
            asyncio.get_running_loop().call_later(120, self.jobs.pop, job.id, None)

    def _skip(self, r: dict, why: str) -> None:
        r["status"] = "skipped"
        r["error"] = why
        if r.get("live"):
            r["live"] = {"status": "skipped", "reason": why}

    def _stopped(self, job: Job) -> bool:
        return job.cancel or job.stop_reason is not None

    async def _one(self, job: Job, r: dict) -> None:
        p = job.params
        async with self._labs:
            if self._stopped(job):
                self._skip(r, "Not checked: " + ("cancelled" if job.cancel else "the run stopped"))
                return
            task = {
                "target": labs_target(r["url"]),
                "location_code": p["location_code"],
                "language_code": p["language_code"],
                "limit": self.s.ranked_keywords_limit,
                "item_types": ["organic"],
                "order_by": ["keyword_data.keyword_info.search_volume,desc"],
            }
            labs_each = p["estimate"]["labs_each_usd"]
            try:
                res = await self.client.call(EP_RANKED, task, estimate=labs_each)
            except DataForSEOError as e:
                self._fail(job, r, e)
                return
            finally:
                job.labs_done += 1
            job.cost += res["cost"]
            parsed = parse_ranked(res["result"])
            r["cached"] = res["cached"]
            r["snapshot"] = parsed["snapshot"]
            r["ranked_count"] = parsed["total_count"]
            kws = rank_keywords(parsed["keywords"], p["rule"])
            r["keywords"] = kws
            if not kws:
                r["status"] = "no_keywords"
                if r.get("live"):
                    r["live"] = {"status": "skipped", "reason": "No keyword to check"}
                return
            r["top"] = kws[0]
            r["status"] = "ok"
        if r.get("live"):
            await self._live(job, r)

    async def _live(self, job: Job, r: dict) -> None:
        p = job.params
        async with self._serp:
            if self._stopped(job):
                r["live"] = {"status": "skipped", "reason": "Cancelled" if job.cancel else "The run stopped"}
                return
            task = {"keyword": r["top"]["keyword"], "location_code": p["location_code"],
                    "language_code": p["language_code"], "device": p["device"], "depth": p["serp_depth"]}
            try:
                res = await self.client.call(EP_SERP, task, estimate=p["estimate"]["live_each_usd"], ttl_days=0)
            except DataForSEOError as e:
                r["live"] = {"status": "error", "error": str(e)}
                if e.fatal:
                    job.stop_reason = job.stop_reason or str(e)
                return
            finally:
                job.live_done += 1
            job.cost += res["cost"]
            found = find_live_rank(res["result"], r["url"])
            labs_pos = r["top"]["position"]
            change = (labs_pos - found["rank"]) if (found["rank"] and labs_pos) else None
            r["live"] = {"status": "ok" if found["rank"] else "not_found", "keyword": r["top"]["keyword"],
                         "rank": found["rank"], "change": change, "other_url": found["other_url"],
                         "other_rank": found["other_rank"], "checked_at": res["fetched_at"]}

    def _fail(self, job: Job, r: dict, e: DataForSEOError) -> None:
        r["status"] = "error"
        r["error"] = str(e)
        if r.get("live"):
            r["live"] = {"status": "skipped", "reason": "Labs lookup failed"}
        if e.fatal and not job.stop_reason:
            job.stop_reason = f"Stopped early: {e}"

    # ---- read ----------------------------------------------------------------
    def get(self, bid: int, full: bool = False) -> dict | None:
        job = self.jobs.get(bid)
        if job:
            return {**job.snapshot(full=full), **self._row_meta(bid)}
        res = self.db.batch_result(bid)
        meta = self._row_meta(bid)
        if res is None:
            if not meta:
                return None
            return {"id": bid, "status": meta["status"], "params": None, "rows": [], "progress": None,
                    "cost": meta["cost"], "stop_reason": "This run was interrupted before it finished (the app was"
                                                         " stopped), so nothing was saved.", **meta}
        if not full:
            for r in res["rows"]:
                if r.get("keywords"):
                    r["keywords"] = r["keywords"][:KEYWORDS_IN_STATE]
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
